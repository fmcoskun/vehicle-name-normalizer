import csv
import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from vnorm.cli import app
from vnorm.evaluate import evaluate
from vnorm.pipeline import Normalizer
from vnorm.reference import load_reference

ROOT = Path(__file__).resolve().parents[1]
NAMES = ROOT / "data/samples/messy_names.csv"
EXPECTED = ROOT / "data/samples/expected.csv"
HEADER = "id,make,model,year_from,year_to,generation,status\n"


def test_counts(tmp_path: Path) -> None:
    names, expected = tmp_path / "names.csv", tmp_path / "expected.csv"
    names.write_text(
        "id,name\n1,Ford Focus 2012\n2,Ford Focus 2012\n3,Ford Focus 2012\n4,Golf 2014\n"
        "5,banana\n6,frgl\n"
    )
    expected.write_text(
        HEADER + "1,Ford,Focus,2012,2012,,matched\n"
        "2,Ford,Focus,2013,2013,,matched\n"  # wrong year
        "3,Ford,Focus,2012,2012,,review\n"  # should have been asked about
        "4,Volkswagen,Golf,2014,2014,,review\n"
        "5,,,,,,unmatched\n"
        "6,Ford,Ka,,,,matched\n"
    )
    result = evaluate(names, expected, Normalizer())
    assert (result.rows, result.correct, result.wrong) == (6, 1, 2)
    assert (result.review, result.review_with_right_vehicle) == (1, 1)
    assert (result.unmatched, result.missed) == (2, 1)
    assert [wrong.id for wrong in result.wrong_matches] == ["2", "3"]
    assert result.precision == pytest.approx(1 / 3)

    output = CliRunner().invoke(app, ["evaluate", str(names), str(expected)]).output
    assert "expected Ford | Focus | 2013 | 2013 |  | matched" in output


def test_different_ids_are_an_error(tmp_path: Path) -> None:
    (tmp_path / "names.csv").write_text("id,name\n1,a\n2,b\n")
    (tmp_path / "expected.csv").write_text(HEADER + "1,,,,,,unmatched\n")
    with pytest.raises(ValueError, match="only one of the files: 2"):
        evaluate(tmp_path / "names.csv", tmp_path / "expected.csv", Normalizer())


def test_sample_labels_use_reference_names() -> None:
    reference = load_reference()
    makes = {make.name for make in reference.makes.values()}
    models = {
        (reference.makes[model.make_id].name, model.name) for model in reference.models.values()
    }
    with EXPECTED.open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            assert not row["make"] or row["make"] in makes, row
            assert not row["model"] or (row["make"], row["model"]) in models, row


def test_readme_shows_the_measured_numbers() -> None:
    result = evaluate(NAMES, EXPECTED, Normalizer())
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    table = dict(re.findall(r"^\| ([\w ]+?) \| (\d+)", readme.partition("## Accuracy")[2], re.M))
    assert table == {
        "Rows": str(result.rows),
        "Matched correctly": str(result.correct),
        "Matched incorrectly": str(result.wrong),
        "Sent to review": str(result.review),
        "Unmatched": str(result.unmatched),
    }
