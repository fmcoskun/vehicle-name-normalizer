"""Measuring the accuracy against hand-labelled names."""

from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from vnorm.models import Result
from vnorm.pipeline import Normalizer

FIELDS = ("make", "model", "year_from", "year_to", "generation")

Labels = dict[str, str]


@dataclass(frozen=True)
class WrongMatch:
    """A row marked as matched although it is wrong or should have been asked about."""

    id: str
    name: str
    expected: str
    found: str
    confidence: int


@dataclass(frozen=True)
class Evaluation:
    """The counts for all rows. The first four add up to ``rows``."""

    rows: int
    correct: int  # matched, all fields right
    wrong: int  # matched, but a field is wrong or the label says review or unmatched
    review: int
    unmatched: int
    missed: int  # unmatched, but the label says it is a vehicle
    review_with_right_vehicle: int
    wrong_matches: list[WrongMatch]

    @property
    def precision(self) -> float:
        """Return the share of matched rows that are correct."""
        matched = self.correct + self.wrong
        return self.correct / matched if matched else 0.0


def evaluate(names_path: Path, expected_path: Path, normalizer: Normalizer) -> Evaluation:
    """Normalize the names and compare them with the labels of the same id."""
    names = _read(names_path, ("id", "name"))
    expected = _read(expected_path, ("id", *FIELDS, "status"))
    if names.keys() != expected.keys():
        ids = sorted(names.keys() ^ expected.keys())
        raise ValueError(f"these ids are in only one of the files: {', '.join(ids[:10])}")
    counts: Counter[str] = Counter()
    wrong_matches = []
    for row_id, row in names.items():
        labels = expected[row_id]
        result = normalizer.normalize_one(row["name"])
        counts[result.status] += 1
        same_vehicle = _values(result)[:2] == [labels["make"], labels["model"]]
        if result.status == "review":
            counts["right vehicle"] += same_vehicle and bool(labels["make"])
        elif result.status == "unmatched":
            counts["missed"] += labels["status"] != "unmatched"
        elif labels["status"] == "matched" and _values(result) == [labels[f] for f in FIELDS]:
            counts["correct"] += 1
        else:
            wanted = " | ".join([*(labels[f] for f in FIELDS), labels["status"]])
            found = " | ".join([*_values(result), result.status])
            wrong_matches.append(WrongMatch(row_id, row["name"], wanted, found, result.confidence))
    return Evaluation(
        rows=len(names),
        correct=counts["correct"],
        wrong=len(wrong_matches),
        review=counts["review"],
        unmatched=counts["unmatched"],
        missed=counts["missed"],
        review_with_right_vehicle=counts["right vehicle"],
        wrong_matches=wrong_matches,
    )


def _values(result: Result) -> list[str]:
    values = [getattr(result, field) for field in FIELDS]
    return ["" if value is None else str(value) for value in values]


def _read(path: Path, columns: tuple[str, ...]) -> dict[str, Labels]:
    """Read a CSV file by id."""
    table = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    missing = [column for column in columns if column not in table.columns]
    if missing:
        raise ValueError(f"{path.name} has no column {', '.join(missing)}")
    if table["id"].duplicated().any():
        raise ValueError(f"{path.name} has repeated ids")
    return {row["id"]: row for row in table.to_dict("records")}
