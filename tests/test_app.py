from pathlib import Path

from streamlit.testing.v1 import AppTest

from tests.fixtures import build

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def test_app_renders_all_tabs_with_data(tmp_path, monkeypatch):
    monkeypatch.setenv("UC_DATA_DIR", str(tmp_path))
    build(tmp_path / "processed", n=160)
    at = AppTest.from_file(APP, default_timeout=120).run()
    assert not at.exception, [e.value for e in at.exception]
    assert len(at.tabs) == 8
    assert any("not investment advice" in w.value for w in at.warning)


def test_app_shows_instructions_without_data(tmp_path, monkeypatch):
    monkeypatch.setenv("UC_DATA_DIR", str(tmp_path))
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    assert any("No labelled data" in e.value for e in at.error)
