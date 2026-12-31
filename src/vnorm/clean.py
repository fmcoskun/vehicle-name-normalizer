"""Text cleaning applied before extraction and matching."""

import re
import unicodedata
from dataclasses import dataclass

# Must run before NFKD, which would split some of these into a space plus a mark.
_PUNCTUATION = str.maketrans(
    {
        **dict.fromkeys("‐‑‒–—―−", "-"),
        **dict.fromkeys("‘’‛′`´", "'"),
        **dict.fromkeys("®™©", " "),
    }
)

# Letters that NFKD does not decompose into a base letter plus an accent.
_LETTERS = str.maketrans({"ı": "i", "ø": "o", "ł": "l", "đ": "d", "æ": "ae", "œ": "oe"})

_WHITESPACE = re.compile(r"\s+")
_SPACED_YEAR_RANGE = re.compile(r"\b((?:19|20)?\d\d)\s*-\s*((?:19|20)?\d\d)\b")
# A year with a trailing hyphen or plus and no end year, "14-" or "2014+", is open-ended.
_OPEN_YEAR = re.compile(r"(?<![\w.'+-])(\d\d|\d{4})\s*[-+](?!\s*[-+]?\s*\d\d)")

# Separators that carry meaning: "2015-2018", "15-18", "9-3", "1.6", "2014+" and "RN-80-85".
_NUMBER_CHAIN = r"(?<![^\W_])\d+(?:-\d+)+(?![^\W_])"
_DECIMAL_POINT = r"(?<=\d)(?<!\d\d)\.(?=\d(?!\d))"
_OPEN_END = r"(?<![^\W_])(?:\d\d|\d{4})\+(?= |$)"
# A chassis or part code such as "RN-80-85" is kept whole, so its numbers are not years.
_CODE_CHAIN = r"(?<![^\W_])[^\W\d_]{1,3}-\d+(?:-\d+)+(?![^\W_])"
_SEPARATOR = re.compile(rf"({_CODE_CHAIN}|{_NUMBER_CHAIN}|{_DECIMAL_POINT}|{_OPEN_END})|[^\w\s']|_")
_NON_ALPHANUMERIC = re.compile(r"[\W_]+")


@dataclass(frozen=True)
class CleanName:
    """The forms of a name used by later steps."""

    display: str  # original spelling, tidy whitespace: "Ford F-150"
    text: str  # lowercase, no accents, separators as spaces: "ford f 150"

    @property
    def compact(self) -> str:
        """Spelling-independent key: F-150, F150 and F 150 all give "f150"."""
        return compact(self.text)


def strip_accents(value: str) -> str:
    """Replace accented letters with their base letters."""
    decomposed = unicodedata.normalize("NFKD", value.translate(_LETTERS))
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def collapse_whitespace(value: str) -> str:
    """Trim the ends and reduce each run of whitespace to one space."""
    return _WHITESPACE.sub(" ", value).strip()


def compact(value: str) -> str:
    """Return the letters and digits only, for comparing spelling variants."""
    return _NON_ALPHANUMERIC.sub("", normalize_text(value))


def normalize_text(value: str) -> str:
    """Return the form used for matching.

    Separators become spaces, except hyphens between numbers and decimal points,
    which year and engine-size extraction needs. Apostrophes stay for "'19", and an
    open-ended year becomes "2014+".
    """
    # NFKD can yield new capitals and casefold new accents, so strip on both sides.
    text = strip_accents(value.translate(_PUNCTUATION)).casefold()
    text = strip_accents(text)
    text = _SPACED_YEAR_RANGE.sub(r"\1-\2", text)
    text = _OPEN_YEAR.sub(r"\1+ ", text)
    text = _SEPARATOR.sub(lambda match: match.group(1) or " ", text)
    return collapse_whitespace(text)


def clean(value: str) -> CleanName:
    """Clean one raw vehicle name."""
    display = collapse_whitespace(unicodedata.normalize("NFC", value))
    return CleanName(display=display, text=normalize_text(value))
