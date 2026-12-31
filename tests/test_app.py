from pathlib import Path

import pytest

pytest.importorskip("streamlit")

from streamlit.testing.v1 import AppTest  # noqa: E402

APP = Path(__file__).resolve().parent.parent / "app" / "streamlit_app.py"


def run_app() -> AppTest:
    app = AppTest.from_file(str(APP), default_timeout=60)
    app.run()
    return app


def test_starts_with_a_hint() -> None:
    app = run_app()
    assert not app.exception
    assert "Upload a file" in app.info[0].value


def test_sample_list_gives_results_and_downloads() -> None:
    app = run_app()
    app.button[0].click().run()
    assert not app.exception
    assert app.selectbox[0].value == "name"
    metrics = {metric.label: metric.value for metric in app.metric}
    assert metrics["Rows"] == "333"
    assert metrics["Matched"].startswith("2")
    table = app.dataframe[0].value
    assert list(table.columns)[:4] == ["input", "status", "make", "model"]
    assert len(table) == 333
    assert table.iloc[0]["make"] == "Volkswagen"
    assert table.iloc[1]["year_from"] == ""  # "volkswagen golf mk7 1.6 tdi"
    assert [button.label for button in app.get("download_button")] == [
        "Download Excel report",
        "Download CSV",
    ]


def test_status_filter_and_wrong_column() -> None:
    app = run_app()
    app.button[0].click().run()
    app.multiselect[0].set_value(["review"]).run()
    assert set(app.dataframe[0].value["status"]) == {"review"}
    app.selectbox[0].set_value("id").run()
    assert not app.exception
    assert app.metric[0].value == "333"
