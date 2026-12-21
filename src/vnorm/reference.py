"""Loading of the reference data stored in the repository."""

import csv
from pathlib import Path

import yaml

from vnorm.clean import normalize_text
from vnorm.models import Generation, Make, Model, Reference

REFERENCE_DIR = Path(__file__).resolve().parents[2] / "data" / "reference"


def load_reference(folder: Path = REFERENCE_DIR) -> Reference:
    """Load makes, models, generations and aliases. Raise ValueError if they do not fit together."""
    makes = {
        row["make_id"]: Make(row["make_id"], row["name"], row["source"])
        for row in _read_csv(folder / "makes.csv")
    }
    models = {
        row["model_id"]: Model(
            row["model_id"],
            row["make_id"],
            row["name"],
            _year(row["year_from"]),
            _year(row["year_to"]),
            row["source"],
        )
        for row in _read_csv(folder / "models.csv")
    }
    generations = load_generations(folder / "generations.csv")
    for model in models.values():
        if model.make_id not in makes:
            raise ValueError(f"models.csv: {model.model_id} has unknown make {model.make_id}")
    for generation in generations:
        if generation.model_id not in models:
            raise ValueError(f"generations.csv: unknown model {generation.model_id}")

    aliases = yaml.safe_load((folder / "aliases.yaml").read_text(encoding="utf-8"))
    make_ids = {make.name: make.make_id for make in makes.values()}
    model_aliases = {}
    for make_name, entries in aliases["models"].items():
        make_id = _lookup(make_ids, make_name)
        model_ids = {m.name: m.model_id for m in models.values() if m.make_id == make_id}
        model_aliases[make_id] = _index_aliases(entries, model_ids)
    make_aliases = _index_aliases(aliases["makes"], make_ids)
    return Reference(makes, models, generations, make_aliases, model_aliases)


def load_generations(path: Path = REFERENCE_DIR / "generations.csv") -> tuple[Generation, ...]:
    """Load the generation codes."""
    return tuple(
        Generation(
            row["model_id"],
            row["code"],
            int(row["year_from"]),
            _year(row["year_to"]),
            row["source"],
        )
        for row in _read_csv(path)
    )


def load_generation_codes(path: Path = REFERENCE_DIR / "generations.csv") -> frozenset[str]:
    """Return the known generation codes, such as "E210" and "W205"."""
    return frozenset(generation.code for generation in load_generations(path))


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def _year(value: str) -> int | None:
    return int(value) if value else None


def _lookup(ids: dict[str, str], name: str) -> str:
    if name not in ids:
        raise ValueError(f"aliases.yaml: unknown name {name!r}")
    return ids[name]


def _index_aliases(entries: dict[str, list[str]], ids: dict[str, str]) -> dict[str, str]:
    """Map each normalized alias to its id. One alias must not mean two things."""
    index: dict[str, str] = {}
    for name, aliases in entries.items():
        target = _lookup(ids, name)
        for alias in map(normalize_text, aliases):
            if index.setdefault(alias, target) != target:
                raise ValueError(f"aliases.yaml: {alias!r} means both {index[alias]} and {target}")
    return index
