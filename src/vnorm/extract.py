"""Extraction of years and generation codes from cleaned text."""

import re
from collections.abc import Collection
from dataclasses import dataclass
from datetime import date

MIN_YEAR = 1950

# A number followed by one of these is a size, weight or power, not a year.
_UNITS = frozenset({"cc", "ccm", "cm3", "kg", "km", "hp", "ps", "bg", "kw"})
_MIN_CC = 600  # "Peugeot 206 CC" is a car, not an engine size

_CHAIN = re.compile(r"\d+(?:-\d+)+")
_DATE = re.compile(r"(?:19|20)\d\d-(?:0?[1-9]|1[0-2])-\d\d?|\d\d?-\d\d?-(?:19|20)\d\d")
_SHORT_YEAR = re.compile(r"(.*[^\d'])?'(\d\d)")
_MK = re.compile(r"mk(\d{1,2}(?:\.5)?)")
_MK_NUMBER = re.compile(r"\d{1,2}(?:\.5)?")
_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8}
_CODE_LETTERS = re.compile(r"[a-z]{1,2}")  # "W-220" and "R 50" arrive as "w 220", "r 50"
_OPEN_YEAR = re.compile(r"(\d\d|\d{4})\+")  # "14-" and "2014+" after cleaning
_LATER = ("sonrasi",)  # "2014 sonrası" and "2014 ve sonrası"

# Peugeot 2008 is the one common model name that is also a plausible year.
_PEUGEOT_MODEL = re.compile(r"[1-9]0{1,2}\d")

Years = tuple[int, int | None]


@dataclass(frozen=True)
class Extraction:
    """Years and generation found in a name, and the text left for matching."""

    year_from: int | None
    year_to: int | None  # None with a year_from: open-ended, "2014-"
    generation: str | None
    text: str


def extract(text: str, codes: Collection[str] = (), max_year: int | None = None) -> Extraction:
    """Extract years and a generation code from text returned by ``normalize_text``.

    ``codes`` are the known generation codes. ``max_year`` defaults to next year.
    """
    if max_year is None:
        max_year = date.today().year + 1
    generation, tokens = _take_generation(text.split(), codes)
    years, tokens = _take_years(tokens, max_year)
    year_from, year_to = years or (None, None)
    return Extraction(year_from, year_to, generation, " ".join(tokens))


def is_quantity(tokens: list[str], i: int) -> bool:
    """Tell if token i is a number followed by a unit, such as "1600 cc" or "110 hp"."""
    if i + 1 >= len(tokens) or tokens[i + 1] not in _UNITS or not tokens[i][-1:].isdecimal():
        return False
    is_volume = tokens[i + 1] in {"cc", "ccm"}
    return not (is_volume and tokens[i].isdecimal() and int(tokens[i]) < _MIN_CC)


def _take_generation(tokens: list[str], codes: Collection[str]) -> tuple[str | None, list[str]]:
    """Take the first code. Any further one stays in the text, as a sign of ambiguity."""
    known = {code.casefold(): code for code in codes}
    for i, token in enumerate(tokens):
        following = tokens[i + 1] if i + 1 < len(tokens) else ""
        if token in known:
            return known[token], tokens[:i] + tokens[i + 1 :]
        if _CODE_LETTERS.fullmatch(token) and following.isdecimal() and token + following in known:
            return known[token + following], tokens[:i] + tokens[i + 2 :]
        if match := _MK.fullmatch(token):
            return f"Mk{match[1]}", tokens[:i] + tokens[i + 1 :]
        if token == "mk" and _MK_NUMBER.fullmatch(following):
            return f"Mk{following}", tokens[:i] + tokens[i + 2 :]
        if token == "mk" and following in _ROMAN:
            return f"Mk{_ROMAN[following]}", tokens[:i] + tokens[i + 2 :]
    return None, tokens


def _take_years(tokens: list[str], max_year: int) -> tuple[Years | None, list[str]]:
    """Take a range if there is one, then an open-ended year, then the last single year."""
    # A full date in a file name says when the file was made, not the model year.
    tokens = _mark_open_years([token for token in tokens if not _DATE.fullmatch(token)])
    tokens, model_index = _find_peugeot_2008(tokens, max_year)
    usable = [i for i in range(len(tokens)) if i != model_index and not is_quantity(tokens, i)]
    for i in usable:
        if found := _range_at(tokens, i, max_year):
            years, width, rest = found
            return years, tokens[:i] + rest + tokens[i + width :]
    for i in usable:
        if (match := _OPEN_YEAR.fullmatch(tokens[i])) and (year := _parse_year(match[1], max_year)):
            return (year, None), tokens[:i] + tokens[i + 1 :]
    for i in reversed(usable):
        if single := _single_year(tokens[i], max_year):
            year, rest = single
            return (year, year), tokens[:i] + rest + tokens[i + 1 :]
    return None, tokens


def _mark_open_years(tokens: list[str]) -> list[str]:
    """Turn "2014 sonrasi" and "2014 ve sonrasi" into "2014+"."""
    marked: list[str] = []
    for token in tokens:
        before = marked[:-1] if marked[-1:] == ["ve"] else marked
        if token in _LATER and before and before[-1].isdecimal():
            marked = [*before[:-1], before[-1] + "+"]
        else:
            marked.append(token)
    return marked


def _range_at(tokens: list[str], i: int, max_year: int) -> tuple[Years, int, list[str]] | None:
    """Return the range starting at token i, the tokens it spans and what is left of them."""
    parts = _chain_parts(tokens[i])
    for j in range(len(parts) - 1):
        if years := _parse_range(parts[j], parts[j + 1], max_year):
            return years, 1, parts[:j] + parts[j + 2 :]
    # "'15-'18" arrives here as "'15 '18".
    if i + 1 < len(tokens) and tokens[i + 1].startswith("'"):
        start, end = (_SHORT_YEAR.fullmatch(token) for token in tokens[i : i + 2])
        if start and end and (years := _parse_range(start[2], end[2], max_year)):
            return years, 2, [start[1]] if start[1] else []
    return None


def _chain_parts(token: str) -> list[str]:
    """Split "2015-2018" or "'15-18" into its numbers; empty for other tokens."""
    chain = token.removeprefix("'")
    return chain.split("-") if _CHAIN.fullmatch(chain) else []


def _parse_range(start: str, end: str, max_year: int) -> Years | None:
    """Parse 2015-2018, 2015-18 or 15-18. "05-2018" is a month and a year, not a range."""
    if len(start) == 2 and len(end) == 4:
        return None
    first, last = _parse_year(start, max_year), _parse_year(end, max_year)
    if first is None or last is None:
        return None
    if first > last:
        # Swapped full years are still clear; "2018-05" is not a range.
        return (last, first) if len(start) == len(end) == 4 else None
    return first, last


def _single_year(token: str, max_year: int) -> tuple[int, list[str]] | None:
    """Return the year in a token such as 2019, '19 or 1500-2019, and what is left of it."""
    if match := _SHORT_YEAR.fullmatch(token):
        year = _parse_year(match[2], max_year)
        return (year, [match[1]] if match[1] else []) if year else None
    parts = _chain_parts(token) or [token]
    for j in reversed(range(len(parts))):
        if len(parts[j]) == 4 and (year := _parse_year(parts[j], max_year)):
            return year, parts[:j] + parts[j + 1 :]
    return None


def _parse_year(digits: str, max_year: int) -> int | None:
    """Parse a 2- or 4-digit year between MIN_YEAR and max_year."""
    if not digits.isdecimal() or len(digits) not in (2, 4):
        return None
    year = int(digits)
    if len(digits) == 2:
        year += 2000 if 2000 + year <= max_year else 1900
    return year if MIN_YEAR <= year <= max_year else None


def _find_peugeot_2008(tokens: list[str], max_year: int) -> tuple[list[str], int | None]:
    """Return the tokens and the index of "2008" where it is the Peugeot model.

    It is the model right after "peugeot" or next to another year, unless the name has
    another Peugeot model number. "2008-2018" after "peugeot" is split into model and year.
    """
    others = [token for token in tokens if token != "2008"]
    if "peugeot" not in tokens or any(_PEUGEOT_MODEL.fullmatch(token) for token in others):
        return tokens, None
    i = tokens.index("peugeot") + 1
    if i < len(tokens):
        if tokens[i] == "2008":
            return tokens, i
        head, _, tail = tokens[i].partition("-")
        if head == "2008" and len(tail) >= 4:
            return [*tokens[:i], head, tail, *tokens[i + 1 :]], i
    if "2008" in tokens and any(_single_year(token, max_year) for token in others):
        return tokens, tokens.index("2008")
    return tokens, None
