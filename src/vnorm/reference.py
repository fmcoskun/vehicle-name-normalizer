"""Loading of the reference data stored in the repository."""

import csv
from pathlib import Path

REFERENCE_DIR = Path(__file__).resolve().parents[2] / "data" / "reference"


def load_generation_codes(path: Path = REFERENCE_DIR / "generations.csv") -> frozenset[str]:
    """Return the known generation codes, such as "E210" and "W205"."""
    with path.open(encoding="utf-8", newline="") as file:
        return frozenset(row["code"] for row in csv.DictReader(file))
