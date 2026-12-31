"""Reading of input tables and writing of results."""

import json
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import asdict, fields
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet._write_only import WriteOnlyWorksheet

from vnorm.models import Result
from vnorm.pipeline import AliasSuggestion

FORMATS = ("xlsx", "csv", "json")
STATUSES = ("matched", "review", "unmatched")
COLUMNS = [field.name for field in fields(Result)]
MAX_EXCEL_ROWS = 1_048_575  # without the header
MAX_WIDTH = 60

_HEADER_FONT = Font(bold=True)
_HEADER_FILL = PatternFill("solid", fgColor="DDE6F0")

Row = Sequence[object]


def read_table(path: Path) -> pd.DataFrame:
    """Read a CSV or Excel file as text, with trimmed column names."""
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        table = pd.read_excel(path, dtype=str, keep_default_na=False)
    elif path.suffix.lower() in (".csv", ".tsv", ".txt"):
        table = _read_csv(path)
    else:
        raise ValueError(f"cannot read {path.name}: use a .csv or .xlsx file")
    table.columns = [str(name).strip() for name in table.columns]
    return table


def read_names(path: Path, column: str) -> list[str]:
    """Read one column of a CSV or Excel file as text."""
    return names_in(read_table(path), column, path.name)


def names_in(table: pd.DataFrame, column: str, file_name: str) -> list[str]:
    """The values of one column of a table from read_table, as text."""
    if column not in table.columns:
        raise ValueError(f"no column {column!r} in {file_name}; it has: {', '.join(table.columns)}")
    if list(table.columns).count(column) > 1:
        raise ValueError(f"{file_name} has more than one column {column!r}")
    return table[column].fillna("").astype(str).tolist()


def _read_csv(path: Path) -> pd.DataFrame:
    """Read a CSV file: UTF-8 or Windows Turkish, separated by comma, semicolon or tab."""
    data = path.read_bytes()
    try:
        data.decode("utf-8")
        encoding = "utf-8-sig"
    except UnicodeDecodeError:
        encoding = "cp1254"
    header = data.decode(encoding, errors="replace").partition("\n")[0]
    separator = max(",;\t", key=header.count)
    return pd.read_csv(
        path,
        sep=separator,
        encoding=encoding,
        dtype=str,
        keep_default_na=False,
        index_col=False,
        skip_blank_lines=False,
    )


def write_results(
    results: list[Result], suggestions: list[AliasSuggestion], path: Path, file_format: str
) -> None:
    """Write the results as xlsx, csv or json. Only xlsx has summary and suggestions."""
    if file_format not in FORMATS:
        raise ValueError(f"unknown format {file_format!r}: use {', '.join(FORMATS)}")
    if file_format == "xlsx" and len(results) > MAX_EXCEL_ROWS:
        raise ValueError("too many rows for an Excel sheet: use the csv format")
    path.parent.mkdir(parents=True, exist_ok=True)
    if file_format == "xlsx":
        _write_workbook(results, suggestions, path)
    elif file_format == "csv":
        table = pd.DataFrame([asdict(result) for result in results], columns=COLUMNS)
        table = table.astype({"year_from": "Int64", "year_to": "Int64"})
        table.to_csv(path, index=False, encoding="utf-8-sig")  # Excel needs the BOM
    else:
        rows = [asdict(result) for result in results]
        path.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_workbook(results: list[Result], suggestions: list[AliasSuggestion], path: Path) -> None:
    workbook = Workbook(write_only=True)
    # "row" is the row of the name in the input file, whose first row is the header.
    rows = [[i, *asdict(result).values()] for i, result in enumerate(results, start=2)]
    status = COLUMNS.index("status") + 1
    _add_sheet(workbook, "Results", ["row", *COLUMNS], rows)
    review = [row for row in rows if row[status] != "matched"]
    _add_sheet(workbook, "Review", ["row", *COLUMNS], review)
    _add_summary(workbook, results)
    header = ["word", "count", "make", "model", "similarity", "example"]
    _add_sheet(
        workbook, "Alias suggestions", header, [list(asdict(s).values()) for s in suggestions]
    )
    workbook.save(path)


def _add_summary(workbook: Workbook, results: list[Result]) -> None:
    total = len(results)
    by_status = Counter(result.status for result in results)
    by_make: dict[str, Counter[str]] = defaultdict(Counter)
    for result in results:
        by_make[result.make or "(no make)"][result.status] += 1
    makes = sorted(by_make.items(), key=lambda item: (-item[1].total(), item[0]))
    rows = [["All", total, *(by_status[status] for status in STATUSES)]]
    share = [round(100 * by_status[status] / total, 1) if total else 0 for status in STATUSES]
    rows.append(["All, %", 100 if total else 0, *share])
    rows += [
        [make, count.total(), *(count[status] for status in STATUSES)] for make, count in makes
    ]
    _add_sheet(workbook, "Summary", ["make", "total", *STATUSES], rows)


def _add_sheet(workbook: Workbook, title: str, header: list[str], rows: list[Row]) -> None:
    """Add a sheet with a frozen header, a filter and fitting column widths."""
    sheet = workbook.create_sheet(title)
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(header))}{len(rows) + 1}"
    for i, name in enumerate(header):
        longest = max((len(str(row[i])) for row in rows if row[i] is not None), default=0)
        width = min(MAX_WIDTH, max(len(name) + 4, longest + 2))
        sheet.column_dimensions[get_column_letter(i + 1)].width = width
    sheet.append(_header_cells(sheet, header))
    for row in rows:
        sheet.append([_safe_cell(sheet, value) for value in row])


def _header_cells(sheet: WriteOnlyWorksheet, header: Iterable[str]) -> list[WriteOnlyCell]:
    cells = [WriteOnlyCell(sheet, value=name) for name in header]
    for cell in cells:
        cell.font, cell.fill = _HEADER_FONT, _HEADER_FILL
    return cells


def _safe_cell(sheet: WriteOnlyWorksheet, value: object) -> object:
    """Keep text as text: a name like "=1+1" must not become a formula."""
    if not isinstance(value, str):
        return value
    value = ILLEGAL_CHARACTERS_RE.sub("", value)
    if not value.startswith("="):
        return value
    cell = WriteOnlyCell(sheet, value=value)
    cell.data_type = "s"
    return cell
