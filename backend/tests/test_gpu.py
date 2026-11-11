import hashlib
import http.server
import json
import threading
import time
import zipfile
from functools import partial

import pytest
from fastapi.testclient import TestClient

from app import gpu
from app.config import Settings
from app.main import create_app
from app.rag_engine import RagEngine

NVIDIA = {"name": "NVIDIA GeForce RTX 3060", "vramGB": 12.0, "driver": "576.02", "cuda": "12.9"}


class FakeOllama:
    def __init__(self):
        self.loaded = []

    async def loaded_models(self):
        return list(self.loaded)

    async def installed_models(self):
        return set()


def make_pack(path, files):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    raw = path.read_bytes()
    return {"pack": "cuda_v12", "file": path.name, "bytes": len(raw), "unpackedBytes": sum(len(d) for d in files.values()),
            "sha256": hashlib.sha256(raw).hexdigest(), "ollama": "0.40.14"}


@pytest.fixture
def env(tmp_path):
    lib = tmp_path / "app" / "ollama" / "lib" / "ollama"
    (lib / "cuda_v12").mkdir(parents=True)            # the slot the installer's junction would provide
    packs = tmp_path / "packs"
    packs.mkdir()
    pin = make_pack(packs / "cuda_v12.zip", {"ggml-cuda.dll": b"d" * 4000, "cudart64_12.dll": b"r" * 1000})
    pin_file = tmp_path / "gpu-pack.json"
    pin_file.write_text(json.dumps(pin), encoding="utf-8")
    settings = Settings(db_path=tmp_path / "t.db", allowed_hosts=["testserver"], gpu_dir=tmp_path / "data" / "gpu",
                        gpu_pack_source=str(packs), ollama_lib_dir=lib, gpu_pin_path=pin_file)
    probe, ollama = {"value": dict(NVIDIA)}, FakeOllama()
    app = create_app(settings, ollama=ollama, rag=RagEngine(settings), device_probe=lambda: {"diskFreeGB": 100},
                     gpu_probe=lambda: probe["value"])
    app.state.gpu.retry_waits = (0, 0)
    with TestClient(app) as client:
        token = client.post("/auth/signup", json={"email": "ana@example.com", "password": "secret123"}).json()["token"]
        client.headers["Authorization"] = f"Bearer {token}"
        yield {"client": client, "settings": settings, "probe": probe, "ollama": ollama, "pin": pin, "pin_file": pin_file,
               "packs": packs, "slot": lib / "cuda_v12", "app": app}


def status(env):
    return env["client"].get("/gpu").json()


def wait_done(env, timeout=10):
    deadline = time.time() + timeout
    while time.time() < deadline:
        s = status(env)
        if s["status"] != "downloading":
            return s
        time.sleep(0.02)
    raise AssertionError("install did not finish")


def install(env):
    res = env["client"].post("/gpu/install")
    assert res.status_code == 202, res.text
    return wait_done(env)


def test_needs_sign_in(env):
    assert TestClient(env["app"]).get("/gpu").status_code == 401


def test_a_normal_pc_is_offered_the_download(env):
    s = status(env)
    assert s["status"] == "not-installed"
    assert s["pack"] == "cuda_v12" and s["downloadMB"] == round(env["pin"]["bytes"] / 1e6)
    assert "RTX 3060" in s["message"]


def test_installs_the_pack_into_the_slot(env):
    s = install(env)
    assert s["status"] == "installed" and s["restartNeeded"] is True
    assert (env["slot"] / "ggml-cuda.dll").read_bytes() == b"d" * 4000
    record = json.loads((env["settings"].gpu_dir / "installed.json").read_text())
    assert record["sha256"] == env["pin"]["sha256"] and set(record["files"]) == {"ggml-cuda.dll", "cudart64_12.dll"}
    assert not (env["settings"].gpu_dir / ".install").exists()           # temp files cleaned up
    assert env["client"].post("/gpu/install").status_code == 409          # already installed


def test_reports_when_the_graphics_card_is_actually_used(env):
    install(env)
    env["ollama"].loaded = [{"name": "m", "size": 5, "size_vram": 5}]
    s = status(env)
    assert s["active"] is True and s["restartNeeded"] is False and "being used" in s["message"]
    env["ollama"].loaded = [{"name": "m", "size": 5, "size_vram": 0}]
    s = status(env)
    assert s["active"] is False and s["restartNeeded"] is True


def test_refuses_a_download_that_does_not_match_the_pinned_checksum(env):
    (env["packs"] / "cuda_v12.zip").write_bytes((env["packs"] / "cuda_v12.zip").read_bytes() + b"tampered")
    s = install(env)
    assert s["status"] == "failed" and "checksum" in s["error"]
    assert list(env["slot"].iterdir()) == []                            # nothing installed
    assert env["client"].delete("/gpu/install").status_code == 200       # error can be cleared
    assert status(env)["status"] == "not-installed"


def test_refuses_a_zip_that_writes_outside_the_folder(env):
    pin = make_pack(env["packs"] / "cuda_v12.zip", {"ggml-cuda.dll": b"x", "../../evil.dll": b"bad"})
    env["pin_file"].write_text(json.dumps(pin), encoding="utf-8")
    s = install(env)
    assert s["status"] == "failed" and "unsafe" in s["error"]
    assert not (env["settings"].gpu_dir.parent.parent / "evil.dll").exists()


def test_refuses_a_zip_without_the_main_library(env):
    pin = make_pack(env["packs"] / "cuda_v12.zip", {"other.dll": b"x"})
    env["pin_file"].write_text(json.dumps(pin), encoding="utf-8")
    assert "main library" in install(env)["error"]


def test_detects_damaged_files_and_a_newer_app(env):
    install(env)
    (env["slot"] / "cudart64_12.dll").write_bytes(b"short")
    assert status(env)["status"] == "damaged"
    assert install(env)["status"] == "installed"                          # reinstall repairs it
    pin = dict(env["pin"], sha256="0" * 64)
    env["pin_file"].write_text(json.dumps(pin), encoding="utf-8")
    assert status(env)["status"] == "needs-update"


def test_removing_the_pack_empties_the_slot(env):
    install(env)
    s = env["client"].delete("/gpu").json()
    assert s["status"] == "not-installed"
    assert env["slot"].is_dir() and list(env["slot"].iterdir()) == []
    assert not (env["settings"].gpu_dir / "installed.json").exists()


@pytest.mark.parametrize("card, expected", [
    (None, "no-nvidia"),
    ({"name": "GT 1030", "vramGB": 2.0, "driver": "500", "cuda": "12.0"}, "too-small"),
    ({"name": "RTX", "vramGB": 8.0, "driver": "470", "cuda": "11.4"}, "driver-old"),
])
def test_pcs_that_cannot_use_it_are_never_offered_the_download(env, card, expected):
    env["probe"]["value"] = card
    assert status(env)["status"] == expected
    assert env["client"].post("/gpu/install").status_code == 409


def test_no_source_configured(env):
    env["settings"].gpu_pack_source = ""
    s = status(env)
    assert s["status"] == "no-source" and "isn't available" in s["message"]
    assert env["client"].post("/gpu/install").status_code == 409
    # the tester's way in: a source.txt next to the downloaded files
    env["settings"].gpu_dir.mkdir(parents=True, exist_ok=True)
    (env["settings"].gpu_dir / "source.txt").write_text(f'"{env["packs"]}"\n', encoding="utf-8")
    assert status(env)["status"] == "not-installed"


def test_missing_source_folder_and_plain_http_are_explained(env):
    env["settings"].gpu_pack_source = str(env["packs"] / "nowhere")
    assert "wasn't found" in status(env)["message"]
    env["settings"].gpu_pack_source = "http://example.com/gpu"
    assert "https://" in status(env)["message"]


def test_not_enough_disk_space(env):
    env["app"].state.device_probe = lambda: {"diskFreeGB": 0.1}
    import app.gpu as g
    real = g.disk_free_gb
    g.disk_free_gb = lambda _p: 0.1
    try:
        res = env["client"].post("/gpu/install")
    finally:
        g.disk_free_gb = real
    assert res.status_code == 507 and "disk space" in res.json()["error"]


def test_full_installer_and_dev_run_have_nothing_to_manage(env, tmp_path):
    (env["slot"] / "ggml-cuda.dll").write_bytes(b"inside the installer")      # a real folder with the library = bundled
    s = status(env)
    assert s["status"] == "bundled" and env["client"].post("/gpu/install").status_code == 409
    env["settings"].ollama_lib_dir = None
    assert status(env)["status"] == "unsupported"


def test_downloads_over_http_and_resumes(env, tmp_path):
    handler = partial(http.server.SimpleHTTPRequestHandler, directory=str(env["packs"]))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        env["settings"].gpu_pack_source = f"http://127.0.0.1:{server.server_address[1]}/"
        s = install(env)
        assert s["status"] == "installed", s
        assert (env["slot"] / "ggml-cuda.dll").is_file()
        assert not (env["settings"].gpu_dir / ".download" / "cuda_v12.zip.part").exists()
    finally:
        server.shutdown()


def test_unreachable_server_fails_politely(env):
    env["settings"].gpu_pack_source = "http://127.0.0.1:9/"              # nothing listens there
    s = install(env)
    assert s["status"] == "failed" and "Couldn't reach" in s["error"]


def test_nothing_to_cancel(env):
    assert env["client"].delete("/gpu/install").status_code == 404
