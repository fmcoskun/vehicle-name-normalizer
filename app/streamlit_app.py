"""Streamlit demo: upload a list, choose the column, check the results, download the report.

Run it with:  streamlit run app/streamlit_app.py
"""

import tempfile
from collections import Counter
from dataclasses import asdict
from pathlib import Path

import pandas as pd
import streamlit as st

from vnorm.config import Thresholds
from vnorm.models import Reference, Result
from vnorm.pipeline import Normalizer
from vnorm.reference import load_reference
from vnorm.report import (
    MAX_EXCEL_ROWS,
    STATUSES,
    names_in,
    read_table,
    write_results,
)

SAMPLE = Path(__file__).resolve().parent.parent / "data" / "samples" / "messy_names.csv"
COLOURS = {"matched": "#d4edda", "review": "#fff3cd", "unmatched": "#f8d7da"}
MAX_STYLED_ROWS = 10_000  # colouring is slow on very long tables
SHOWN_COLUMNS = [
    "input",
    "status",
    "make",
    "model",
    "year_from",
    "year_to",
    "generation",
    "confidence",
    "reason",
]
CONFIG = {
    "input": st.column_config.TextColumn(width="medium"),
    "reason": st.column_config.TextColumn(width="large"),
}


@st.cache_resource
def reference() -> Reference:
    return load_reference()


@st.cache_resource
def normalizer(matched: int, review: int) -> Normalizer:
    return Normalizer(reference(), Thresholds(matched=matched, review=review))


@st.cache_data(show_spinner=False)
def table_from_upload(name: str, data: bytes) -> pd.DataFrame:
    """Read an uploaded CSV or Excel file the same way the CLI reads one."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / f"upload{Path(name).suffix.lower()}"
        path.write_bytes(data)
        return read_table(path)


def results_table(results: list[Result]) -> pd.DataFrame:
    """The results for the screen: status and reason near the front, blanks left blank."""
    table = pd.DataFrame([asdict(result) for result in results], columns=SHOWN_COLUMNS)
    for column in ("year_from", "year_to"):
        table[column] = table[column].astype("Int64").astype(str).replace("<NA>", "")
    return table.fillna("")


def report_bytes(results: list[Result], tool: Normalizer, file_format: str) -> bytes:
    """The report as the CLI would write it, in memory."""
    suggestions = tool.suggest_aliases(results) if file_format == "xlsx" else []
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / f"report.{file_format}"
        write_results(results, suggestions, path, file_format)
        return path.read_bytes()


def colour_status(value: str) -> str:
    return f"background-color: {COLOURS[value]}" if value in COLOURS else ""


def default_column(columns: list[str]) -> int:
    for wanted in ("name", "names", "vehicle", "title"):
        for i, column in enumerate(columns):
            if column.lower() == wanted:
                return i
    return 0


def main() -> None:
    st.set_page_config(page_title="Vehicle Name Normalizer", layout="wide")
    st.title("Vehicle Name Normalizer")
    st.caption(
        "Turn messy vehicle names into make / model / year records. "
        "Nothing leaves this computer: the reference data is stored locally."
    )

    with st.sidebar:
        st.header("Thresholds")
        matched = st.slider("Lowest confidence for matched", 0, 100, 90)
        review = st.slider("Lowest confidence for review", 0, matched, min(70, matched))
        st.caption("Below the review threshold a row is unmatched.")

    upload = st.file_uploader("CSV or Excel file", type=["csv", "tsv", "txt", "xlsx", "xlsm"])
    if st.button("Or try the sample list"):
        st.session_state["sample"] = True
    if upload is not None:
        st.session_state["sample"] = False

    try:
        if upload is not None:
            table, file_name = table_from_upload(upload.name, upload.getvalue()), upload.name
        elif st.session_state.get("sample"):
            table, file_name = read_table(SAMPLE), SAMPLE.name
        else:
            st.info("Upload a file with one column of vehicle names, or try the sample list.")
            return
    except (ValueError, OSError) as error:
        st.error(f"Cannot read the file: {error}")
        return
    columns = [str(column) for column in table.columns]
    if not columns:
        st.error(f"{file_name} has no columns.")
        return

    column = st.selectbox("Column with the vehicle names", columns, index=default_column(columns))
    try:
        names = names_in(table, column, file_name)
    except ValueError as error:
        st.error(str(error))
        return

    tool = normalizer(matched, review)
    with st.spinner(f"Normalizing {len(names):,} names…"):
        results = list(tool.normalize_many(names))

    counts = Counter(result.status for result in results)
    cells = st.columns(4)
    cells[0].metric("Rows", f"{len(results):,}")
    for cell, status in zip(cells[1:], STATUSES, strict=True):
        share = f" ({100 * counts[status] / len(results):.1f}%)" if results else ""
        cell.metric(status.capitalize(), f"{counts[status]:,}{share}")

    shown = st.multiselect("Show", STATUSES, default=list(STATUSES))
    table = results_table(results)
    table = table[table["status"].isin(shown)]
    if len(table) <= MAX_STYLED_ROWS:
        st.dataframe(
            table.style.map(colour_status, subset=["status"]),
            hide_index=True,
            column_config=CONFIG,
        )
    else:
        st.caption(f"Colours are off for more than {MAX_STYLED_ROWS:,} rows.")
        st.dataframe(table, hide_index=True, column_config=CONFIG)

    stem = Path(file_name).stem
    left, right = st.columns(2)
    if len(results) <= MAX_EXCEL_ROWS:
        left.download_button(
            "Download Excel report",
            report_bytes(results, tool, "xlsx"),
            file_name=f"{stem}_report.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            help="Results, Review, Summary and Alias suggestions sheets.",
        )
    else:
        left.caption("Too many rows for an Excel sheet: download the CSV.")
    right.download_button(
        "Download CSV",
        report_bytes(results, tool, "csv"),
        file_name=f"{stem}_report.csv",
        mime="text/csv",
    )


main()
