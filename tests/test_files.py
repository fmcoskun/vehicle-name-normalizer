import os
from collections import Counter
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from vnorm import files
from vnorm.cli import app
from vnorm.files import checksum, find_files, plan_sort, read_log, safe_name, sort_files
from vnorm.pipeline import Normalizer

NORMALIZER = Normalizer()
FILES = {
    "VW Golf mk7 2015.pdf": "golf",
    "ford_focus_2012.dwg": "focus",
    "sub/ford_focus_2012.dwg": "another focus",
    "sub/deep/FORD_FOCUS_2012.dwg": "third focus",
    "Citroën C4 2012.txt": "c4",
    "Golf 2014.pdf": "no make",
    "price list.xlsx": "prices",
    "empty.txt": "",
}
EXPECTED = {
    "Volkswagen/Golf/VW Golf mk7 2015.pdf",
    "Citroën/C4/Citroën C4 2012.txt",
    "_review/Golf 2014.pdf",
    "General/price list.xlsx",
    "General/empty.txt",
}


@pytest.fixture
def source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "source"
    for name, content in FILES.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return folder


def run(*args: str | Path) -> Result:
    return CliRunner().invoke(app, [str(arg) for arg in args])


def snapshot(folder: Path) -> dict[str, str]:
    """Return the checksum of each file by relative path."""
    if not folder.exists():
        return {}
    return {path.relative_to(folder).as_posix(): checksum(path) for path in find_files(folder)}


def sorted_files(out: Path) -> dict[str, str]:
    return {name: value for name, value in snapshot(out).items() if "sort_log" not in name}


def test_dry_run_changes_nothing(source: Path, tmp_path: Path) -> None:
    before = snapshot(tmp_path)
    result = run("sort-files", source, "--out", "sorted", "--dry-run", "--move")
    assert result.exit_code == 0, result.output
    assert "8 files: 5 to Make/Model folders, 1 to _review, 2 to General" in result.output
    assert snapshot(tmp_path) == before
    assert not (tmp_path / "sorted").exists()


def test_copy(source: Path, tmp_path: Path) -> None:
    before = snapshot(source)
    result = run("sort-files", source, "--out", "sorted")
    assert result.exit_code == 0, result.output
    assert "8 of 8 files copied and verified" in result.output
    assert snapshot(source) == before
    after = sorted_files(tmp_path / "sorted")
    assert after.keys() >= EXPECTED
    assert Counter(after.values()) == Counter(before.values())

    log = read_log(tmp_path / "sorted/sort_log.csv")
    assert len(log) == len(FILES)
    for row in log:
        assert row.status == "copied"
        assert checksum(Path(row.source)) == checksum(Path(row.destination)) == row.checksum


def test_clashing_names_get_a_number(source: Path, tmp_path: Path) -> None:
    run("sort-files", source, "--out", "sorted")
    folder = tmp_path / "sorted/Ford/Focus"
    # The third one differs only in case, which is a clash on Windows and macOS.
    assert {path.stem.casefold(): path.read_text() for path in folder.iterdir()} == {
        "ford_focus_2012": "focus",
        "ford_focus_2012_2": "third focus",
        "ford_focus_2012_3": "another focus",
    }
    log = read_log(tmp_path / "sorted/sort_log.csv")
    assert sum("renamed" in row.note for row in log) == 2


def test_second_run_overwrites_nothing(source: Path, tmp_path: Path) -> None:
    run("sort-files", source, "--out", "sorted")
    first = snapshot(tmp_path / "sorted")
    assert run("sort-files", source, "--out", "sorted").exit_code == 0
    second = snapshot(tmp_path / "sorted")
    assert first.items() <= second.items()
    assert len(sorted_files(tmp_path / "sorted")) == 2 * len(FILES)
    assert (tmp_path / "sorted/sort_log_2.csv").exists()


def test_move_and_undo(source: Path, tmp_path: Path) -> None:
    before = snapshot(source)
    result = run("sort-files", source, "--out", "sorted", "--move")
    assert result.exit_code == 0, result.output
    assert snapshot(source) == {}
    assert Counter(sorted_files(tmp_path / "sorted").values()) == Counter(before.values())

    result = run("undo", "sorted/sort_log.csv")
    assert result.exit_code == 0, result.output
    assert "8 of 8 files are back in place" in result.output
    assert snapshot(source) == before
    assert sorted(path.name for path in (tmp_path / "sorted").iterdir()) == [
        "sort_log.csv",
        "sort_log_undo.csv",
    ]
    # Doing it twice is harmless.
    assert run("undo", "sorted/sort_log.csv").exit_code == 0
    assert snapshot(source) == before


def test_undo_skips_changed_and_occupied_files(source: Path, tmp_path: Path) -> None:
    run("sort-files", source, "--out", "sorted", "--move")
    changed = tmp_path / "sorted/Citroën/C4/Citroën C4 2012.txt"
    changed.write_text("edited")
    (source / "price list.xlsx").write_text("a new file")
    result = run("undo", "sorted/sort_log.csv")
    assert result.exit_code == 1
    assert "6 of 8 files are back in place" in result.output
    assert changed.read_text() == "edited"
    assert (source / "price list.xlsx").read_text() == "a new file"
    assert (tmp_path / "sorted/General/price list.xlsx").read_text() == "prices"


def test_undo_after_a_crash_between_log_and_removal(source: Path, tmp_path: Path) -> None:
    before = snapshot(source)
    run("sort-files", source, "--out", "sorted", "--move")
    (source / "Golf 2014.pdf").write_text("no make")
    assert run("undo", "sorted/sort_log.csv").exit_code == 0
    assert snapshot(source) == before
    assert sorted_files(tmp_path / "sorted") == {}


def test_undo_refuses_copies_and_other_files(source: Path, tmp_path: Path) -> None:
    run("sort-files", source, "--out", "sorted")
    result = run("undo", "sorted/sort_log.csv")
    assert result.exit_code == 1
    assert "nothing to undo" in result.output
    (tmp_path / "other.csv").write_text("a,b\n1,2\n")
    assert "not a sort log" in run("undo", "other.csv").output


def test_bad_copy_is_removed_and_the_original_kept(
    source: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = snapshot(source)
    monkeypatch.setattr(files, "checksum", lambda path: "wrong")
    result = run("sort-files", source, "--out", "sorted", "--move")
    assert result.exit_code == 1
    assert "0 of 8 files moved" in result.output
    assert "differs from the original" in result.output
    monkeypatch.undo()
    assert snapshot(source) == before
    assert sorted_files(tmp_path / "sorted") == {}


def test_original_that_cannot_be_removed(
    source: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = snapshot(source)
    unlink = Path.unlink

    def refuse(path: Path, missing_ok: bool = False) -> None:
        if path.name == "empty.txt" and path.parent == source:
            raise PermissionError("read-only")
        unlink(path, missing_ok)

    monkeypatch.setattr(Path, "unlink", refuse)
    result = run("sort-files", source, "--out", "sorted", "--move")
    assert result.exit_code == 1
    assert "7 of 8 files moved" in result.output
    assert "could not be removed" in result.output
    assert run("undo", "sorted/sort_log.csv").exit_code == 0
    assert snapshot(source) == before


def test_file_that_appears_after_planning_is_not_overwritten(source: Path, tmp_path: Path) -> None:
    out = tmp_path / "sorted"
    plan = plan_sort(source, out, NORMALIZER)
    taken = plan[0].destination
    taken.parent.mkdir(parents=True)
    taken.write_text("mine")
    rows = list(sort_files(plan, out, move=True))
    assert [row.status for row in rows].count("failed") == 1
    assert taken.read_text() == "mine"
    assert plan[0].source.exists()


def test_output_inside_source_is_not_sorted_again(source: Path) -> None:
    for _ in range(2):
        assert run("sort-files", source, "--out", source / "sorted").exit_code == 0
    assert len(sorted_files(source / "sorted")) == 2 * len(FILES)
    assert "is the source folder" in run("sort-files", source, "--out", source).output


@pytest.mark.skipif(os.name == "nt", reason="needs links")
def test_links_are_left_alone(source: Path, tmp_path: Path) -> None:
    (tmp_path / "outside").mkdir()
    (tmp_path / "outside/Ford Ka 2010.pdf").write_text("outside")
    (source / "link").symlink_to(tmp_path / "outside")
    (source / "Ford Ka 2011.pdf").symlink_to(tmp_path / "outside/Ford Ka 2010.pdf")
    assert len(find_files(source)) == len(FILES)


@pytest.mark.skipif(os.name == "nt", reason="needs a POSIX file system")
def test_file_name_that_is_not_utf8(source: Path) -> None:
    path = Path(os.fsdecode(os.fsencode(source) + b"/Ford Ka 2010 \xfe.pdf"))
    try:
        path.write_text("ka")
    except OSError:
        pytest.skip("the file system allows only UTF-8 names")
    before = snapshot(source)
    assert run("sort-files", source, "--out", "sorted", "--move").exit_code == 0
    assert run("undo", "sorted/sort_log.csv").exit_code == 0
    assert snapshot(source) == before


@pytest.mark.parametrize(
    ("name", "expected"),
    [("C/K Pickup", "C-K Pickup"), ("Up!", "Up!"), ("Con", "Con_"), ("a. ", "a"), ("..", "_")],
)
def test_safe_name(name: str, expected: str) -> None:
    assert safe_name(name) == expected
