"""First-run setup: the public status check and finishing setup."""

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

from tests.test_chats import INSTALLED, FakeOllama, FakeRag


@pytest.fixture
def env(tmp_path):
    index = tmp_path / "ieee.sqlite"
    index.write_bytes(b"index")
    settings = Settings(db_path=tmp_path / "t.db", allowed_hosts=["testserver"], rag_index_path=index,
                        domains_dir=tmp_path / "domains")
    ollama = FakeOllama()
    app = create_app(settings, ollama=ollama, rag=FakeRag())
    return {"client": TestClient(app), "ollama": ollama, "index": index}


def sign_up(client):
    token = client.post("/auth/signup", json={"email": "admin@example.com", "password": "secret123"}).json()["token"]
    client.headers["Authorization"] = f"Bearer {token}"


def test_a_new_install_needs_setup_and_says_so_without_a_login(env):
    assert env["client"].get("/setup/status").json() == {"setupDone": False, "hasUsers": False, "licensed": True}


def test_finishing_setup_activates_the_choice_and_is_remembered(env):
    c = env["client"]
    sign_up(c)
    assert c.get("/setup/status").json() == {"setupDone": False, "hasUsers": True, "licensed": True}
    assert c.post("/setup/finish", json={"domainId": "ieee", "tier": "low"}).json()["setupDone"] is True
    assert c.get("/models").json()["active"] == {"modelId": "ieee", "tier": "low"}

    c.headers.pop("Authorization")
    assert c.get("/setup/status").json() == {"setupDone": True, "hasUsers": True, "licensed": True}


def test_finishing_needs_a_login(env):
    assert env["client"].post("/setup/finish", json={"domainId": "ieee", "tier": "low"}).status_code == 401


@pytest.mark.parametrize("change, body, status, message", [
    (None, {"domainId": "law", "tier": "low"}, 404, "Unknown domain."),
    (None, {"domainId": "ieee", "tier": "huge"}, 404, "Unknown model version."),
    ("no-model", {"domainId": "ieee", "tier": "low"}, 409, "Download the model first, then finish setup."),
    ("no-index", {"domainId": "ieee", "tier": "low"}, 409, "IEEE COSMIC 2025 isn't installed on this PC yet."),
    ("ollama-down", {"domainId": "ieee", "tier": "low"}, 503, "Ollama isn't running. Start Ollama and try again."),
    ("no-search-model", {"domainId": "ieee", "tier": "low"}, 409,
     "Download the search model first (Try again on the Install step), then finish setup."),
])
def test_finishing_is_refused_until_the_choice_is_really_installed(env, change, body, status, message):
    c = env["client"]
    sign_up(c)
    if change == "no-model":
        env["ollama"].installed.discard(INSTALLED)
    elif change == "no-index":
        env["index"].unlink()
    elif change == "ollama-down":
        env["ollama"].down = True
    elif change == "no-search-model":
        env["ollama"].installed.discard("nomic-embed-text:latest")
    res = c.post("/setup/finish", json=body)
    assert (res.status_code, res.json()["error"]) == (status, message)
    assert c.get("/setup/status").json()["setupDone"] is False


def test_installs_from_before_the_setup_screens_count_as_set_up(env):
    c = env["client"]
    sign_up(c)
    c.put("/models/active", json={"modelId": "ieee", "tier": "low"})    # an older install picked a model
    assert c.get("/setup/status").json()["setupDone"] is True
