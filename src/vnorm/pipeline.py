"""The whole way from raw names to results."""

from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from vnorm.clean import clean
from vnorm.config import Thresholds
from vnorm.extract import extract
from vnorm.matcher import Matcher
from vnorm.models import Reference, Result
from vnorm.reference import load_reference


@dataclass(frozen=True)
class AliasSuggestion:
    """A frequent unknown word that looks like a known name."""

    word: str
    count: int
    make: str
    model: str | None  # None: the word looks like the make itself
    similarity: int
    example: str


class Normalizer:
    """Turns raw names into results. Create it once and reuse it."""

    def __init__(
        self, reference: Reference | None = None, thresholds: Thresholds | None = None
    ) -> None:
        reference = reference or load_reference()
        self._matcher = Matcher(reference, thresholds)
        self._codes = frozenset(generation.code for generation in reference.generations)
        self._cache: dict[str, Result] = {}

    def normalize_one(self, name: str) -> Result:
        """Normalize one name."""
        if name not in self._cache:
            self._cache[name] = self._normalize(name)
        return self._cache[name]

    def normalize_many(self, names: Iterable[str]) -> Iterator[Result]:
        """Normalize names one by one, in order."""
        return map(self.normalize_one, names)

    def suggest_aliases(
        self, results: Iterable[Result], min_count: int = 2
    ) -> list[AliasSuggestion]:
        """Return unknown words worth adding to aliases.yaml, most frequent first."""
        counts: Counter[tuple[str, str | None]] = Counter()
        examples: dict[tuple[str, str | None], str] = defaultdict(str)
        for result in results:
            if result.status == "matched" and "spelling:" not in result.reason:
                continue
            for word in set(extract(clean(result.input).text, self._codes).text.split()):
                key = (word, result.make)
                counts[key] += 1
                examples[key] = examples[key] or result.input
        merged: dict[tuple[str, str, str | None], AliasSuggestion] = {}
        for (word, make), count in counts.items():
            guess = self._matcher.suggest(word, make)
            if guess is None:
                continue
            key = (word, guess.make, guess.model)
            known = merged.get(key)
            merged[key] = AliasSuggestion(
                word,
                count + (known.count if known else 0),
                guess.make,
                guess.model,
                guess.similarity,
                known.example if known else examples[word, make],
            )
        frequent = [suggestion for suggestion in merged.values() if suggestion.count >= min_count]
        return sorted(frequent, key=lambda s: (-s.count, -s.similarity, s.word))

    def _normalize(self, name: str) -> Result:
        extraction = extract(clean(name).text, self._codes)
        match = self._matcher.match(extraction)
        return Result(
            input=name,
            make=match.make,
            model=match.model,
            year_from=extraction.year_from,
            year_to=extraction.year_to,
            generation=extraction.generation,
            confidence=match.confidence,
            status=match.status,
            reason=match.reason if name.strip() else "empty name",
            matched_alias=match.matched_alias,
        )


def normalize_one(name: str) -> Result:
    """Normalize one name with the default settings."""
    return Normalizer().normalize_one(name)


def normalize_many(names: Iterable[str]) -> list[Result]:
    """Normalize names with the default settings."""
    return list(Normalizer().normalize_many(names))
