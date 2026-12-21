import csv
import json
from collections import Counter
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.worksheet import Worksheet
from typer.testing import CliRunner, Result

from vnorm.cli import app
from vnorm.models import Result as Row
from vnorm.pipeline import Normalizer, normalize_many, normalize_one
from vnorm.report import read_names

FIXTURE = Path(__file__).parent / "fixtures" / "names.csv"
SHEETS = ["Results", "Review", "Summary", "Alias suggestions"]


@pytest.fixture(autouse=True)
def in_empty_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)


def run(*args: str | Path) -> Result:
    return CliRunner().invoke(app, ["normalize", *map(str, args)])


def values(sheet: Worksheet) -> list[dict[str, object]]:
    header, *rows = sheet.iter_rows(values_only=True)
    return [dict(zip(header, row, strict=True)) for row in rows]


def test_normalize_one() -> None:
    assert normalize_one("VW Golf mk7 2015-2018") == Row(
        input="VW Golf mk7 2015-2018",
        make="Volkswagen",
        model="Golf",
        year_from=2015,
        year_to=2018,
        generation="Mk7",
        confidence=97,
        status="matched",
        reason="alias: vw",
        matched_alias="vw",
    )


def test_normalize_many_keeps_order_and_duplicates() -> None:
    names = ["Ford Ka 2009", "x", "Ford Ka 2009", "  "]
    results = normalize_many(names)
    assert [result.input for result in results] == names
    assert results[3].reason == "empty name"


def test_workbook(tmp_path: Path) -> None:
    result = run(FIXTURE, "--column", "name", "--out", "out/report.xlsx")
    assert result.exit_code == 0, result.output
    assert "12 rows: 5 matched, 3 review, 4 unmatched" in result.output

    workbook = load_workbook(tmp_path / "out/report.xlsx")
    assert workbook.sheetnames == SHEETS
    for sheet in workbook:
        assert sheet.freeze_panes == "A2"
        assert sheet.auto_filter.ref.startswith("A1:")
        assert sheet.column_dimensions["A"].width > 5

    results = values(workbook["Results"])
    assert len(results) == 12
    assert results[0]["row"] == 2
    assert (results[0]["make"], results[0]["year_from"]) == ("Chevrolet", 2019)
    assert results[7]["input"] == "Citroën C4 2012"

    review = values(workbook["Review"])
    assert Counter(row["status"] for row in review) == {"review": 3, "unmatched": 4}
    assert review[0]["row"] == 5

    summary = {row["make"]: row for row in values(workbook["Summary"])}
    assert summary["All"] == {
        "make": "All", "total": 12, "matched": 5, "review": 3, "unmatched": 4,
    }  # fmt: skip
    assert summary["Volkswagen"]["total"] == 2
    assert sum(row["total"] for make, row in summary.items() if "All" not in make) == 12


def test_text_is_not_written_as_a_formula(tmp_path: Path) -> None:
    run(FIXTURE, "--out", "report.xlsx")
    cell = load_workbook(tmp_path / "report.xlsx")["Results"]["B12"]
    assert (cell.value, cell.data_type) == ("=1+1", "s")


def test_alias_suggestions() -> None:
    normalizer = Normalizer()
    names = ["Dacia Dustr 2016", "Dustr 2015", "Ford Focus 2014", "banana 2010", "banana"]
    suggestions = normalizer.suggest_aliases(normalizer.normalize_many(names))
    assert [(s.word, s.count, s.make, s.model) for s in suggestions] == [
        ("dustr", 2, "Dacia", "Duster")
    ]


def test_csv_output(tmp_path: Path) -> None:
    assert run(FIXTURE, "--out", "report.csv").exit_code == 0
    with (tmp_path / "report.csv").open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == 12
    assert (rows[0]["year_from"], rows[5]["make"]) == ("2019", "")


def test_json_output(tmp_path: Path) -> None:
    assert run(FIXTURE, "--out", "report.txt", "--format", "json").exit_code == 0
    rows = json.loads((tmp_path / "report.txt").read_text(encoding="utf-8"))
    assert rows[7]["make"] == "Citroën"
    assert rows[5]["make"] is None


@pytest.mark.parametrize(
    ("content", "encoding"),
    [
        ("name,x\nTofaş Şahin,1\n", "utf-8"),
        ("name;x\nTofaş Şahin;1\n", "utf-8-sig"),
        ("x;name\r\n1;Tofaş Şahin\r\n", "cp1254"),
        ("x\tname\n1\tTofaş Şahin\n", "utf-8"),
        ("name\nTofaş Şahin\n", "cp1254"),
    ],
)
def test_read_csv_variants(tmp_path: Path, content: str, encoding: str) -> None:
    path = tmp_path / "names.csv"
    path.write_bytes(content.encode(encoding))
    assert read_names(path, "name") == ["Tofaş Şahin"]


def test_read_keeps_empty_rows_and_odd_names(tmp_path: Path) -> None:
    path = tmp_path / "names.csv"
    path.write_text("name\nFord Ka\n\nNA\n3008\n")
    assert read_names(path, "name") == ["Ford Ka", "", "NA", "3008"]


def test_read_excel(tmp_path: Path) -> None:
    workbook = Workbook()
    for row in (["name", "x"], ["Tofaş Şahin", 1], [3008, 2], [None, 3]):
        workbook.active.append(row)
    workbook.save(tmp_path / "names.xlsx")
    assert read_names(tmp_path / "names.xlsx", "name") == ["Tofaş Şahin", "3008", ""]


def test_existing_file_is_kept_without_force(tmp_path: Path) -> None:
    out = tmp_path / "report.csv"
    out.write_text("mine")
    result = run(FIXTURE, "--out", out)
    assert result.exit_code == 1
    assert out.read_text() == "mine"
    assert run(FIXTURE, "--out", out, "--force").exit_code == 0
    assert out.read_text() != "mine"


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--column", "nope"], "it has: id, name"),
        (["--out", "report.pdf"], "unknown format 'pdf'"),
        (["--out", FIXTURE, "--force"], "--out is the input file"),
        (["--matched", "50"], "review <= matched"),
    ],
)
def test_errors(args: list[str | Path], message: str) -> None:
    result = run(FIXTURE, *args)
    assert result.exit_code == 1
    assert message in result.output


def test_thresholds_from_file_and_command_line(tmp_path: Path) -> None:
    (tmp_path / "vnorm.toml").write_text("[thresholds]\nmatched = 98\n")
    assert "1 matched" not in run(FIXTURE, "--out", "a.csv", "--matched", "90").output
    assert "2 matched" in run(FIXTURE, "--out", "b.csv").output
