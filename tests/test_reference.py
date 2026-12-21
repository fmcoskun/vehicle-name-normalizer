import re
import time
from pathlib import Path

import pytest
import yaml

from vnorm.clean import compact
from vnorm.models import Reference
from vnorm.reference import REFERENCE_DIR, load_reference

SOURCES = {"NHTSA vPIC", "Wikidata", "manual"}


@pytest.fixture(scope="module")
def reference() -> Reference:
    return load_reference()


def load_config() -> dict[str, list[str]]:
    return yaml.safe_load((REFERENCE_DIR / "makes_config.yaml").read_text(encoding="utf-8"))


def names(reference: Reference, make_id: str) -> set[str]:
    return {model.name for model in reference.models.values() if model.make_id == make_id}


def test_all_configured_makes_are_present(reference: Reference) -> None:
    config = load_config()
    assert [make.name for make in reference.makes.values()] == config["tier1"] + config["tier2"]


def test_every_make_has_models(reference: Reference) -> None:
    assert {model.make_id for model in reference.models.values()} == set(reference.makes)


def test_every_row_has_a_known_source(reference: Reference) -> None:
    rows = [*reference.makes.values(), *reference.models.values(), *reference.generations]
    for row in rows:
        assert set(row.source.split("; ")) <= SOURCES, row


def test_model_names_are_unique_per_make(reference: Reference) -> None:
    keys = [(model.make_id, compact(model.name)) for model in reference.models.values()]
    assert len(keys) == len(set(keys))
    assert all(key for _, key in keys)


def test_ids_are_not_repeated_in_the_files(reference: Reference) -> None:
    for name, loaded in (("makes.csv", reference.makes), ("models.csv", reference.models)):
        lines = (REFERENCE_DIR / name).read_text(encoding="utf-8").splitlines()
        assert len(lines) - 1 == len(loaded)


def test_years_are_in_order(reference: Reference) -> None:
    for row in [*reference.models.values(), *reference.generations]:
        assert not (row.year_from and row.year_to and row.year_from > row.year_to), row


def test_tier_1_makes_have_aliases(reference: Reference) -> None:
    ids = {make.name: make.make_id for make in reference.makes.values()}
    for name in load_config()["tier1"]:
        assert ids[name] in reference.make_aliases.values(), name
        assert reference.model_aliases.get(ids[name]), name


def test_an_alias_is_not_the_name_of_another_model(reference: Reference) -> None:
    for make_id, aliases in reference.model_aliases.items():
        ids = {
            compact(model.name): model.model_id
            for model in reference.models.values()
            if model.make_id == make_id
        }
        for alias, model_id in aliases.items():
            assert ids.get(compact(alias), model_id) == model_id, (make_id, alias)


@pytest.mark.parametrize(
    ("alias", "make_id"),
    [
        ("chevy", "chevrolet"),
        ("vw", "volkswagen"),
        ("kgm", "ssangyong"),
        ("tofas", "tofas"),
        ("gwm", "great-wall"),
        ("vaz", "lada"),
    ],
)
def test_make_aliases(reference: Reference, alias: str, make_id: str) -> None:
    assert reference.make_aliases[alias] == make_id


@pytest.mark.parametrize(
    ("make_id", "expected"),
    [
        ("fiat", {"Egea", "500", "Doblò"}),
        ("renault", {"Clio", "Symbol"}),
        ("togg", {"T10X"}),
        ("tofas", {"Doğan", "Şahin"}),
        ("ford", {"F-150", "Ka", "Escape"}),
        ("peugeot", {"2008", "3008"}),
        ("ram", {"1500"}),
        ("chevrolet", {"Silverado", "Silverado 1500"}),
        ("bmw", {"3 Series"}),
        ("land-rover", {"Range Rover"}),
        ("cupra", {"Formentor"}),
        ("haval", {"H6"}),
        ("karsan", {"Jest"}),
        ("temsa", {"Maraton"}),
    ],
)
def test_well_known_models(reference: Reference, make_id: str, expected: set[str]) -> None:
    assert expected <= names(reference, make_id)


def test_sister_brands_are_kept_apart(reference: Reference) -> None:
    assert not any(re.match("alfa|lancia|iveco", n.casefold()) for n in names(reference, "fiat"))
    assert "Formentor" not in names(reference, "seat")
    assert "H6" not in names(reference, "great-wall")
    assert "320i" not in names(reference, "bmw")


def test_loads_in_under_a_second() -> None:
    start = time.perf_counter()
    load_reference()
    assert time.perf_counter() - start < 1


def write_reference(folder: Path, model_make: str, aliases: str) -> None:
    (folder / "makes.csv").write_text("make_id,name,source,license\nford,Ford,manual,MIT\n")
    (folder / "models.csv").write_text(
        "model_id,make_id,name,year_from,year_to,source,license\n"
        f"ford-ka,{model_make},Ka,1996,,manual,MIT\nford-kuga,ford,Kuga,,,manual,MIT\n"
    )
    (folder / "generations.csv").write_text("model_id,code,year_from,year_to,source\n")
    (folder / "aliases.yaml").write_text(aliases)


@pytest.mark.parametrize(
    ("model_make", "aliases", "message"),
    [
        ("opel", "{makes: {}, models: {}}", "unknown make opel"),
        ("ford", "{makes: {Frod: [f]}, models: {}}", "unknown name 'Frod'"),
        ("ford", "{makes: {}, models: {Ford: {Ka: [k], Kuga: [K]}}}", "'k' means both"),
    ],
)
def test_broken_data_is_rejected(
    tmp_path: Path, model_make: str, aliases: str, message: str
) -> None:
    write_reference(tmp_path, model_make, aliases)
    with pytest.raises(ValueError, match=message):
        load_reference(tmp_path)
