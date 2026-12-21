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


@dataclass(frozen=True)
class Make:
    """A make of the reference data."""

    make_id: str
    name: str
    source: str


@dataclass(frozen=True)
class Model:
    """A model of the reference data. An unknown year is None."""

    model_id: str
    make_id: str
    name: str
    year_from: int | None
    year_to: int | None
    source: str


@dataclass(frozen=True)
class Generation:
    """A generation code of a model. The same code may belong to several models."""

    model_id: str
    code: str
    year_from: int
    year_to: int | None  # None: still in production
    source: str


@dataclass(frozen=True)
class Reference:
    """All reference data. Aliases are keyed by their normalized text."""

    makes: dict[str, Make]  # by make_id
    models: dict[str, Model]  # by model_id
    generations: tuple[Generation, ...]
    make_aliases: dict[str, str]  # alias -> make_id
    model_aliases: dict[str, dict[str, str]]  # make_id -> alias -> model_id
