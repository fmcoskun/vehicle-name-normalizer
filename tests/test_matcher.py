from pathlib import Path

import pytest

from vnorm.clean import clean
from vnorm.config import Thresholds, load_thresholds
from vnorm.extract import extract
from vnorm.matcher import Match, Matcher
from vnorm.reference import load_generation_codes, load_reference

MAX_YEAR = 2027
CODES = load_generation_codes()
REFERENCE = load_reference()
MATCHER = Matcher(REFERENCE)


def run(raw: str, matcher: Matcher = MATCHER) -> Match:
    return matcher.match(extract(clean(raw).text, CODES, MAX_YEAR))


@pytest.mark.parametrize(
    ("raw", "make", "model"),
    [
        # Names and aliases
        ("chevy silverado 1500 '19", "Chevrolet", "Silverado 1500"),
        ("Chevrolet Silverado 2015", "Chevrolet", "Silverado"),
        ("VW Golf mk7 1.6 TDI", "Volkswagen", "Golf"),
        ("Merc C200 2015-2018", "Mercedes-Benz", "C-Class"),
        ("Mercedes-Benz E 200 2014", "Mercedes-Benz", "E-Class"),
        ("Ford F 150", "Ford", "F-150"),
        ("Alfa Romeo 159 2008", "Alfa Romeo", "159"),
        ("BMW 3 Series 2012", "BMW", "3 Series"),
        ("BMW 320i 2012", "BMW", "3 Series"),
        ("BMW 3er 2012", "BMW", "3 Series"),
        ("BMW E46 2003", "BMW", "3 Series"),
        ("BMW 5.20i 2014", "BMW", "5 Series"),
        ("BMW 3.20 2012", "BMW", "3 Series"),
        ("Mitsubishi L200 2016", "Mitsubishi", "L200"),
        ("Land Rover Freelander 2 2010", "Land Rover", "Freelander"),
        ("Infiniti G20 1999", "Infiniti", "G20"),
        ("Renault Clio Symbol 2009", "Renault", "Symbol"),
        ("Fiat Doblo 2012", "Fiat", "Doblò"),
        ("Fiat Doblò 2012", "Fiat", "Doblò"),
        ("Kia cee'd 2010", "Kia", "Ceed"),
        ("Kia Ceed 2010", "Kia", "Ceed"),
        ("Mazda 3 2015", "Mazda", "Mazda3"),
        ("Saab 9-2X 2005", "Saab", "9-2X"),
        ("Peugeot 206 CC 2004", "Peugeot", "206"),
        ("Ford Ka 2009", "Ford", "Ka"),
        ("Ford Escape 2015", "Ford", "Escape"),
        ("Honda Civic 1600 cc 2016 front windshield", "Honda", "Civic"),
        ("Opel Corsa seat 2014", "Opel", "Corsa"),
        # A trim word is not the model
        ("Audi A4 Avant 2016", "Audi", "A4"),
        ("Audi Quattro 1985", "Audi", "Quattro"),
        ("Toyota Corolla Comfort 2008", "Toyota", "Corolla"),
        # Makes that are easy to mix up
        ("Range Rover Sport 2015", "Land Rover", "Range Rover Sport"),
        ("Land Rover Range Rover 2012", "Land Rover", "Range Rover"),
        ("Rover 75 2002", "Rover", "75"),
        ("Mini Cooper 2014", "Mini", "Cooper"),
        ("KGM Torres 2023", "SsangYong", "Torres"),
        ("Tofaş Doğan 1995", "Tofaş", "Doğan"),
        # Glass catalogue words do not count against a match
        ("MERC.SPRINTER 312 SERG.BOM.A.YAN SABT 95-06 SOL GX", "Mercedes-Benz", "Sprinter"),
        ("VW.TIGUAN SUV ARKA KAPI 16-24 2 DLK SOL Y", "Volkswagen", "Tiguan"),
        ("OPEL FRONTERA JEEP 5KP. ARKA KAPI 91-98", "Opel", "Frontera"),
        ("NISSAN URVAN VAN ÖN KAPI 82-85", "Nissan", "Urvan"),
        ("Great Wall Haval H6 2016", "Haval", "H6"),
        ("Renault 19 Europa 1998", "Renault", "19"),
        ("Lotus Europa 1970", "Lotus", "Europa"),
        ("AKİA OTOBÜS ULTRA 2016", "Akia", "Ultra"),
        ("Otokar Sultan midibüs 2010", "Otokar", "Sultan"),
        ("MAN TGX 2015", "MAN", "TGX"),
        ("MAN OTOBÜS SL 202 ÖN CAM 96-", "MAN", "SL 202"),
        ("SETRA S 417 OTOBÜS YAN CAM 2005", "Setra", "S 417"),
        ("Neoplan Cityliner 2010", "Neoplan", "Cityliner"),
        ("AUSTIN ROVER MINI METRO ARKA CAM 80-90", "Austin", "Mini Metro"),
        ("HITACHI ZAXIS KEPÇE ÖN CAM 07-", "Hitachi", "Zaxis"),
        ("Haval H6 2021", "Haval", "H6"),
        ("Great Wall Haval H6 2016", "Haval", "H6"),
        ("Citroën DS 1970", "Citroën", "DS"),
        ("DS 3 2017", "DS", "3"),
        ("Cupra Leon 2021", "Cupra", "Leon"),
        ("MG ZS 2021", "MG", "ZS"),
        ("Smart Fortwo 2010", "Smart", "Fortwo"),
        # Ram and Dodge
        ("Ram 1500 2019", "Ram", "1500"),
        ("Dodge Ram 1500 2019", "Ram", "1500"),
        ("Dodge Ram 1500 2005", "Dodge", "Ram"),
        # Typos
        ("Volkswagn Golf 2014", "Volkswagen", "Golf"),
        ("Renult Megan 2010", "Renault", "Mégane"),
    ],
)
def test_matched(raw: str, make: str, model: str) -> None:
    result = run(raw)
    assert (result.make, result.model, result.status) == (make, model, "matched"), result


@pytest.mark.parametrize(
    ("raw", "make", "model", "reason"),
    [
        ("Ram 1500", "Ram", "1500", "brand split from Dodge in 2010; year missing"),
        ("Ram 1500 2005", "Ram", "1500", "brand split from Dodge"),
        ("Dodge Ram 1500", "Dodge", "Ram", "brand split from Dodge"),
        ("Golf", "Volkswagen", "Golf", "make not given"),
        ("Ka 2010", "Ford", "Ka", "make not given"),
        ("Escape 2015", "Ford", "Escape", "make not given"),
        ("320i 2012", "BMW", "3 Series", "make not given"),
        ("Clio Symbol 2009", "Renault", "Symbol", "make not given"),
        ("Sprinter 2014", None, "Sprinter", "several makes: Dodge, Mercedes-Benz, Toyota"),
        ("DS3 2017", None, "DS3", "several makes: Citroën, DS"),
        ("Ford Golf 2014", "Ford", None, "Golf is a Volkswagen model"),
        ("Fiat Doğan 1995", "Fiat", None, "Doğan is a Tofaş model"),
        ("Ford 2014", "Ford", None, "model not found"),
        ("MAN OTOBÜS ÖN CAM 2010", "MAN", None, "model not found"),
        ("Peugeot 3008 5008 2018", "Peugeot", "3008", "also names 5008"),
        ("Audi A4 A6 2016", "Audi", "A4", "also names A6"),
        ("Ford Focus Fiesta 2010", "Ford", "Focus", "also names Fiesta"),
        ("Ford Focus / VW Golf 2010", "Ford", "Focus", "could also be Volkswagen Golf"),
        ("Dacia Dustr 2016", "Dacia", "Duster", "spelling: dustr"),
        # Glass catalogue names: one part for several vehicles
        ("CIT.JUMPER/FIAT DUCATO/P.BOXER ÖN KAPI 06- SOL", "Citroën", "Jumper", "also be Fiat"),
        ("RENAULT TRAFIC/O.VIVARO ARKA CAM 14-", "Renault", "Trafic", "also be Opel Vivaro"),
        ("PEUGEOT 4007/MITSUBISHI OUTLENDER ÖN CAM 07-", "Peugeot", "4007", "names Mitsubishi"),
        ("CITROEN VISA C15 ARKA KAPI 80-88", "Citroën", "Visa", "also names C15"),
        ("OPEL CORSA F/PEU.208 ARKA KAPI 20-", "Opel", "Corsa", "also be Peugeot 208"),
    ],
)
def test_review(raw: str, make: str | None, model: str | None, reason: str) -> None:
    result = run(raw)
    assert (result.make, result.model, result.status) == (make, model, "review"), result
    assert reason in result.reason


@pytest.mark.parametrize(
    "raw",
    [
        "golf cart battery",
        "mini fridge",
        "mini",
        "car seat",
        "seat cover 2014",
        "smart tv",
        "500 mg tablet",
        "invoice 500",
        "cherry pie",
        "man of steel 2013",
        "austin city map 2015",
        "random text here",
        "2019",
        "",
    ],
)
def test_unmatched(raw: str) -> None:
    result = run(raw)
    assert (result.make, result.model, result.status) == (None, None, "unmatched"), result
    assert result.reason


def test_no_reference_model_is_matched_to_a_wrong_make() -> None:
    wrong_make, other_model = [], []
    for model in REFERENCE.models.values():
        make = REFERENCE.makes[model.make_id].name
        result = run(f"{make} {model.name} 2015")
        if result.make not in (make, None):
            wrong_make.append((make, model.name, result))
        elif result.model != model.name:
            other_model.append((make, model.name, result))
    assert not wrong_make
    # Mostly rare variants that fall back to their base model.
    assert len(other_model) < 0.01 * len(REFERENCE.models)


def test_matched_alias_and_reason() -> None:
    result = run("chevy silverado 1500 '19")
    assert (result.matched_alias, result.reason) == ("chevy", "alias: chevy")
    assert run("Ford Focus 2014").matched_alias is None


def test_confidence_drops_with_doubt() -> None:
    names = ["Ford Focus 2014", "Ford Focus", "Focus 2014", "Focus", "Focus group meeting"]
    scores = [run(name).confidence for name in names]
    assert scores == sorted(scores, reverse=True)
    assert len(set(scores)) == len(scores)
    assert scores[0] == 100


def test_custom_thresholds() -> None:
    strict = Matcher(REFERENCE, Thresholds(matched=99, review=97))
    assert run("Ford Focus 2014", strict).status == "matched"
    assert run("VW Golf 2014", strict).status == "review"
    assert run("Ford Focus", strict).status == "unmatched"


def test_load_thresholds(tmp_path: Path) -> None:
    path = tmp_path / "vnorm.toml"
    assert load_thresholds(path) == Thresholds(90, 70)
    path.write_text("[thresholds]\nmatched = 95\n")
    assert load_thresholds(path) == Thresholds(95, 70)
    path.write_text("[thresholds]\nmatched = 60\n")
    with pytest.raises(ValueError, match="review <= matched"):
        load_thresholds(path)
    path.write_text("[thresholds]\nmatchd = 95\n")
    with pytest.raises(ValueError, match="unknown thresholds: matchd"):
        load_thresholds(path)
