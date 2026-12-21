"""User settings."""

import tomllib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Thresholds:
    """Lowest confidence for each status. Anything below ``review`` is unmatched."""

    matched: int = 90
    review: int = 70

    def __post_init__(self) -> None:
        if not 0 <= self.review <= self.matched <= 100:
            raise ValueError("thresholds must satisfy 0 <= review <= matched <= 100")

    def status(self, confidence: int) -> str:
        """Return matched, review or unmatched."""
        if confidence >= self.matched:
            return "matched"
        return "review" if confidence >= self.review else "unmatched"


def load_thresholds(path: Path = Path("vnorm.toml")) -> Thresholds:
    """Read the [thresholds] table of vnorm.toml; defaults if there is no such file."""
    if not path.exists():
        return Thresholds()
    table = tomllib.loads(path.read_text(encoding="utf-8")).get("thresholds", {})
    unknown = table.keys() - {"matched", "review"}
    if unknown:
        raise ValueError(f"{path}: unknown thresholds: {', '.join(sorted(unknown))}")
    return Thresholds(**table)
