"""Licence: certificates, this PC's identity, activating, and what an unlicensed PC can't do."""

import json
import sys

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from app import licence as lic
from app.config import Settings
from app.main import create_app

from tests.test_chats import SEND, FakeOllama, FakeRag, events

THIS_PC = lic.pc_id("test-machine-guid")
OTHER_PC = lic.pc_id("someone-elses-pc")
KEY = "OMNI-7K2Q-M9XD-4TPA-W8RC"


@pytest.fixture(scope="module")
def signer():
    private = Ed25519PrivateKey.generate()
    raw = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return private, {"test-1": lic.b64encode(raw)}


def certificate(private, pc=THIS_PC, domains=("ieee",), key_id="test-1", **changes):
    payload = {"v": 1, "licence": "L-000123", "customer": "Acme Ltd", "domains": list(domains),
               "pc_id": pc, "issued": "2026-11-05", "key_id": key_id, **changes}
    data = json.dumps(payload).encode("utf-8")
    return f"{lic.b64encode(data)}.{lic.b64encode(private.sign(data))}"


# ---- certificates ----------------------------------------------------------------------------

def test_a_valid_certificate_gives_the_licence(signer):
    private, keys = signer
    got = lic.verify(certificate(private, domains=("ieee", "law")), THIS_PC, keys)
    assert (got.licence_id, got.customer, got.domains) == ("L-000123", "Acme Ltd", ("ieee", "law"))
    assert got.allows("law") and not got.allows("medicine")


@pytest.mark.parametrize("make, reason", [
    (lambda p: certificate(p, pc=OTHER_PC), "belongs to a different PC"),
    (lambda p: certificate(p, key_id="unknown"), "wasn't issued by the OmniRAG licence server"),
    (lambda p: certificate(Ed25519PrivateKey.generate()), "wasn't issued by the OmniRAG licence server"),
    (lambda p: certificate(p, v=2), "different version"),
    (lambda p: "not-a-certificate", "damaged"),
    (lambda p: "abc.def.ghi", "damaged"),
])
def test_bad_certificates_are_refused_with_a_reason(signer, make, reason):
    private, keys = signer
    with pytest.raises(lic.LicenceError, match=reason):
        lic.verify(make(private), THIS_PC, keys)


def test_a_tampered_certificate_is_refused(signer):
    private, keys = signer
    payload_b64, sig = certificate(private).split(".")
    payload = json.loads(lic._b64decode(payload_b64))
    payload["domains"] = ["ieee", "law", "medicine"]              # someone adds domains by hand
    forged = f"{lic.b64encode(json.dumps(payload).encode())}.{sig}"
    with pytest.raises(lic.LicenceError, match="wasn't issued"):
        lic.verify(forged, THIS_PC, keys)


def test_pc_ids_are_stable_per_machine_and_never_the_raw_guid():
    assert lic.pc_id("abc") == lic.pc_id("abc") != lic.pc_id("abd")
    assert "abc" not in lic.pc_id("abc") and len(lic.pc_id("abc")) == 64


def test_licence_keys_are_tidied_and_checked():
    assert lic.normalise_key(" omni-7k2q-m9xd -4tpa-w8rc ") == KEY
    for bad in ("", "OMNI-1234", "ABCD-1234-1234-1234-1234", "OMNI-12345-1234-1234-1234"):
        with pytest.raises(lic.LicenceError, match="doesn't look like a licence key"):
            lic.normalise_key(bad)


def test_the_packaged_app_trusts_only_production_keys_and_ignores_the_skip_switch(monkeypatch):
    monkeypatch.setenv("OMNI_DEV_SKIP_LICENCE", "1")
    assert "dev-1" in lic.trusted_keys() and Settings().licence_required is False
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert "dev-1" not in lic.trusted_keys()
    assert Settings().licence_required is True


# ---- the saved licence -----------------------------------------------------------------------

def test_the_licence_is_saved_and_survives_a_restart(tmp_path, signer):
    private, keys = signer
    state = lic.LicenceState(tmp_path / "licence", THIS_PC, keys)
    assert state.licence is None and state.problem == lic.NOT_ACTIVATED

    state.install(certificate(private))
    again = lic.LicenceState(tmp_path / "licence", THIS_PC, keys)
    assert again.licence.customer == "Acme Ltd" and again.problem is None


def test_a_certificate_for_another_pc_is_not_saved(tmp_path, signer):
    private, keys = signer
    state = lic.LicenceState(tmp_path / "licence", THIS_PC, keys)
    with pytest.raises(lic.LicenceError):
        state.install(certificate(private, pc=OTHER_PC))
    assert not state.path.exists()


def test_a_damaged_saved_licence_is_reported_not_fatal(tmp_path, signer):
    _, keys = signer
    (tmp_path / "licence").mkdir()
    (tmp_path / "licence" / lic.CERT_FILE).write_text("garbage", encoding="utf-8")
    state = lic.LicenceState(tmp_path / "licence", THIS_PC, keys)
    assert state.licence is None and "damaged" in state.problem


# ---- the app ---------------------------------------------------------------------------------

@pytest.fixture
def env(tmp_path, signer):
    private, keys = signer
    index = tmp_path / "ieee.sqlite"
    index.write_bytes(b"index")
    law = tmp_path / "domains" / "law"
    law.mkdir(parents=True)
    (law / "domain.json").write_text(json.dumps({"id": "law", "name": "Law"}), encoding="utf-8")
    (law / "rag_index.sqlite").write_bytes(b"index")
    settings = Settings(db_path=tmp_path / "t.db", allowed_hosts=["testserver"], rag_index_path=index,
                        domains_dir=tmp_path / "domains", licence_required=True, portal_url="http://portal.test")
    state = lic.LicenceState(tmp_path / "licence", THIS_PC, keys)
    app = create_app(settings, ollama=FakeOllama(), rag=FakeRag(), licence=state)
    client = TestClient(app)
    token = client.post("/auth/signup", json={"email": "ana@example.com", "password": "secret123"}).json()["token"]
    client.headers["Authorization"] = f"Bearer {token}"
    return {"client": client, "private": private, "app": app}


def test_an_unlicensed_pc_can_log_in_but_not_ask(env):
    c = env["client"]
    assert c.get("/licence").json()["licensed"] is False
    assert c.get("/setup/status").json()["licensed"] is False
    res = c.post("/chat", json=SEND)
    assert res.status_code == 403 and res.json()["error"] == "OmniRAG isn't activated on this PC yet."
    assert [d["licensed"] for d in c.get("/domains").json()["domains"]] == [False, False]


def test_offline_activation_with_a_request_file_and_an_activation_file(env):
    c = TestClient(env["app"])                           # works before any login (setup)
    request = c.post("/licence/request", json={"key": "omni-7k2q-m9xd-4tpa-w8rc"}).json()
    assert request["licence_key"] == KEY and request["pc_id"] == THIS_PC and request["type"] == "omnirag-activation-request"

    # ...carried to the portal, which checks the PC slots and signs a certificate for this pc_id...
    cert = certificate(env["private"], pc=request["pc_id"])
    got = c.post("/licence/activation-file", json={"certificate": cert}).json()
    assert got["licensed"] is True and got["licence"]["customer"] == "Acme Ltd" and got["licence"]["domains"] == ["ieee"]


def test_only_licensed_domains_can_be_used(env):
    c = env["client"]
    c.post("/licence/activation-file", json={"certificate": certificate(env["private"])})
    assert events(c.post("/chat", json=SEND))[-1][0] == "done"
    res = c.post("/chat", json={**SEND, "modelId": "law"})
    assert res.status_code == 403 and res.json()["error"] == "Law isn't included in this PC's licence."
    assert {d["id"]: d["licensed"] for d in c.get("/domains").json()["domains"]} == {"ieee": True, "law": False}
    assert c.post("/setup/finish", json={"domainId": "law", "tier": "low"}).status_code == 403


def test_online_activation_asks_the_portal(env, monkeypatch):
    sent = []

    async def portal(url, request, timeout=20):
        sent.append((url, request))
        return certificate(env["private"], pc=request["pc_id"])

    monkeypatch.setattr("app.licensing.fetch_certificate", portal)
    got = TestClient(env["app"]).post("/licence/activate", json={"key": KEY}).json()
    assert got["licensed"] is True
    assert sent[0][0] == "http://portal.test" and sent[0][1]["licence_key"] == KEY


def test_portal_refusals_are_shown_as_they_are(env, monkeypatch):
    async def full(url, request, timeout=20):
        raise lic.LicenceError("This licence is already used on its maximum of 3 PCs. Contact us to free one.")

    monkeypatch.setattr("app.licensing.fetch_certificate", full)
    res = TestClient(env["app"]).post("/licence/activate", json={"key": KEY})
    assert res.status_code == 400 and "maximum of 3 PCs" in res.json()["error"]
    assert TestClient(env["app"]).post("/licence/activate", json={"key": "nonsense"}).json()["error"].startswith("That doesn't look")


def test_replacing_a_working_licence_needs_a_login(env):
    env["client"].post("/licence/activation-file", json={"certificate": certificate(env["private"])})
    anonymous = TestClient(env["app"])
    res = anonymous.post("/licence/activation-file", json={"certificate": certificate(env["private"], domains=("ieee", "law"))})
    assert res.status_code == 401
    res = env["client"].post("/licence/activation-file", json={"certificate": certificate(env["private"], domains=("ieee", "law"))})
    assert res.json()["licence"]["domains"] == ["ieee", "law"]
