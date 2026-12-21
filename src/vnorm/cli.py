"""Command line interface."""

from collections import Counter
from pathlib import Path
from typing import Annotated

import typer

from vnorm import __version__
from vnorm.config import Thresholds, load_thresholds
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


def _thresholds(config: Path, matched: int | None, review: int | None) -> Thresholds:
    """Combine the settings file with the command line, which wins."""
    loaded = load_thresholds(config)
    return Thresholds(
        loaded.matched if matched is None else matched,
        loaded.review if review is None else review,
    )
