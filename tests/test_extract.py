from datetime import date

import pytest

from vnorm.clean import clean
from vnorm.extract import Extraction, extract
from vnorm.reference import load_generation_codes

MAX_YEAR = 2027
CODES = load_generation_codes()


def run(raw: str) -> Extraction:
    return extract(clean(raw).text, CODES, MAX_YEAR)


@pytest.mark.parametrize(
    ("raw", "year_from", "year_to", "text"),
    [
        # Single years
        ("Golf 2014", 2014, 2014, "golf"),
        ("2019 Toyota Corolla", 2019, 2019, "toyota corolla"),
        ("chevy silverado 1500 '19", 2019, 2019, "chevy silverado 1500"),
        ("Silverado ’98", 1998, 1998, "silverado"),
        ("Golf'19", 2019, 2019, "golf"),
        ("vw_golf_2014.xlsx", 2014, 2014, "vw golf xlsx"),
        ("Golf 05-2018", 2018, 2018, "golf 05"),
        # Bounds
        ("Beetle 1950", 1950, 1950, "beetle"),
        ("Beetle 1949", None, None, "beetle 1949"),
        ("Golf 2027", 2027, 2027, "golf"),
        ("Golf 2028", None, None, "golf 2028"),
        ("Beetle '50", 1950, 1950, "beetle"),
        ("Beetle '49", None, None, "beetle '49"),
        # Ranges
        ("Merc C200 2015-2018", 2015, 2018, "merc c200"),
        ("Golf 2015–18", 2015, 2018, "golf"),
        ("Golf 15-18", 2015, 2018, "golf"),
        ("Golf 95-02", 1995, 2002, "golf"),
        ("Golf 2015 - 2018", 2015, 2018, "golf"),
        ("Golf '15-'18", 2015, 2018, "golf"),
        ("Golf '15-18", 2015, 2018, "golf"),
        ("Golf 2018-2015", 2015, 2018, "golf"),
        ("Peugeot 3008-2015-2018", 2015, 2018, "peugeot 3008"),
        ("Golf 14 - 18", 2014, 2018, "golf"),
        ("Golf 2014 - 18", 2014, 2018, "golf"),
        ("Renault 12 - 2015", 2015, 2015, "renault 12"),
        # Open-ended years: from 2014 on
        ("Golf 2014-", 2014, None, "golf"),
        ("FORD FOCUS ARKA CAM 14- G", 2014, None, "ford focus arka cam g"),
        ("Golf 2014+", 2014, None, "golf"),
        ("Golf 14 +", 2014, None, "golf"),
        ("Golf 14-> sol", 2014, None, "golf sol"),
        ("Golf 2014-ON", 2014, None, "golf on"),
        ("Golf 2014 sonrası", 2014, None, "golf"),
        ("GOLF 2014 VE SONRASI", 2014, None, "golf"),
        ("Golf 14- 4 kapı", 2014, None, "golf 4 kapi"),
        ("Golf 2028+", None, None, "golf 2028+"),
        ("Golf ve sonrası", None, None, "golf ve sonrasi"),
        ("Peugeot 2008 13-", 2013, None, "peugeot 2008"),
        ("Golf 1.6- 2014", 2014, 2014, "golf 1.6"),
        ("Golf 206-", None, None, "golf 206"),
        # Chassis and part codes are not years
        ("TOYOTA HI-LUX RN-80-85 PICK-UP 89-97", 1989, 1997, "toyota hi lux rn-80-85 pick up"),
        ("DW-1224-1226 VOYAGER 96-98", 1996, 1998, "dw-1224-1226 voyager"),
        ("Golf-15-18.jpg", 2015, 2018, "golf jpg"),
        # Numeric model names
        ("Peugeot 3008 2018", 2018, 2018, "peugeot 3008"),
        ("Fiat 500 2012", 2012, 2012, "fiat 500"),
        ("Fiat 500", None, None, "fiat 500"),
        ("Ram 1500 2019", 2019, 2019, "ram 1500"),
        ("Ram 1500-2019", 2019, 2019, "ram 1500"),
        ("Ram 1500", None, None, "ram 1500"),
        ("Saab 9-3 2005", 2005, 2005, "saab 9-3"),
        ("Saab 9-3", None, None, "saab 9-3"),
        ("Lada 2107", None, None, "lada 2107"),
        # Engine sizes and other quantities
        ("Golf 1.6 2014", 2014, 2014, "golf 1.6"),
        ("Passat 2.0 TDI", None, None, "passat 2.0 tdi"),
        ("Golf 1600cc", None, None, "golf 1600cc"),
        ("Passat 1968 cc 2016", 2016, 2016, "passat 1968 cc"),
        ("Passat 2000cc", None, None, "passat 2000cc"),
        # Peugeot 2008 is a model and a year
        ("Peugeot 2008", None, None, "peugeot 2008"),
        ("Peugeot 2008 1.6 HDi", None, None, "peugeot 2008 1.6 hdi"),
        ("Peugeot 2008 2018", 2018, 2018, "peugeot 2008"),
        ("2018 Peugeot 2008", 2018, 2018, "peugeot 2008"),
        ("Peugeot 2018 2008", 2018, 2018, "peugeot 2008"),
        ("Peugeot 2008 - 2018", 2018, 2018, "peugeot 2008"),
        ("Peugeot 2008 2015-2018", 2015, 2018, "peugeot 2008"),
        ("Peugeot 207 2008", 2008, 2008, "peugeot 207"),
        ("Peugeot 2008 207", 2008, 2008, "peugeot 207"),
        ("Peugeot Partner 2008", 2008, 2008, "peugeot partner"),
        # Dates are not model years
        ("golf 2018-05-12", None, None, "golf"),
        ("golf 12-05-2018", None, None, "golf"),
        # Nothing to extract
        ("golf cart battery", None, None, "golf cart battery"),
        ("", None, None, ""),
    ],
)
def test_years(raw: str, year_from: int | None, year_to: int | None, text: str) -> None:
    result = run(raw)
    assert (result.year_from, result.year_to, result.text) == (year_from, year_to, text)


@pytest.mark.parametrize(
    ("raw", "generation", "text"),
    [
        ("VW Golf mk7 1.6 TDI", "Mk7", "vw golf 1.6 tdi"),
        ("VW Golf MK 7", "Mk7", "vw golf"),
        ("VW Golf Mk-7", "Mk7", "vw golf"),
        ("VW Golf Mk7.5", "Mk7.5", "vw golf"),
        ("Toyota Corolla E210", "E210", "toyota corolla"),
        ("mercedes w205 c200", "W205", "mercedes c200"),
        ("BMW E46/E90", "E46", "bmw e90"),
        ("Mercedes E200", None, "mercedes e200"),
        ("Lincoln MKZ", None, "lincoln mkz"),
        ("FORD SIERRA MK II 87-93", "Mk2", "ford sierra"),
        ("FORD FIESTA MK V", "Mk5", "ford fiesta"),
        ("Mercedes W-220 S Class", "W220", "mercedes s class"),
        ("MERC.VITO W 638 VAN", "W638", "merc vito van"),
        ("NISSAN PATHFINDER R 50 JEEP", "R50", "nissan pathfinder jeep"),
        ("Nissan Sunny B-13", "B13", "nissan sunny"),
        ("Audi A4 B 8", "B8", "audi a4"),
        ("Ford Transit T 12", None, "ford transit t 12"),
    ],
)
def test_generation(raw: str, generation: str | None, text: str) -> None:
    result = run(raw)
    assert (result.generation, result.text) == (generation, text)


def test_year_and_generation_together() -> None:
    assert run("golf-mk7-2015-2018") == Extraction(2015, 2018, "Mk7", "golf")


def test_max_year_defaults_to_next_year() -> None:
    year = date.today().year
    assert extract(f"golf {year + 1}").year_from == year + 1
    assert extract(f"golf {year + 2}").year_from is None
