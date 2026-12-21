"""Merge the cached source data and the manual files into makes.csv, models.csv and SOURCES.md.

Needs the output of fetch_vpic.py and fetch_wikidata.py in cache/. Makes no network calls.
"""

import csv
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from common import CACHE_DIR, REFERENCE_DIR, load_makes, load_yaml

from vnorm.clean import compact, normalize_text

VPIC, WIKIDATA, MANUAL = "NHTSA vPIC", "Wikidata", "manual"
SOURCES = (VPIC, WIKIDATA, MANUAL)
LICENSES = {VPIC: "US government data", WIKIDATA: "CC0", MANUAL: "MIT"}
LANGUAGES = ("en", "mul", "tr", "de")  # preferred label first
START_DATES, END_DATES = {"P571", "P580", "P729"}, {"P2669", "P576", "P582", "P730"}
FIRST_YEAR = 1950  # the earliest year the extractor accepts

# Endings that name a generation of a model, not a model: "Golf Mk7", "Clio IV", "Passat B8".
_GENERATION = re.compile(
    r"[\s-]+(?:(?:mk|mark)\.?\s?(?:\d+|[ivx]+)|[ivx]+|[a-z]{1,2}\d{1,3}|\d[a-z]|[a-g]|f[jvy]|typ\s\w+"
    r"|(?:\d+(?:st|nd|rd|th)|first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth"
    r"|eleventh|twelfth|thirteenth|fourteenth)[\s-]generation|\d+\.\snesil)$",
    re.IGNORECASE,
)
_PARENTHESES = re.compile(r"\s*\([^)]*\)")


@dataclass
class Model:
    """One model while it is being merged."""

    name: str
    sources: set[str] = field(default_factory=set)
    year_from: int | None = None
    year_to: int | None = None


Models = dict[str, Model]  # by compact name


def read_cache(path: Path) -> tuple[str, dict]:
    """Return the access date and content of a cached response."""
    content = json.loads(path.read_text(encoding="utf-8"))
    return content["accessed"], content["data"]


def strip_make(label: str, prefixes: list[str]) -> str | None:
    """Return the label without its make, or None if it does not start with it."""
    for prefix in sorted(prefixes, key=len, reverse=True):
        for i in range(1, len(label) + 1):
            if (i == len(label) or label[i] in " -") and normalize_text(label[:i]) == prefix:
                return label[i:].strip(" -")
    return None


def tidy_vpic(name: str) -> str:
    """Remove notes and shouting: "RAV4 Prime (PHEV)", "FIFTH AVENUE"."""
    name = re.sub(r"\s+Series$", "", _PARENTHESES.sub("", name)).strip(" -")
    return " ".join(
        w.title() if len(w) > 4 and w.isalpha() and w.isupper() else w for w in name.split()
    )


def read_vpic(make: str) -> tuple[Models, set[str]]:
    """Read the cached vPIC models of a make and the dates they were accessed."""
    models: Models = {}
    dates = set()
    for path in sorted((CACHE_DIR / "vpic").glob(f"models_{make}_*.json")):
        accessed, data = read_cache(path)
        dates.add(accessed)
        for row in data["Results"]:
            # The API also returns makes that only contain the name, such as "Stanford Customs".
            if row["Make_Name"].casefold() != make.casefold():
                continue
            name = tidy_vpic(row["Model_Name"])
            name = strip_make(name, [normalize_text(make)]) or name
            models.setdefault(compact(name), Model(name, {VPIC}))
    return models, dates


def read_wikidata(make: str, prefixes: list[str]) -> tuple[Models, set[str]]:
    """Read the cached Wikidata models of a make and the date they were accessed."""
    path = CACHE_DIR / "wikidata" / f"{make}.json"
    if not path.exists():
        return {}, set()
    accessed, data = read_cache(path)
    labels: dict[str, dict[str, str]] = defaultdict(dict)
    years: dict[str, dict[str, set[int]]] = defaultdict(lambda: defaultdict(set))
    for row in data["results"]["bindings"]:
        item = row["item"]["value"]
        if "label" in row:
            labels[item][row["label"]["xml:lang"]] = row["label"]["value"]
        elif match := re.match(r"\d{4}", row["date"]["value"]):
            is_start = row["property"]["value"].rsplit("/", 1)[-1] in START_DATES
            years[item]["start" if is_start else "end"].add(int(match[0]))

    models: Models = {}
    for item, names in labels.items():
        label = next(names[lang] for lang in LANGUAGES if lang in names)
        # A label without its make mostly belongs to a sister brand or is a nickname.
        name = strip_make(label, prefixes)
        if not name:
            continue
        start = min(years[item]["start"], default=None)
        end = max(years[item]["end"], default=None)
        if end and end < FIRST_YEAR:
            continue
        if start and end and start > end:
            start = end = None
        bare = _PARENTHESES.sub("", name).strip()
        if bare != name:  # years of one generation, not of the model
            start = end = None
        model = models.setdefault(compact(bare), Model(bare, {WIKIDATA}))
        if start and (model.year_from is None or start < model.year_from):
            model.year_from = start
        if end and (model.year_to is None or end > model.year_to):
            model.year_to = end
    return models, {accessed}


def fold_generations(models: Models, known: set[str]) -> Models:
    """Replace "Golf Mk7" by "Golf" if Golf is there too, or has more than one generation.

    ``known`` are the compact names of models from other sources.
    """
    known = known | models.keys()
    bases = {key: _GENERATION.sub("", model.name) for key, model in models.items()}
    counts = Counter(compact(base) for key, base in bases.items() if compact(base) != key)
    folded: Models = {}
    for key, model in models.items():
        base = compact(bases[key])
        if base != key and base and (base in known or counts[base] > 1):
            folded.setdefault(base, models.get(base) or Model(bases[key], {WIKIDATA}))
        else:
            folded.setdefault(key, model)
    return folded


def merge(make: str, parts: list[Models], manual: dict, aliases: dict[str, list[str]]) -> Models:
    """Merge the sources of one make, preferring the spelling and years of earlier ones."""
    patterns = [
        re.compile(pattern)
        for pattern in manual["exclude_patterns"] + manual["exclude_patterns_by_make"].get(make, [])
    ]
    excluded = {compact(name) for name in manual["exclude"].get(make, [])}
    names = {compact(name): name for name in manual["models"].get(make, [])}
    present = names.keys() | {key for part in parts for key in part}
    # "320i" is an alias of the 3 Series, so it must not be a model as well.
    alias_keys = {
        compact(alias)
        for name, values in aliases.items()
        for alias in values
        if compact(name) in present and compact(alias) != compact(name)
    }
    dropped = (alias_keys | excluded | {"", compact(make)}) - names.keys()
    merged: Models = {}
    for part in parts:
        for key, model in part.items():
            if key in dropped:
                continue
            if key not in names and any(pattern.search(model.name) for pattern in patterns):
                continue
            known = merged.setdefault(key, Model(names.get(key, model.name)))
            known.sources |= model.sources
            known.year_from = known.year_from or model.year_from
            known.year_to = known.year_to or model.year_to
    for key, name in names.items():
        merged.setdefault(key, Model(name, {MANUAL}))
    return merged


def slug(name: str) -> str:
    """Return an id such as "mercedes-benz" or "9-3"."""
    return re.sub(r"[^\w]+", "-", normalize_text(name)).strip("-")


def source_columns(sources: set[str]) -> tuple[str, str]:
    """Return the source and license cells."""
    ordered = [source for source in SOURCES if source in sources]
    return "; ".join(ordered), "; ".join(LICENSES[source] for source in ordered)


def write_csv(name: str, header: list[str], rows: list[list]) -> None:
    """Write a CSV file into the reference folder."""
    with (REFERENCE_DIR / name).open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def main() -> None:
    manual, aliases = load_yaml("manual.yaml"), load_yaml("aliases.yaml")
    make_rows, model_rows, summary = [], [], []
    accessed: dict[str, set[str]] = {VPIC: set(), WIKIDATA: set()}
    for make in load_makes():
        prefixes = [normalize_text(name) for name in [make, *aliases["makes"].get(make, [])]]
        wikidata, wikidata_dates = read_wikidata(make, prefixes)
        vpic, vpic_dates = read_vpic(make)
        accessed[VPIC] |= vpic_dates
        accessed[WIKIDATA] |= wikidata_dates
        known = vpic.keys() | {compact(name) for name in manual["models"].get(make, [])}
        wikidata = fold_generations(wikidata, known)
        models = merge(make, [wikidata, vpic], manual, aliases["models"].get(make, {}))
        counts = Counter(source for model in models.values() for source in model.sources)
        if not models:
            raise SystemExit(f"{make} has no models: add some to manual.yaml")
        make_rows.append([slug(make), make, *source_columns(set(counts))])
        summary.append((make, counts, len(models)))
        for model in sorted(models.values(), key=lambda model: slug(model.name)):
            years = [model.year_from or "", model.year_to or ""]
            model_id = f"{slug(make)}-{slug(model.name)}"
            model_rows.append(
                [model_id, slug(make), model.name, *years, *source_columns(model.sources)]
            )
    write_csv("makes.csv", ["make_id", "name", "source", "license"], make_rows)
    header = ["model_id", "make_id", "name", "year_from", "year_to", "source", "license"]
    write_csv("models.csv", header, model_rows)
    write_sources(summary, accessed)
    print(f"{len(make_rows)} makes, {len(model_rows)} models")


def write_sources(summary: list[tuple[str, Counter, int]], accessed: dict[str, set[str]]) -> None:
    """Write SOURCES.md."""
    dates = {source: ", ".join(sorted(days)) for source, days in accessed.items()}
    only_manual = [make for make, counts, _ in summary if set(counts) == {MANUAL}]
    lines = [
        "# Reference data sources",
        "",
        "Written by `scripts/build_reference.py`; do not edit by hand.",
        "",
        "| Source | Accessed | License | Used for |",
        "|---|---|---|---|",
        f"| [NHTSA vPIC API](https://vpic.nhtsa.dot.gov/api/) | {dates[VPIC]} "
        f"| {LICENSES[VPIC]} | Models sold in the US: cars, MPVs, trucks and buses |",
        f"| [Wikidata](https://www.wikidata.org/) | {dates[WIKIDATA]} "
        f"| {LICENSES[WIKIDATA]} | Models of other markets, production years |",
        f"| `manual.yaml`, `aliases.yaml`, `generations.csv` | | {LICENSES[MANUAL]} (this repo) "
        "| Missing models, aliases, generation codes |",
        "",
        "A model found in both sources lists both. Years come from Wikidata and are often missing;"
        " an empty year means unknown.",
        "",
        "## Models per make",
        "",
        "Manual only: " + (", ".join(only_manual) or "none") + ".",
        "",
        "| Make | Models | NHTSA vPIC | Wikidata | Manual |",
        "|---|---:|---:|---:|---:|",
    ]
    lines += [
        f"| {make} | {total} | {counts[VPIC]} | {counts[WIKIDATA]} | {counts[MANUAL]} |"
        for make, counts, total in summary
    ]
    (REFERENCE_DIR / "SOURCES.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
