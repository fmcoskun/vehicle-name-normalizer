import pytest
from build_reference import MANUAL, VPIC, WIKIDATA, Model, fold_generations, merge, strip_make

from vnorm.clean import compact


def models(source: str, *names: str) -> dict[str, Model]:
    return {compact(name): Model(name, {source}) for name in names}


@pytest.mark.parametrize(
    ("label", "prefixes", "name"),
    [
        ("Škoda Octavia", ["skoda"], "Octavia"),
        ("VW Golf", ["volkswagen", "vw"], "Golf"),
        ("Rolls-Royce Ghost", ["rolls", "rolls royce"], "Ghost"),
        ("Alfa Romeo 156", ["fiat"], None),
        ("Fiatagri 80", ["fiat"], None),
        ("Fiat", ["fiat"], ""),
    ],
)
def test_strip_make(label: str, prefixes: list[str], name: str | None) -> None:
    assert strip_make(label, prefixes) == name


def test_fold_generations() -> None:
    raw = models(WIKIDATA, "Golf", "Golf Mk7", "Clio IV", "Uno I", "Uno II", "Model X", "Astra H")
    folded = fold_generations(raw, {"clio"})
    # "Model X" and "Astra H" stay, because nothing shows that "Model" and "Astra" exist.
    assert {model.name for model in folded.values()} == {
        "Golf", "Clio", "Uno", "Model X", "Astra H",
    }  # fmt: skip


def test_merge() -> None:
    manual = {
        "models": {"BMW": ["X1", "iX3"]},
        "exclude_patterns": ["Concept"],
        "exclude_patterns_by_make": {"BMW": [r"^E\d\d$"]},
        "exclude": {"BMW": ["Junk"]},
    }
    parts = [
        models(WIKIDATA, "3 Series", "X1", "E46", "X9 Concept", "Junk"),
        models(VPIC, "320i", "x1", "BMW"),
    ]
    merged = merge("BMW", parts, manual, {"3 Series": ["320i"]})
    assert {model.name: model.sources for model in merged.values()} == {
        "3 Series": {WIKIDATA},
        "X1": {WIKIDATA, VPIC},
        "iX3": {MANUAL},
    }
