"""The installed app: one data folder setting, and the backend serving the built screens."""

import pytest
from fastapi.testclient import TestClient

from app.config import BACKEND_DIR, Settings
from app.main import create_app


@pytest.fixture
def build(tmp_path):
    root = tmp_path / "dist"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text("<!doctype html><title>OmniFront</title>", encoding="utf-8")
    (root / "assets" / "app.js").write_text("console.log('app')", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("not for the browser", encoding="utf-8")
    return root


def client_for(tmp_path, build):
    settings = Settings(db_path=tmp_path / "t.db", allowed_hosts=["testserver"], frontend_dir=build)
    return TestClient(create_app(settings))


def test_screens_are_served_and_api_routes_still_win(tmp_path, build):
    c = client_for(tmp_path, build)
    page = c.get("/")
    assert page.status_code == 200 and "<title>OmniFront</title>" in page.text
    assert page.headers["cache-control"] == "no-cache"
    assert c.get("/login").text == page.text              # the screens' own route, after a refresh
    assert c.get("/assets/app.js").text == "console.log('app')"

    assert c.get("/health").json() == {"status": "ok"}     # API, not the page
    assert c.get("/chats").status_code == 401             # API wants a login, not the page
    assert c.post("/auth/login", json={"email": "a@b.co", "password": "x" * 8}).status_code == 401


def test_missing_files_and_paths_outside_the_build_are_not_served(tmp_path, build):
    c = client_for(tmp_path, build)
    assert c.get("/assets/missing.js").status_code == 404
    assert "not for the browser" not in c.get("/../secret.txt").text
    assert "not for the browser" not in c.get("/%2e%2e/secret.txt").text


def test_without_a_build_folder_nothing_extra_is_served(tmp_path):
    c = TestClient(create_app(Settings(db_path=tmp_path / "t.db", allowed_hosts=["testserver"])))
    assert c.get("/").status_code == 404
    assert c.get("/health").json() == {"status": "ok"}


def test_a_folder_without_a_build_is_a_clear_error(tmp_path):
    with pytest.raises(RuntimeError, match="npm run build"):
        create_app(Settings(db_path=tmp_path / "t.db", frontend_dir=tmp_path))


def test_one_data_folder_holds_everything_the_app_writes(tmp_path, monkeypatch):
    for name in ("OMNI_DB_PATH", "OMNI_RAG_INDEX", "OMNI_UPLOADS_DIR", "OMNI_USER_INDEX_DIR", "OMNI_WHISPER_DIR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OMNI_DATA_DIR", str(tmp_path / "ProgramData" / "OmniFront"))
    s = Settings()
    base = tmp_path / "ProgramData" / "OmniFront"
    assert s.db_path == base / "omnifront.db"
    assert s.rag_index_path == base / "rag_index.sqlite"
    assert (s.uploads_dir, s.user_index_dir, s.whisper_dir) == (base / "uploads", base / "user_indexes", base / "whisper")

    monkeypatch.setenv("OMNI_UPLOADS_DIR", str(tmp_path / "elsewhere"))   # one path can still be moved alone
    assert Settings().uploads_dir == tmp_path / "elsewhere"


def test_development_defaults_are_unchanged(monkeypatch):
    for name in ("OMNI_DATA_DIR", "OMNI_DB_PATH", "OMNI_FRONTEND_DIR"):
        monkeypatch.delenv(name, raising=False)
    s = Settings()
    assert s.db_path == BACKEND_DIR / "data" / "omnifront.db"
    assert s.frontend_dir is None
