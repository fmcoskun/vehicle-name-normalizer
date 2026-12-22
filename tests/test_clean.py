import unicodedata

import pytest

from vnorm.clean import clean, compact


@pytest.mark.parametrize(
    ("raw", "text"),
    [
        ("Citroën", "citroen"),
        (unicodedata.normalize("NFD", "Citroën"), "citroen"),
        ("ŠKODA", "skoda"),
        ("TOFAŞ Doğan", "tofas dogan"),
        ("ISUZU / İsuzu / ısuzu", "isuzu isuzu isuzu"),
        ("Fiat Doblò", "fiat doblo"),
        ("  VW_Golf--mk7 ", "vw golf mk7"),
        ("Golf™ (Mk7), blue", "golf mk7 blue"),
        ("mercedes-benz/c.class", "mercedes benz c class"),
        ("", ""),
        (" _-/. ", ""),
    ],
)
def test_text(raw: str, text: str) -> None:
    assert clean(raw).text == text


@pytest.mark.parametrize(
    ("raw", "text"),
    [
        ("Golf 2015-2018", "golf 2015-2018"),
        ("Golf_2015–18", "golf 2015-18"),
        ("Golf 2015 – 2018", "golf 2015-2018"),
        ("Golf-15-18.jpg", "golf 15-18 jpg"),
        ("Ram 1500 - 2019", "ram 1500 2019"),
        ("Golf 14 - 18", "golf 14-18"),
        ("Golf 2014- ön cam", "golf 2014+ on cam"),
        ("Golf 14+", "golf 14+"),
        ("Golf 14- 4 kapı", "golf 14+ 4 kapi"),
        ("1+1 koltuk", "1 1 koltuk"),
        ("golf-mk7-2015", "golf mk7 2015"),
        ("Saab 9-3", "saab 9-3"),
        ("Golf 1.6TDI", "golf 1.6tdi"),
        ("golf.2014.1.6.xlsx", "golf 2014 1.6 xlsx"),
        ("Silverado ’19", "silverado '19"),
        ("Kia cee´d", "kia cee'd"),
    ],
)
def test_meaningful_separators_are_kept(raw: str, text: str) -> None:
    assert clean(raw).text == text


@pytest.mark.parametrize("raw", ["F-150", "F150", "F 150", "f_150", "F‑150"])
def test_f150_variants_share_a_compact_key(raw: str) -> None:
    assert clean(raw).compact == "f150"
    assert compact(raw) == "f150"


def test_hyphenated_name_is_recoverable_from_display() -> None:
    name = clean("  Ford   F-150 ")
    assert name.display == "Ford F-150"
    assert name.text == "ford f 150"


def test_display_keeps_case_and_accents() -> None:
    assert clean(unicodedata.normalize("NFD", " Citroën  C4 ")).display == "Citroën C4"
    assert clean("  VW_Golf--mk7 ").display == "VW_Golf--mk7"
