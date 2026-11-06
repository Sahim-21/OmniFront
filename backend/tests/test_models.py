import time

import pytest
from fastapi.testclient import TestClient

from app import catalog
from app.config import Settings
from app.main import create_app
from app.models import BUSY, OFFLINE, friendly_pull_error
from app.ollama import OllamaError, OllamaUnavailable
from app.rag_engine import RagEngine

LOW, MEDIUM = "ministral-3:3b", "qwen2.5:7b-instruct"
EMBED = "nomic-embed-text:latest"


class FakeOllama:
    """Pulls emit a few progress events; `hold` makes a pull wait until the test releases it."""

    def __init__(self):
        self.installed = {EMBED}
        self.down = False
        self.pull_error = None
        self.fail_times = {}          # model -> how many pulls fail with pull_error before one succeeds
        self.hold = False
        self.pulled, self.deleted = [], []

    async def installed_models(self):
        if self.down:
            raise OllamaUnavailable("connection refused")
        return set(self.installed)

    async def pull(self, model):
        import asyncio
        self.pulled.append(model)
        yield {"status": "pulling manifest"}
        yield {"status": "pulling abc", "digest": "sha256:abc", "total": 1_900_000_000, "completed": 475_000_000}
        while self.hold:
            await asyncio.sleep(0.01)
        if self.pull_error and (not self.fail_times or self.fail_times.get(model, 0) > 0):   # listed models only, if any
            if model in self.fail_times:
                self.fail_times[model] -= 1
            raise self.pull_error
        yield {"status": "pulling abc", "digest": "sha256:abc", "total": 1_900_000_000, "completed": 1_900_000_000}
        yield {"status": "verifying sha256 digest"}
        yield {"status": "writing manifest"}
        yield {"status": "success"}
        self.installed.add(model)

    async def delete(self, model):
        self.deleted.append(model)
        self.installed.discard(model)


DEVICE = {"ramGB": 15.8, "ramAvailableGB": 9.1, "cores": 8, "physicalCores": 4,
          "gpu": {"name": "NVIDIA GeForce GTX 1650", "vramGB": 4.0}, "diskFreeGB": 120.0}


@pytest.fixture
def env(tmp_path):
    settings = Settings(db_path=tmp_path / "t.db", allowed_hosts=["testserver"])
    ollama, device = FakeOllama(), dict(DEVICE)
    app = create_app(settings, ollama=ollama, rag=RagEngine(settings), device_probe=lambda: dict(device))
    app.state.downloads.retry_waits = (0, 0)     # retry at once in tests
    with TestClient(app) as client:     # keeps one event loop alive for background downloads
        token = client.post("/auth/signup", json={"email": "ana@example.com", "password": "secret123"}).json()["token"]
        client.headers["Authorization"] = f"Bearer {token}"
        yield {"client": client, "ollama": ollama, "device": device, "app": app}


def version(state, model_id="ieee", tier="low"):
    model = next(m for m in state["models"] if m["id"] == model_id)
    return next(v for v in model["versions"] if v["tier"] == tier)


def wait_for(client, check, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = client.get("/models").json()
        if check(state):
            return state
        time.sleep(0.02)
    raise AssertionError(f"timed out; last state: {state}")


# ---- recommendation rules --------------------------------------------------------------------

@pytest.mark.parametrize("ram, vram, tier", [
    (3.8, 4.0, None),        # this dev laptop: below the 8 GB minimum
    (7.8, None, "low"),      # an "8 GB" laptop reports a little under 8
    (15.8, None, "medium"),
    (8.0, 6.0, "medium"),    # a 6 GB card qualifies for medium on its own
    (31.9, None, "high"),
    (16.0, 12.0, "high"),
    (None, None, None),
])
def test_recommendation(ram, vram, tier):
    assert catalog.recommend(catalog.TIERS, ram, vram) == tier


def test_device_reports_hardware_and_recommendation(env):
    device = env["client"].get("/device").json()["device"]
    assert device["ramGB"] == 15.8 and device["gpu"]["vramGB"] == 4.0
    assert device["recommendedTier"] == "medium"
    assert device["belowMinimum"] is False and device["minimumRamGB"] == 8


def test_device_below_minimum(env):
    env["device"].update(ramGB=3.8, gpu=None)
    device = env["client"].get("/device").json()["device"]
    assert device["recommendedTier"] is None and device["belowMinimum"] is True


def test_models_need_login(env):
    client = env["client"]
    del client.headers["Authorization"]
    assert client.get("/models").status_code == 401
    assert client.get("/device").status_code == 401


# ---- listing ---------------------------------------------------------------------------------

def test_lists_catalog_with_installed_state(env):
    env["ollama"].installed.add(LOW)
    state = env["client"].get("/models").json()
    assert state["ollamaRunning"] is True and state["active"] is None
    assert state["embedding"] == {"model": EMBED, "installed": True, "size": "270 MB"}
    ieee = state["models"][0]
    assert ieee["available"] is True and ieee["recommendedTier"] == "medium"
    low = version(state)
    assert low["status"] == "installed" and low["progress"] == 100 and low["size"] == "3 GB"
    assert version(state, tier="high")["fits"] is False
    # One entry per domain; IEEE is the only domain so far.
    assert [m["id"] for m in state["models"]] == ["ieee"]
    assert ieee["name"] == "IEEE COSMIC 2025" and [v["tier"] for v in ieee["versions"]] == ["low", "medium", "high"]


def test_lists_models_when_ollama_is_down(env):
    env["ollama"].down = True
    state = env["client"].get("/models").json()
    assert state["ollamaRunning"] is False
    assert version(state)["status"] == "not-installed"


# ---- downloads -------------------------------------------------------------------------------

def test_download_reports_progress_then_installs_and_activates(env):
    client, ollama = env["client"], env["ollama"]
    ollama.hold = True
    res = client.post("/models/ieee/low/download")
    assert res.status_code == 202
    state = wait_for(client, lambda s: version(s)["phase"] == "Downloading")
    low = version(state)
    assert low["status"] == "downloading" and 0 < low["progress"] < 100

    ollama.hold = False
    state = wait_for(client, lambda s: version(s)["status"] == "active")
    assert state["active"] == {"modelId": "ieee", "tier": "low"}
    assert ollama.pulled == [LOW]          # the search model was already there


def test_download_also_fetches_missing_search_model(env):
    client, ollama = env["client"], env["ollama"]
    ollama.installed.clear()
    client.post("/models/ieee/low/download")
    state = wait_for(client, lambda s: version(s)["status"] == "active")
    assert ollama.pulled == [LOW, EMBED]
    assert state["embedding"]["installed"] is True


def test_second_download_does_not_change_the_active_model(env):
    client, ollama = env["client"], env["ollama"]
    ollama.installed.add(LOW)
    client.put("/models/active", json={"modelId": "ieee", "tier": "low"})
    client.post("/models/ieee/medium/download")
    state = wait_for(client, lambda s: version(s, tier="medium")["status"] == "installed")
    assert state["active"] == {"modelId": "ieee", "tier": "low"}


def test_download_survives_a_page_refresh(env):
    """Progress lives in the backend, so a fresh GET /models (a reloaded page) still sees it."""
    client, ollama = env["client"], env["ollama"]
    ollama.hold = True
    client.post("/models/ieee/low/download")
    wait_for(client, lambda s: version(s)["status"] == "downloading")
    assert client.post("/models/ieee/low/download").json()["error"] == "IEEE COSMIC 2025 (low) is already downloading."
    ollama.hold = False
    wait_for(client, lambda s: version(s)["status"] == "active")


def test_cancel_stops_the_download(env):
    client, ollama = env["client"], env["ollama"]
    ollama.hold = True
    client.post("/models/ieee/low/download")
    wait_for(client, lambda s: version(s)["status"] == "downloading")
    res = client.delete("/models/ieee/low/download")
    assert res.status_code == 200 and version(res.json())["status"] == "not-installed"
    ollama.hold = False
    time.sleep(0.1)
    assert LOW not in ollama.installed
    assert client.delete("/models/ieee/low/download").status_code == 404


@pytest.mark.parametrize("error, message", [
    (OllamaError('pull model manifest: Get "https://registry.ollama.ai/v2/": dial tcp: lookup registry.ollama.ai: no such host'), OFFLINE),
    (OllamaUnavailable("connection refused"), "Ollama isn't running. Start Ollama and try again."),
])
def test_failed_download_keeps_a_clear_reason(env, error, message):
    client, ollama = env["client"], env["ollama"]
    ollama.pull_error = error
    client.post("/models/ieee/low/download")
    state = wait_for(client, lambda s: version(s)["error"] is not None)
    assert version(state)["status"] == "not-installed"
    assert version(state)["error"] == message
    ollama.pull_error = None                 # retrying clears the old error
    client.post("/models/ieee/low/download")
    state = wait_for(client, lambda s: version(s)["status"] == "active")
    assert version(state)["error"] is None


def test_download_refusals(env):
    client, ollama = env["client"], env["ollama"]
    assert client.post("/models/nope/low/download").status_code == 404
    assert client.post("/models/ieee/huge/download").status_code == 404
    assert client.post("/models/atlas/low/download").status_code == 404      # no such domain

    ollama.installed.add(LOW)
    assert client.post("/models/ieee/low/download").status_code == 409

    env["device"]["diskFreeGB"] = 3.0
    res = client.post("/models/ieee/medium/download")
    assert res.status_code == 507 and "4.7 GB" in res.json()["error"]

    env["device"]["diskFreeGB"] = 100.0
    ollama.down = True
    assert client.post("/models/ieee/medium/download").status_code == 503


def test_friendly_pull_errors():
    assert friendly_pull_error("write /blobs/x: no space left on device").startswith("There isn't enough disk space")
    assert friendly_pull_error("pull model manifest: file does not exist") == "The download server doesn't have this model version."
    assert friendly_pull_error("something odd") == "The download stopped: something odd"


# ---- delete and activate ---------------------------------------------------------------------

def test_set_active_needs_an_installed_model(env):
    client, ollama = env["client"], env["ollama"]
    res = client.put("/models/active", json={"modelId": "ieee", "tier": "low"})
    assert res.status_code == 409 and "Download IEEE COSMIC 2025 (low)" in res.json()["error"]
    ollama.installed.add(LOW)
    res = client.put("/models/active", json={"modelId": "ieee", "tier": "low"})
    assert res.json()["active"] == {"modelId": "ieee", "tier": "low"}
    assert client.put("/models/active", json={"modelId": "atlas", "tier": "low"}).status_code == 404


def test_delete_removes_model_and_clears_active(env):
    client, ollama = env["client"], env["ollama"]
    ollama.installed.add(LOW)
    client.put("/models/active", json={"modelId": "ieee", "tier": "low"})
    state = client.delete("/models/ieee/low").json()
    assert ollama.deleted == [LOW]
    assert state["active"] is None and version(state)["status"] == "not-installed"


def test_active_is_dropped_when_model_removed_outside_the_app(env):
    client, ollama = env["client"], env["ollama"]
    ollama.installed.add(LOW)
    client.put("/models/active", json={"modelId": "ieee", "tier": "low"})
    ollama.installed.discard(LOW)            # e.g. `ollama rm` in a terminal
    assert client.get("/models").json()["active"] is None


def test_delete_refused_while_downloading_or_answering(env):
    client, ollama = env["client"], env["ollama"]
    ollama.hold = True
    client.post("/models/ieee/low/download")
    wait_for(client, lambda s: version(s)["status"] == "downloading")
    assert client.delete("/models/ieee/low").json()["error"] == "Cancel the download first."
    client.delete("/models/ieee/low/download")

    ollama.installed.update({LOW, MEDIUM})
    state = env["app"].state
    client.portal.call(state.generation_lock.acquire)
    state.generating_model = MEDIUM              # Medium is writing an answer
    try:
        res = client.delete("/models/ieee/medium")
        assert res.status_code == 409 and "writing an answer" in res.json()["error"]
        assert client.delete("/models/ieee/low").status_code == 200    # a model not in use can go
        assert LOW not in ollama.installed
    finally:
        state.generating_model = None
        state.generation_lock.release()
    assert client.delete("/models/ieee/medium").status_code == 200


# ---- server hiccups and the search model ------------------------------------------------------

BUSY_ERROR = OllamaError("pull model manifest: 503: upstream connect error or disconnect/reset before headers. "
                         "reset reason: connection timeout")


def test_a_server_hiccup_is_retried_and_the_download_still_finishes(env):
    client, ollama = env["client"], env["ollama"]
    ollama.pull_error, ollama.fail_times = BUSY_ERROR, {LOW: 2}      # fails twice, then works
    client.post("/models/ieee/low/download")
    state = wait_for(client, lambda s: version(s)["status"] == "active")
    assert version(state)["error"] is None and ollama.pulled.count(LOW) == 3


def test_a_server_that_stays_down_says_so_instead_of_blaming_the_internet(env):
    client, ollama = env["client"], env["ollama"]
    ollama.pull_error = BUSY_ERROR
    client.post("/models/ieee/low/download")
    state = wait_for(client, lambda s: version(s)["error"] is not None)
    assert version(state)["error"] == BUSY and ollama.pulled.count(LOW) == 3


def test_being_offline_is_reported_at_once_without_retrying(env):
    client, ollama = env["client"], env["ollama"]
    ollama.pull_error = OllamaError('dial tcp: lookup registry.ollama.ai: no such host')
    client.post("/models/ieee/low/download")
    state = wait_for(client, lambda s: version(s)["error"] is not None)
    assert version(state)["error"] == OFFLINE and ollama.pulled.count(LOW) == 1


def test_a_failed_search_model_is_named_and_can_be_fetched_on_its_own(env):
    client, ollama = env["client"], env["ollama"]
    ollama.installed.discard(EMBED)
    ollama.pull_error, ollama.fail_times = BUSY_ERROR, {EMBED: 3}    # the model works, the search model doesn't
    client.post("/models/ieee/low/download")
    state = wait_for(client, lambda s: version(s)["error"] is not None)
    assert LOW in ollama.installed and EMBED not in ollama.installed
    assert version(state)["error"] == f"Couldn't download the search model. {BUSY}"
    assert state["embedding"]["installed"] is False

    ollama.pull_error = None                                           # Try again: only the missing part
    client.post("/models/ieee/low/download")
    state = wait_for(client, lambda s: s["embedding"]["installed"])
    assert ollama.pulled[-1] == EMBED and version(state)["error"] is None
