"""Sorting of files into Make/Model folders, and undoing it.

Safety rules: a file is never overwritten, every copy is compared with its original by SHA-256,
and a moved file is only removed from its old place after that check and after it is logged.
"""

import contextlib
import csv
import hashlib
import re
import shutil
import unicodedata
from collections.abc import Iterable, Iterator
from dataclasses import astuple, dataclass, fields
from pathlib import Path

from vnorm.models import Result
from vnorm.pipeline import Normalizer

GENERAL_FOLDER = "General"
REVIEW_FOLDER = "_review"
LOG_NAME = "sort_log.csv"
CHUNK = 1024 * 1024

_EXTENSION = re.compile(r"\.[A-Za-z][A-Za-z0-9]{0,4}$")
_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)", re.IGNORECASE)


@dataclass(frozen=True)
class PlannedFile:
    """Where one file will go."""

    source: Path
    destination: Path
    result: Result
    renamed: bool  # its name was taken


@dataclass(frozen=True)
class LogRow:
    """One line of the sort log."""

    source: str
    destination: str
    status: str  # copied | moved | failed; when undoing: restored | already restored | skipped
    checksum: str
    note: str


LOG_COLUMNS = [field.name for field in fields(LogRow)]


# Planning


def plan_sort(source: Path, out: Path, normalizer: Normalizer) -> list[PlannedFile]:
    """Decide where each file below source goes. Changes nothing."""
    source, out = source.resolve(), out.resolve()
    if source == out:
        raise ValueError("the output folder is the source folder")
    taken: set[str] = set()
    plan = []
    for path in find_files(source, skip=out):
        result = normalizer.normalize_one(_EXTENSION.sub("", path.name))
        wanted = out / _folder(result) / path.name
        destination = _free_path(wanted, taken)
        taken.add(_path_key(destination))
        plan.append(PlannedFile(path, destination, result, destination != wanted))
    return plan


def find_files(folder: Path, skip: Path | None = None) -> list[Path]:
    """Return all files below a folder, without links and without the folder to skip."""
    found = []
    for path in sorted(folder.iterdir()):
        if path.is_symlink() or path == skip:
            continue
        if path.is_dir():
            found += find_files(path, skip)
        elif path.is_file():
            found.append(path)
    return found


def _folder(result: Result) -> Path:
    if result.status == "unmatched":
        return Path(GENERAL_FOLDER)
    if result.status == "review" or not result.make or not result.model:
        return Path(REVIEW_FOLDER)
    return Path(safe_name(result.make), safe_name(result.model))


def safe_name(name: str) -> str:
    """Return a folder name that works on Windows, macOS and Linux."""
    name = _FORBIDDEN.sub("-", unicodedata.normalize("NFC", name)).strip(" .")
    return f"{name}_" if not name or _RESERVED.fullmatch(name) else name


def _path_key(path: Path) -> str:
    """Return a key that is equal for names that clash on Windows or macOS."""
    return unicodedata.normalize("NFC", str(path)).casefold()


def _free_path(path: Path, taken: Iterable[str] = ()) -> Path:
    """Return the path, or "name_2.pdf", "name_3.pdf" ... if it is taken."""
    extension = _EXTENSION.search(path.name)
    end = extension[0] if extension else ""
    stem = path.name.removesuffix(end)
    candidate, number = path, 1
    while _path_key(candidate) in taken or candidate.exists() or candidate.is_symlink():
        number += 1
        candidate = path.with_name(f"{stem}_{number}{end}")
    return candidate


# Sorting


def sort_files(plan: list[PlannedFile], out: Path, move: bool = False) -> Iterator[LogRow]:
    """Copy or move the planned files, yielding each log row once it is written.

    The first use creates a new log in the output folder; see ``new_log_path``.
    """
    out = out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if not move:
        _check_free_space(plan, out)
    with _LogWriter(new_log_path(out)) as log:
        for planned in plan:
            note = [planned.result.reason]
            if planned.renamed:
                note.insert(0, "renamed because the name was taken")
            source, destination = str(planned.source), str(planned.destination)
            try:
                checksum = copy_verified(planned.source, planned.destination)
            except OSError as error:
                row = LogRow(source, destination, "failed", "", str(error))
                log.write(row)
                yield row
                continue
            row = LogRow(
                source, destination, "moved" if move else "copied", checksum, "; ".join(note)
            )
            log.write(row)
            if move:
                # Logged first: after a crash here the file exists twice, and undo handles that.
                try:
                    planned.source.unlink()
                except OSError as error:
                    note = f"copied, but the original could not be removed: {error}"
                    row = LogRow(source, destination, "failed", checksum, note)
            yield row


def new_log_path(out: Path) -> Path:
    """Return the path of the next log: sort_log.csv, sort_log_2.csv ..."""
    return _free_path(out / LOG_NAME)


def copy_verified(source: Path, destination: Path) -> str:
    """Copy a file to a path that must not exist, compare both and return the SHA-256."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    with source.open("rb") as reader, destination.open("xb") as writer:  # x: never overwrite
        try:
            while chunk := reader.read(CHUNK):
                digest.update(chunk)
                writer.write(chunk)
        except BaseException:
            writer.close()
            destination.unlink()  # our own unfinished copy
            raise
    if checksum(destination) != digest.hexdigest():
        destination.unlink()
        raise OSError(f"the copy of {source.name} differs from the original")
    with contextlib.suppress(OSError):  # some file systems do not keep dates
        shutil.copystat(source, destination)
    return digest.hexdigest()


def checksum(path: Path) -> str:
    """Return the SHA-256 of a file."""
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _check_free_space(plan: list[PlannedFile], out: Path) -> None:
    needed = sum(planned.source.stat().st_size for planned in plan)
    free = shutil.disk_usage(out).free
    if needed > free:
        raise ValueError(f"not enough space: {needed:,} bytes needed, {free:,} free")


# Undoing


def undo_sort(log_path: Path) -> Iterator[LogRow]:
    """Move the files of a --move run back, last one first. Skip whatever is not as logged."""
    log_path = log_path.resolve()
    rows = read_log(log_path)
    moved = [row for row in rows if row.status == "moved"]
    if not moved:
        raise ValueError("nothing to undo: no file was moved in this run")
    root = log_path.parent
    for row in moved:
        if not Path(row.destination).is_relative_to(root):
            raise ValueError(f"{row.destination} is not below {root}: was the folder moved?")
    with _LogWriter(_free_path(log_path.with_name(f"{log_path.stem}_undo.csv"))) as log:
        for row in reversed(moved):
            status, note = _restore(Path(row.source), Path(row.destination), row.checksum)
            undone = LogRow(row.destination, row.source, status, row.checksum, note)
            log.write(undone)
            yield undone
    _remove_empty_folders({Path(row.destination).parent for row in moved}, root)


def _restore(source: Path, destination: Path, expected: str) -> tuple[str, str]:
    """Move one file back to its source."""
    try:
        source_is_back = source.is_file() and checksum(source) == expected
        if not destination.is_file():
            if source_is_back:
                return "already restored", ""
            return "skipped", "the sorted file is missing"
        if checksum(destination) != expected:
            return "skipped", "the sorted file was changed after sorting"
        if source_is_back:
            destination.unlink()
            return "restored", "the original was still there"
        copy_verified(destination, source)
        destination.unlink()
    except FileExistsError:
        return "skipped", "another file is in the old place"
    except OSError as error:
        return "skipped", str(error)
    return "restored", ""


def _remove_empty_folders(folders: set[Path], root: Path) -> None:
    """Remove the given folders below root and their parents, if they are empty."""
    for folder in sorted(folders, key=lambda path: -len(path.parts)):
        while folder != root and folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
            folder = folder.parent


# Log


class _LogWriter:
    """Writes log rows to a new file, each one at once."""

    def __init__(self, path: Path) -> None:
        # surrogateescape: file names on Linux may not be valid UTF-8.
        self._file = path.open("x", encoding="utf-8-sig", errors="surrogateescape", newline="")
        self._writer = csv.writer(self._file)
        self._writer.writerow(LOG_COLUMNS)

    def __enter__(self) -> "_LogWriter":
        return self

    def __exit__(self, *_: object) -> None:
        self._file.close()

    def write(self, row: LogRow) -> None:
        self._writer.writerow(astuple(row))
        self._file.flush()


def read_log(path: Path) -> list[LogRow]:
    """Read a sort log."""
    with path.open(encoding="utf-8-sig", errors="surrogateescape", newline="") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames != LOG_COLUMNS:
            raise ValueError(f"{path.name} is not a sort log")
        return [LogRow(**row) for row in reader]
