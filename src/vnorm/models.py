"""Shared data types."""

from dataclasses import dataclass


@dataclass
class Result:
    """Normalized form of one input name."""

    input: str
    make: str | None
    model: str | None
    year_from: int | None
    year_to: int | None
    generation: str | None
    confidence: int  # 0-100
    status: str  # matched | review | unmatched
    reason: str  # short, human-readable
    matched_alias: str | None
