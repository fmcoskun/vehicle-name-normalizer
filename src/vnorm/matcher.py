"""Matching of make and model, and scoring of the result."""

import re
from collections import defaultdict
from dataclasses import dataclass, replace

from rapidfuzz import fuzz, process

from vnorm.clean import normalize_text
from vnorm.config import Thresholds
from vnorm.extract import Extraction, is_quantity
from vnorm.models import Reference

MAX_WINDOW = 5  # longest name in tokens
MIN_FUZZY_LENGTH = 4
MAKE_CUTOFF = 80
MODEL_CUTOFF = 82
SUGGESTION_CUTOFF = 80

# Points taken off 100.
ALIAS_MAKE = 3
ALIAS_MODEL = 2
FUZZY = 2  # plus the missing similarity
NO_YEAR = 5
NO_YEAR_BUT_GENERATION = 2
NO_MODEL = 25
NO_MAKE = 12
AMBIGUOUS = 17
DISTANT_SHORT_MODEL = 12
UNKNOWN_WORD = 3
MAX_UNKNOWN_WORDS = 9
UNKNOWN_WORD_COMMON_MAKE = 10
UNKNOWN_WORD_NO_MAKE = 20
COMMON_MAKE_ALONE = 50

# Makes that are also ordinary words or units: "mini fridge", "500 mg", "car seat".
COMMON_WORD_MAKES = frozenset(
    "mini smart ram seat rover mg ds lotus jaguar lincoln dodge tata saab man austin".split()
)

# Of those, the ones whose word may well appear in a name of another vehicle: "seat cover".
EVERYDAY_WORD_MAKES = frozenset("mini smart ram seat rover mg ds man".split())

# Model names that look like codes: "C15", "XC90", "S500".
CODE_SHAPES = frozenset({"a99", "aa99", "a999"})

# Makes named together with their parent company, as in "Great Wall Haval H6".
PARENT_MAKES = {"haval": "great-wall"}

# Words that say the text is about a vehicle.
VEHICLE_WORDS = frozenset("bus kamyon kamyonet midibus minibus otobus tir truck".split())

# Body and trim words. Some are also names of old models (Audi Quattro, Toyota Comfort), so
# they are only taken as the model if there is nothing better.
TRIM_WORDS = frozenset(
    """active allroad avant break cabrio cabriolet cargo classic combi comfort compact coupe crew
    custom deluxe electric elegance elegant estate europa exclusive executive express
    facelift gt hatchback hybrid life limited limousine line maxi new pickup plus premium
    prestige quattro roadster sedan series special spider sport sportback sports standard
    station style tourer touring trend truck turbo van variant wagon""".split()
)

# Words that say nothing against a match: engines, gearboxes, file name endings, and the
# glass, body and vehicle-type words of Turkish glass catalogues.
NEUTRAL_WORDS = TRIM_WORDS | frozenset(
    """arka cam door front glass kapi left on rear right sag sol window windscreen windshield yan
    acilir ant bel belediye bg bom bus bz cami dekor dlk duz gizli gri gx gxg hb isicam jeep
    kamera kamyon kamyonet kel kelebek kepce kisa komp komple koyu kp lam lastikli mbus midibus
    minibus mpv oto otobus oyuk oyuklu panoramik rhd rzt sab sabit sabt sase saseli sdn sens
    sensorlu serg srg stoplu stw surgu suv temperli termal tir ust ustu uzun yekpare yesil yg ym
    yy
    automatic benzin bluehdi cdi cdti cng crdi csv dci diesel dizel doc docx dsg ecoboost fsi
    gdi hdi jpeg jpg jtd kasa lpg manual model multijet otomatik pdf petrol png puretech tce tdci
    tdi tfsi tsi vti vtec xdrive xls xlsx""".split()
)

_NOT_ALPHANUMERIC = re.compile(r"[\W_]+")
_DECIMAL = re.compile(r"\d\.\d.*")

Span = range


@dataclass(frozen=True)
class Match:
    """Make and model found in a name."""

    make: str | None
    model: str | None
    confidence: int
    status: str
    reason: str
    matched_alias: str | None


@dataclass(frozen=True)
class Guess:
    """The known name closest to an unknown word."""

    make: str
    model: str | None
    similarity: int


@dataclass(frozen=True)
class Hit:
    """A make or model found at some tokens."""

    id: str
    span: Span
    alias: str | None = None
    similarity: float = 100.0

    @property
    def is_fuzzy(self) -> bool:
        return self.similarity < 100


@dataclass(frozen=True)
class Reading:
    """One way to read a name. ``make`` is None if only a model was found."""

    make_id: str
    make: Hit | None
    model: Hit | None
    ambiguity: str | None = None
    foreign: Hit | None = None  # a model of another make, as in "Ford Golf"

    @property
    def used(self) -> frozenset[int]:
        spans = [hit.span for hit in (self.make, self.model, self.foreign) if hit]
        return frozenset(i for span in spans for i in span)


class Matcher:
    """Finds makes and models of the reference data in extracted text."""

    def __init__(self, reference: Reference, thresholds: Thresholds | None = None) -> None:
        self.reference = reference
        self.thresholds = thresholds or Thresholds()
        self._makes: dict[str, tuple[str, str | None]] = {}  # key -> make_id, alias
        self._models: dict[str, dict[str, tuple[str, str | None]]] = defaultdict(dict)
        self._makes_of_model: dict[str, set[str]] = defaultdict(set)  # key -> make_ids
        self._models_of_code: dict[str, set[str]] = defaultdict(set)

        for make in reference.makes.values():
            self._makes[_key(normalize_text(make.name))] = (make.make_id, None)
        for alias, make_id in reference.make_aliases.items():
            self._makes.setdefault(_key(alias), (make_id, alias))
        for model in reference.models.values():
            self._models[model.make_id][_key(normalize_text(model.name))] = (model.model_id, None)
        for make_id, aliases in reference.model_aliases.items():
            for alias, model_id in aliases.items():
                self._models[make_id].setdefault(_key(alias), (model_id, alias))
        for make_id, models in self._models.items():
            for key in models:
                self._makes_of_model[key].add(make_id)
        for generation in reference.generations:
            self._models_of_code[generation.code].add(generation.model_id)

    def match(self, extraction: Extraction) -> Match:
        """Match the text left after extraction."""
        tokens = extraction.text.split()
        reading = self._read(tokens, extraction)
        if reading is None:
            return Match(None, None, 0, "unmatched", "no known make or model", None)
        return self._score(reading, tokens, extraction)

    def suggest(self, word: str, make: str | None) -> Guess | None:
        """Guess what an unknown word means: a make, or a model of the make if that is known."""
        if not word.isalpha() or not self._may_be_typo([word], range(1), word):
            return None
        if word in self._makes:
            return None
        best: tuple[float, str, str | None] | None = None
        found = process.extractOne(
            word, self._makes.keys(), scorer=fuzz.ratio, score_cutoff=SUGGESTION_CUTOFF
        )
        if found:
            best = (found[1], self._makes[found[0]][0], None)
        for make_id, models in self._models.items():
            if make is not None and self.reference.makes[make_id].name != make:
                continue
            found = process.extractOne(
                word, models.keys(), scorer=fuzz.ratio, score_cutoff=SUGGESTION_CUTOFF
            )
            if found and (best is None or found[1] > best[0]):
                best = (found[1], make_id, models[found[0]][0])
        if best is None:
            return None
        similarity, make_id, model_id = best
        model = self.reference.models[model_id].name if model_id else None
        return Guess(self.reference.makes[make_id].name, model, round(similarity))

    # Reading

    def _read(self, tokens: list[str], extraction: Extraction) -> Reading | None:
        named = [self._with_model(make, tokens, extraction) for make in self._find_makes(tokens)]
        if ram := self._read_ram(named, extraction):
            return ram
        model_only = self._read_model_only(tokens)
        # "Range Rover" is a model of Land Rover, not of Rover.
        inside = [r for r in named if model_only and r.used < model_only.used and not r.model]
        if inside and len(inside) == len(named):
            return model_only
        with_model = sorted(
            (r for r in named if r.model), key=lambda r: (-len(r.used), r.model.is_fuzzy)
        )
        if with_model:
            return self._flag_other_model(self._flag_second_vehicle(with_model), tokens)
        if not named or all(r.make_id in COMMON_WORD_MAKES for r in named):
            fuzzy = self._read_fuzzy_make(tokens, extraction)
            if fuzzy:
                return fuzzy
        if named:
            best = min(named, key=lambda r: r.make_id in COMMON_WORD_MAKES)
            return self._explain_foreign_model(best, model_only)
        return model_only

    def _find_makes(self, tokens: list[str]) -> list[Hit]:
        """Return each make in the text once, ignoring makes inside a longer one."""
        hits: list[Hit] = []
        for span, key in _windows(tokens, frozenset()):
            if key in self._makes and not any(_overlap(span, hit.span) for hit in hits):
                make_id, alias = self._makes[key]
                if all(hit.id != make_id for hit in hits):
                    hits.append(Hit(make_id, span, alias))
        return hits

    def _with_model(self, make: Hit, tokens: list[str], extraction: Extraction) -> Reading:
        model, ambiguity = self._find_model(make, tokens)
        if model is None and extraction.generation:
            code = _key(extraction.generation.casefold())
            if code in self._models[make.id]:
                # "Infiniti G20": the code of a BMW, but a model of this make.
                return Reading(make.id, make, Hit(self._models[make.id][code][0], range(0)))
            # "BMW E46": the code names the model.
            ids = {
                model_id
                for model_id in self._models_of_code[extraction.generation]
                if self.reference.models[model_id].make_id == make.id
            }
            if len(ids) == 1:
                model = Hit(ids.pop(), range(0), extraction.generation)
        return Reading(make.id, make, model, ambiguity)

    def _find_model(self, make: Hit, tokens: list[str]) -> tuple[Hit | None, str | None]:
        """Find the model among those of the make: exact name or alias first, then fuzzy."""
        models = self._models[make.id]
        used = frozenset(make.span)
        hits = [
            Hit(models[key][0], span, models[key][1])
            for span, key in _windows(tokens, used)
            if key in models
        ]
        if not hits:
            return self._find_fuzzy_model(models, tokens, used)

        def rank(hit: Hit) -> tuple:
            words = {tokens[i] for i in hit.span}
            length = sum(len(tokens[i]) for i in hit.span)
            is_next = hit.span.start == make.span.stop
            return (words <= TRIM_WORDS, not is_next, -length, hit.alias is not None)

        best = min(hits, key=rank)
        best_words = "".join(tokens[i] for i in best.span)
        for hit in hits:
            words = "".join(tokens[i] for i in hit.span)
            is_real_name = len(words) >= 4 and words.isalpha() and words not in TRIM_WORDS
            # "A4 A6" and "3008 5008" are two models; "Transit 300" is one.
            is_real_name = is_real_name or (
                "9" in _shape(words) and _shape(words) == _shape(best_words)
            )
            # "Visa C15": a code-like name next to a word name.
            is_real_name = is_real_name or (_shape(words) in CODE_SHAPES and best_words.isalpha())
            if hit.id != best.id and not _overlap(hit.span, best.span) and is_real_name:
                return best, f"also names {self.reference.models[hit.id].name}"
        return best, None

    def _find_fuzzy_model(
        self, models: dict[str, tuple[str, str | None]], tokens: list[str], used: frozenset[int]
    ) -> tuple[Hit | None, str | None]:
        found: dict[str, Hit] = {}
        for span, key in _windows(tokens, used, longest=3):
            if not self._may_be_typo(tokens, span, key):
                continue
            for name, similarity, _ in process.extract(
                key, models.keys(), scorer=fuzz.ratio, score_cutoff=MODEL_CUTOFF, limit=5
            ):
                model_id, alias = models[name]
                known = found.get(model_id)
                if _digits(name) == _digits(key) and (
                    known is None or similarity > known.similarity
                ):
                    found[model_id] = Hit(model_id, span, alias, min(similarity, 99.9))
        if not found:
            return None, None
        ranked = sorted(found.values(), key=lambda hit: -hit.similarity)
        if len(ranked) > 1 and ranked[0].similarity - ranked[1].similarity < 5:
            return ranked[0], f"could also be {self.reference.models[ranked[1].id].name}"
        return ranked[0], None

    def _read_fuzzy_make(self, tokens: list[str], extraction: Extraction) -> Reading | None:
        """Read a misspelled make, but only if one of its models follows."""
        readings = []
        for span, key in _windows(tokens, frozenset(), longest=2):
            if not key.isalpha() or not self._may_be_typo(tokens, span, key):
                continue
            found = process.extractOne(
                key, self._makes.keys(), scorer=fuzz.ratio, score_cutoff=MAKE_CUTOFF
            )
            if found:
                make_id, alias = self._makes[found[0]]
                make = Hit(make_id, span, alias, min(found[1], 99.9))
                readings.append(self._with_model(make, tokens, extraction))
        readings = [r for r in readings if r.model and r.model.span]
        return max(readings, key=lambda r: r.make.similarity, default=None)

    def _may_be_typo(self, tokens: list[str], span: Span, key: str) -> bool:
        """Tell if a text may be a misspelled name: not if it is a correct one, or a known word."""
        return (
            len(key) >= MIN_FUZZY_LENGTH
            and not key.isdecimal()
            and key not in self._makes_of_model
            and not any(
                tokens[i] in NEUTRAL_WORDS
                or (len(tokens[i]) >= MIN_FUZZY_LENGTH and tokens[i] in self._makes_of_model)
                for i in span
            )
        )

    def _read_model_only(self, tokens: list[str]) -> Reading | None:
        """Read a name without a make, such as "Golf 2014"."""
        for span, key in _windows(tokens, frozenset()):
            makes = self._makes_of_model.get(key)
            is_joined_number = len(span) > 1 and key.isdecimal()
            if not makes or key in TRIM_WORDS or len(key) < 2 or is_joined_number:
                continue
            make_id = min(makes)
            model_id, alias = self._models[make_id][key]
            ambiguity = None
            if len(makes) > 1:
                names = sorted(self.reference.makes[m].name for m in makes)
                more = f" and {len(names) - 5} more" if len(names) > 5 else ""
                ambiguity = f"model of several makes: {', '.join(names[:5])}{more}"
            return Reading(
                "" if ambiguity else make_id, None, Hit(model_id, span, alias), ambiguity
            )
        return None

    def _flag_second_vehicle(self, readings: list[Reading]) -> Reading:
        """Return the first reading, marked if another one is as good or names another vehicle."""
        best = readings[0]
        for other in readings[1:]:
            if other.model.is_fuzzy:
                continue
            separate = other.model.span and not _overlap(other.model.span, best.model.span)
            if len(other.used) == len(best.used) or (separate and not other.used & best.used):
                make = self.reference.makes[other.make_id].name
                model = self.reference.models[other.model.id].name
                return replace(best, ambiguity=f"could also be {make} {model}")
        return best

    def _flag_other_model(self, reading: Reading, tokens: list[str]) -> Reading:
        """Mark a name that also has a model of another make: "C.Jumper/F.Ducato/P.Boxer"."""
        if reading.ambiguity:
            return reading
        for span, key in _windows(tokens, reading.used):
            words = {tokens[i] for i in span}
            if words & NEUTRAL_WORDS:
                continue
            other_make = self._makes.get(key, ("",))[0]
            is_parent = PARENT_MAKES.get(reading.make_id) == other_make
            if other_make not in ("", reading.make_id, *EVERYDAY_WORD_MAKES) and not is_parent:
                return replace(reading, ambiguity=f"also names {self._make_name(other_make)}")
            makes = self._makes_of_model.get(key, set()) - {reading.make_id}
            is_word = len(key) >= 4 and key.isalpha() and key not in TRIM_WORDS
            is_code = len(key) >= 3 and _shape(key) in CODE_SHAPES  # "C25", "XC90"
            if makes and (is_word or is_code):
                make_id = min(makes)
                model = self.reference.models[self._models[make_id][key][0]].name
                make = self.reference.makes[make_id].name
                more = " or another make" if len(makes) > 1 else ""
                return replace(reading, ambiguity=f"could also be {make} {model}{more}")
        return reading

    def _make_name(self, make_id: str) -> str:
        return self.reference.makes[make_id].name

    def _explain_foreign_model(self, reading: Reading, model_only: Reading | None) -> Reading:
        """Say so if the model belongs to another make, as in "Ford Golf"."""
        if model_only and model_only.make_id and not model_only.used & reading.used:
            name = self.reference.models[model_only.model.id].name
            if len(name) > 2 and not name.isdecimal():
                return replace(reading, foreign=model_only.model)
        return reading

    def _read_ram(self, readings: list[Reading], extraction: Extraction) -> Reading | None:
        """Ram was a Dodge model until 2010 and is a make since then."""
        by_make = {reading.make_id: reading for reading in readings}
        ram, dodge = by_make.get("ram"), by_make.get("dodge")
        if ram is None or ram.model is None:
            return None
        note = "brand split from Dodge in 2010"
        is_new = extraction.year_from is not None and extraction.year_from > 2010
        is_old = extraction.year_to is not None and extraction.year_to < 2010
        if dodge is None:
            return ram if is_new else replace(ram, ambiguity=note)
        if is_new:
            return ram
        old = replace(dodge, model=Hit("dodge-ram", ram.make.span), ambiguity=None)
        return old if is_old else replace(old, ambiguity=note)

    # Scoring

    def _score(self, reading: Reading, tokens: list[str], extraction: Extraction) -> Match:
        lost = 0.0
        reasons = []
        make, model = reading.make, reading.model
        for hit, points in ((make, ALIAS_MAKE), (model, ALIAS_MODEL)):
            if hit is None:
                continue
            words = " ".join(tokens[i] for i in hit.span) or hit.alias
            if hit.is_fuzzy:
                lost += FUZZY + 100 - hit.similarity
                reasons.append(f"spelling: {words}")
            elif hit.alias:
                lost += points
                kind = "alias" if hit.span else "generation code"
                reasons.append(f"{kind}: {hit.alias}")
        if make is None and not self._names_its_make(model):
            lost += NO_MAKE
            reasons.append("make not given")
        if model is None:
            lost += NO_MODEL
            reasons.append("model not found")
            if reading.foreign:
                foreign = self.reference.models[reading.foreign.id]
                owner = self.reference.makes[foreign.make_id].name
                reasons[-1] = f"{foreign.name} is a {owner} model"
            # "MAN otobüs" names a vehicle; "man of steel" does not.
            if reading.make_id in COMMON_WORD_MAKES and not VEHICLE_WORDS & set(tokens):
                lost += COMMON_MAKE_ALONE
        elif make and self._is_short(model, tokens) and _distance(make.span, model.span) > 0:
            lost += DISTANT_SHORT_MODEL
            reasons.append("model is far from the make")
        if reading.ambiguity:
            lost += AMBIGUOUS
            reasons.append(reading.ambiguity)
        lost += self._unknown_words_penalty(reading, tokens, reasons)
        if extraction.year_from is None:
            lost += NO_YEAR_BUT_GENERATION if extraction.generation else NO_YEAR
            reasons.append("year missing")

        confidence = max(0, round(100 - lost))
        status = self.thresholds.status(confidence)
        reason = "; ".join(reasons) or "exact match"
        if status == "unmatched":
            return Match(None, None, confidence, status, reason, None)
        aliases = [hit.alias for hit in (make, model) if hit and hit.alias]
        return Match(
            self.reference.makes[reading.make_id].name if reading.make_id else None,
            self.reference.models[model.id].name if model else None,
            confidence,
            status,
            reason,
            ", ".join(aliases) or None,
        )

    def _unknown_words_penalty(
        self, reading: Reading, tokens: list[str], reasons: list[str]
    ) -> int:
        unknown = [
            token
            for i, token in enumerate(tokens)
            if i not in reading.used
            and len(token) > 1
            and token.isalpha()
            and token not in NEUTRAL_WORDS
            and self._makes.get(token, ("",))[0] != reading.make_id
        ]
        if not unknown:
            return 0
        reasons.append(f"unknown words: {' '.join(unknown[:5])}")
        if reading.make is None:
            return UNKNOWN_WORD_NO_MAKE * len(unknown)
        if reading.make_id in COMMON_WORD_MAKES:
            return UNKNOWN_WORD_COMMON_MAKE * len(unknown)
        return min(MAX_UNKNOWN_WORDS, UNKNOWN_WORD * len(unknown))

    def _names_its_make(self, model: Hit) -> bool:
        """Tell if the model name makes the make clear: "Range Rover", "Mazda3"."""
        entry = self.reference.models[model.id]
        make = _key(normalize_text(self.reference.makes[entry.make_id].name))
        return entry.name.startswith("Range Rover") or _key(
            model.alias or normalize_text(entry.name)
        ).startswith(make)

    @staticmethod
    def _is_short(model: Hit, tokens: list[str]) -> bool:
        key = "".join(tokens[i] for i in model.span)
        return bool(key) and (len(key) <= 2 or key.isdecimal())


def _key(text: str) -> str:
    """Return the letters and digits of already normalized text."""
    return _NOT_ALPHANUMERIC.sub("", text)


def _shape(text: str) -> str:
    """Return the pattern of letters and digits: "xc90" gives "aa99"."""
    return "".join("9" if char.isdecimal() else "a" for char in text)


def _digits(text: str) -> str:
    return "".join(char for char in text if char.isdecimal())


def _overlap(a: Span, b: Span) -> bool:
    return a.start < b.stop and b.start < a.stop


def _distance(a: Span, b: Span) -> int:
    """Return the number of tokens between two spans."""
    return max(b.start - a.stop, a.start - b.stop, 0)


def _windows(
    tokens: list[str], used: frozenset[int], longest: int = MAX_WINDOW
) -> list[tuple[Span, str]]:
    """Return all runs of unused tokens with their keys, longest run first.

    Leaves out engine sizes and quantities. Joins two numbers only if short: "9 3", "5 20i".
    """
    barred = {
        i
        for i, token in enumerate(tokens)
        if i in used
        or _DECIMAL.fullmatch(token)
        or is_quantity(tokens, i)
        or (i > 0 and is_quantity(tokens, i - 1))
    }
    windows = []
    for size in range(min(longest, len(tokens)), 0, -1):
        for start in range(len(tokens) - size + 1):
            span = range(start, start + size)
            if any(i in barred for i in span) or any(
                tokens[i][-1:].isdecimal()
                and tokens[i + 1][:1].isdecimal()
                and len(_digits(tokens[i] + tokens[i + 1])) > 3
                for i in span[:-1]
            ):
                continue
            if key := _key("".join(tokens[start : start + size])):
                windows.append((span, key))
    return windows
