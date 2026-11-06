"""Domain packs: loading, the IEEE fallback, and each question searching its own domain."""

import json

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.domains import load_domains
from app.main import create_app, reload_domains

from tests.test_chats import SEND, FakeOllama, FakeRag, events


def make_pack(base, domain_id, name, index="rag_index.sqlite", **extra):
    folder = base / domain_id
    folder.mkdir(parents=True, exist_ok=True)
    info = {"id": domain_id, "name": name, "description": f"{name} documents", "index": index, **extra}
    (folder / "domain.json").write_text(json.dumps(info), encoding="utf-8")
    if not index.startswith(".."):
        (folder / index).write_bytes(b"index")
    return folder


# ---- loading ---------------------------------------------------------------------------------

def test_without_packs_ieee_comes_from_the_older_paper_index_setting(tmp_path):
    legacy = tmp_path / "rag_index.sqlite"
    (only,) = load_domains([tmp_path / "missing"], legacy)
    assert (only.id, only.name, only.source, only.index_path) == ("ieee", "IEEE COSMIC 2025", "built-in", legacy)
    assert only.installed is False and len(only.suggestions) == 2
    legacy.write_bytes(b"x")
    assert only.installed is True


def test_packs_are_listed_ieee_first_then_by_name(tmp_path):
    data = tmp_path / "domains"
    make_pack(data, "zoology", "Zoology")
    make_pack(data, "law", "Law", suggestions=["What is tort?"])
    found = load_domains([data], tmp_path / "legacy.sqlite")
    assert [d.id for d in found] == ["ieee", "law", "zoology"]
    law = found[1]
    assert law.installed and law.index_path == (data / "law" / "rag_index.sqlite").resolve()
    assert law.suggestions == ("What is tort?",)


def test_an_ieee_pack_replaces_the_fallback_and_downloaded_packs_beat_bundled_ones(tmp_path):
    data, bundled = tmp_path / "data", tmp_path / "bundled"
    make_pack(bundled, "ieee", "IEEE (shipped)")
    make_pack(bundled, "law", "Law v1", version=1)
    make_pack(data, "law", "Law v2", version=2)
    found = {d.id: d for d in load_domains([data, bundled], tmp_path / "legacy.sqlite")}
    assert found["ieee"].name == "IEEE (shipped)" and found["ieee"].source == "pack"
    assert (found["law"].name, found["law"].version) == ("Law v2", 2)


@pytest.mark.parametrize("folder, domain_json", [
    ("bad-json", "{not json"),
    ("mismatch", json.dumps({"id": "other", "name": "X"})),
    ("Bad_Id", json.dumps({"id": "Bad_Id", "name": "X"})),
    ("escape", json.dumps({"id": "escape", "name": "X", "index": "../outside.sqlite"})),
    ("noname", json.dumps({"id": "noname"})),
    ("list", json.dumps(["not", "an", "object"])),
])
def test_broken_packs_are_skipped_not_fatal(tmp_path, folder, domain_json):
    base = tmp_path / "domains"
    (base / folder).mkdir(parents=True)
    (base / folder / "domain.json").write_text(domain_json, encoding="utf-8")
    make_pack(base, "law", "Law")
    assert [d.id for d in load_domains([base], tmp_path / "legacy.sqlite")] == ["ieee", "law"]


# ---- the app ---------------------------------------------------------------------------------

@pytest.fixture
def env(tmp_path):
    domains_dir = tmp_path / "domains"
    make_pack(domains_dir, "law", "Law", suggestions=["What is tort?"])
    settings = Settings(db_path=tmp_path / "t.db", allowed_hosts=["testserver"], domains_dir=domains_dir,
                        rag_index_path=tmp_path / "ieee.sqlite")
    ollama, rag = FakeOllama(), FakeRag()
    app = create_app(settings, ollama=ollama, rag=rag)
    client = TestClient(app)
    token = client.post("/auth/signup", json={"email": "ana@example.com", "password": "secret123"}).json()["token"]
    client.headers["Authorization"] = f"Bearer {token}"
    return {"client": client, "app": app, "rag": rag, "domains_dir": domains_dir, "settings": settings}


def test_domains_are_listed_for_logged_in_users(env):
    assert TestClient(env["app"]).get("/domains").status_code == 401
    got = env["client"].get("/domains").json()["domains"]
    assert [(d["id"], d["installed"]) for d in got] == [("ieee", False), ("law", True)]
    assert got[1]["suggestions"] == ["What is tort?"]


def test_every_domain_offers_the_same_tiers(env):
    models = env["client"].get("/models").json()["models"]
    assert [m["id"] for m in models] == ["ieee", "law"]
    assert all([v["tier"] for v in m["versions"]] == ["low", "medium", "high"] for m in models)


def test_a_question_searches_the_chosen_domain(env):
    c, rag = env["client"], env["rag"]
    assert events(c.post("/chat", json={**SEND, "modelId": "law"}))[-1][0] == "done"
    assert events(c.post("/chat", json=SEND))[-1][0] == "done"
    assert rag.indexes == [(env["domains_dir"] / "law" / "rag_index.sqlite").resolve(), env["settings"].rag_index_path]
    assert c.post("/chat", json={**SEND, "modelId": "nope"}).status_code == 400


def test_index_stats_follow_the_active_domain(env, monkeypatch):
    seen = []
    monkeypatch.setattr("app.documents._paper_index_stats", lambda path: seen.append(path))
    c = env["client"]
    c.get("/index/stats")
    c.put("/models/active", json={"modelId": "law", "tier": "low"})
    c.get("/index/stats")
    assert seen == [env["settings"].rag_index_path, (env["domains_dir"] / "law" / "rag_index.sqlite").resolve()]


def test_a_newly_installed_pack_appears_after_a_reload(env):
    make_pack(env["domains_dir"], "medicine", "Medicine")
    assert "medicine" not in [d["id"] for d in env["client"].get("/domains").json()["domains"]]
    reload_domains(env["app"])
    assert "medicine" in [d["id"] for d in env["client"].get("/domains").json()["domains"]]
