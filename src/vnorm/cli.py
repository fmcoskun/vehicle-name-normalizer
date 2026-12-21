"""Command line interface."""

from collections import Counter
from pathlib import Path
from typing import Annotated

import typer

from vnorm import __version__
from vnorm.config import Thresholds, load_thresholds
from vnorm.evaluate import evaluate
from vnorm.files import new_log_path, plan_sort, sort_files, undo_sort
from vnorm.pipeline import Normalizer
from vnorm.report import FORMATS, STATUSES, read_names, write_results

app = typer.Typer(no_args_is_help=True)


def _print_version(value: bool) -> None:
    if value:
        typer.echo(f"vnorm {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option("--version", callback=_print_version, is_eager=True, help="Show the version."),
    ] = False,
) -> None:
    """Turn messy vehicle names into clean make / model / year records."""


@app.command()
def normalize(
    source: Annotated[
        Path,
        typer.Argument(metavar="INPUT", exists=True, dir_okay=False, help="CSV or Excel file."),
    ],
    column: Annotated[str, typer.Option(help="Column with the vehicle names.")] = "name",
    out: Annotated[Path, typer.Option(help="File to write.")] = Path("output/report.xlsx"),
    file_format: Annotated[
        str | None, typer.Option("--format", help="xlsx, csv or json. Default: from --out.")
    ] = None,
    matched: Annotated[int | None, typer.Option(help="Lowest confidence for matched.")] = None,
    review: Annotated[int | None, typer.Option(help="Lowest confidence for review.")] = None,
    config: Annotated[Path, typer.Option(help="Settings file.")] = Path("vnorm.toml"),
    force: Annotated[bool, typer.Option("--force", help="Overwrite an existing file.")] = False,
) -> None:
    """Normalize the vehicle names in one column of a CSV or Excel file."""
    try:
        chosen_format = file_format or out.suffix.lstrip(".").lower()
        if chosen_format not in FORMATS:
            raise ValueError(f"unknown format {chosen_format!r}: use {', '.join(FORMATS)}")
        if out.resolve() == source.resolve():
            raise ValueError("--out is the input file")
        if out.exists() and not force:
            raise ValueError(f"{out} exists already: use --force to overwrite it")
        thresholds = _thresholds(config, matched, review)
        names = read_names(source, column)
        normalizer = Normalizer(thresholds=thresholds)
        with typer.progressbar(
            normalizer.normalize_many(names), length=len(names), label="Normalizing"
        ) as progress:
            results = list(progress)
        suggestions = normalizer.suggest_aliases(results) if chosen_format == "xlsx" else []
        write_results(results, suggestions, out, chosen_format)
    except (ValueError, OSError) as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(1) from error
    counts = Counter(result.status for result in results)
    typer.echo(f"{len(results)} rows: " + ", ".join(f"{counts[s]} {s}" for s in STATUSES))
    typer.echo(f"Written to {out}")


@app.command("sort-files")
def sort_files_command(
    source: Annotated[
        Path, typer.Argument(metavar="SRC", exists=True, file_okay=False, help="Folder to sort.")
    ],
    out: Annotated[Path, typer.Option(help="Folder for the sorted files.")],
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="Only show what would happen.")
    ] = False,
    move: Annotated[
        bool, typer.Option("--move", help="Move the files instead of copying.")
    ] = False,
    config: Annotated[Path, typer.Option(help="Settings file.")] = Path("vnorm.toml"),
) -> None:
    """Sort files into Make/Model folders by their names. Copies unless --move is given."""
    try:
        plan = plan_sort(source, out, Normalizer(thresholds=load_thresholds(config)))
        counts = Counter(planned.result.status for planned in plan)
        summary = (
            f"{len(plan)} files: {counts['matched']} to Make/Model folders, "
            f"{counts['review']} to _review, {counts['unmatched']} to General"
        )
        if dry_run:
            for planned in plan:
                note = " (renamed)" if planned.renamed else ""
                target = planned.destination.relative_to(out.resolve())
                typer.echo(_printable(f"{planned.source.name} -> {target}{note}"))
            typer.echo(f"{summary}. Dry run: nothing was changed.")
            return
        if not plan:
            typer.echo("No files found.")
            return
        log_path = new_log_path(out.resolve())
        with typer.progressbar(
            sort_files(plan, out, move), length=len(plan), label="Sorting"
        ) as progress:
            rows = list(progress)
    except (ValueError, OSError) as error:
        typer.echo(_printable(f"Error: {error}"), err=True)
        raise typer.Exit(1) from error
    typer.echo(summary)
    failed = [row for row in rows if row.status == "failed"]
    arrived = sum(Path(row.destination).is_file() for row in rows if row.status != "failed")
    typer.echo(f"{arrived} of {len(plan)} files {'moved' if move else 'copied'} and verified")
    typer.echo(_printable(f"Log: {log_path}"))
    for row in failed:
        typer.echo(_printable(f"Failed: {row.source}: {row.note}"), err=True)
    if arrived != len(plan):
        raise typer.Exit(1)


@app.command()
def undo(
    log: Annotated[
        Path, typer.Argument(metavar="LOG", exists=True, dir_okay=False, help="A sort_log.csv.")
    ],
) -> None:
    """Move the files of a "sort-files --move" run back to where they were."""
    try:
        rows = list(undo_sort(log))
    except (ValueError, OSError) as error:
        typer.echo(_printable(f"Error: {error}"), err=True)
        raise typer.Exit(1) from error
    skipped = [row for row in rows if row.status == "skipped"]
    typer.echo(f"{len(rows) - len(skipped)} of {len(rows)} files are back in place")
    for row in skipped:
        typer.echo(_printable(f"Skipped: {row.source}: {row.note}"), err=True)
    if skipped:
        raise typer.Exit(1)


@app.command("evaluate")
def evaluate_command(
    names: Annotated[
        Path, typer.Argument(metavar="NAMES", exists=True, dir_okay=False, help="CSV: id, name.")
    ],
    expected: Annotated[
        Path,
        typer.Argument(metavar="EXPECTED", exists=True, dir_okay=False, help="CSV with labels."),
    ],
    config: Annotated[Path, typer.Option(help="Settings file.")] = Path("vnorm.toml"),
) -> None:
    """Measure the accuracy against hand-labelled names."""
    try:
        result = evaluate(names, expected, Normalizer(thresholds=load_thresholds(config)))
    except (ValueError, OSError) as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(1) from error

    def line(label: str, count: int) -> str:
        return f"{label:<22}{count:>5}  {count / max(result.rows, 1):6.1%}"

    typer.echo(f"{'Rows':<22}{result.rows:>5}")
    typer.echo(line("Matched correctly", result.correct))
    typer.echo(line("Matched incorrectly", result.wrong))
    typer.echo(line("Sent to review", result.review))
    typer.echo(line("Unmatched", result.unmatched))
    typer.echo(f"Precision of matched rows: {result.precision:.1%}")
    typer.echo(f"Review rows with the right vehicle: {result.review_with_right_vehicle}")
    typer.echo(f"Vehicles left unmatched: {result.missed}")
    if result.wrong_matches:
        typer.echo("\nWrong matches (make | model | from | to | generation | status):")
    for wrong in result.wrong_matches:
        typer.echo(f"{wrong.id}: {wrong.name}")
        typer.echo(f"    expected {wrong.expected}")
        typer.echo(f"    found    {wrong.found} ({wrong.confidence})")


def _printable(text: str) -> str:
    """Replace what a terminal cannot show, such as file names that are not valid UTF-8."""
    return text.encode("utf-8", errors="replace").decode("utf-8")


def _thresholds(config: Path, matched: int | None, review: int | None) -> Thresholds:
    """Combine the settings file with the command line, which wins."""
    loaded = load_thresholds(config)
    return Thresholds(
        loaded.matched if matched is None else matched,
        loaded.review if review is None else review,
    )
