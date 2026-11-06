"""Licence check: this PC's identity, the signed activation certificate, and activating.

How it works (docs/phase7_plan.md, section 5):
  - Each PC activates once. The licence portal checks the key and the licence's free PC slots,
    then returns a certificate signed with the portal's private key.
  - The app keeps the certificate in <data>/licence/ and checks it offline on every start with the
    portal's public key (below). It never needs the internet again.

Certificate = base64url(payload JSON) + "." + base64url(Ed25519 signature of those JSON bytes)
payload     = {"v": 1, "licence": "L-000123", "customer": "Acme Ltd", "domains": ["ieee"],
               "pc_id": "<sha256 hex>", "issued": "2026-11-05", "key_id": "2026-1"}

The private signing key exists only on the portal server, never in this repo or the app.
"""

import base64
import binascii
import hashlib
import json
import logging
import os
import re
import socket
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

log = logging.getLogger(__name__)

APP_VERSION = "1.0.0"
CERT_FILE = "activation.cert"
PC_ID_SALT = b"omnirag-pc-v1:"
KEY_RE = re.compile(r"^OMNI(-[A-Z0-9]{4}){4}$")

# Public keys the app trusts, by key_id (raw Ed25519 public key, base64url).
# The live portal's key (omnirag-portal.pages.dev). The private half lives only in the portal's
# Cloudflare secrets and the owner's password manager.
PRODUCTION_KEYS: dict = {"2026-1": "QVi2O4jiBF_WoSLb-g8PlPf6OWsYEAARpzM4EmbTrws"}
# Development key (private half kept outside the repo, D:\Sahim\omnirag-dev-keys). Trusted only when
# running from source, never in the packaged app.
DEV_KEYS = {"dev-1": "qYuZ9jchX5MtbkPJhu0l_zBtavZCEs5MyeQRK17DWm8"}

NOT_ACTIVATED = "OmniRAG isn't activated on this PC yet."
PORTAL_DOWN = "Couldn't reach the licence server. Check the internet connection, or activate offline with a file."


class LicenceError(Exception):
    """A user-safe reason the licence can't be used or activated."""


@dataclass(frozen=True)
class Licence:
    licence_id: str
    customer: str
    domains: tuple
    pc_id: str
    issued: str
    key_id: str

    def allows(self, domain_id):
        return domain_id in self.domains


def running_from_source():
    return not getattr(sys, "frozen", False)      # PyInstaller sets sys.frozen in the packaged app


def trusted_keys():
    keys = dict(PRODUCTION_KEYS)
    keys.update(_build_keys())
    if running_from_source():
        keys.update(DEV_KEYS)
    return keys


def _build_keys():
    """Extra public keys chosen when the app was packaged (backend/packaging/build_backend.py writes
    app/_build_keys.py: the dev key for test builds, nothing for release builds). Never committed."""
    try:
        from . import _build_keys
    except ImportError:
        return {}
    return dict(getattr(_build_keys, "TRUSTED", {}))


# ---- this PC ---------------------------------------------------------------------------------

def _machine_guid():
    """Windows' MachineGuid: the same for every Windows user on the PC, new after a reinstall."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography",
                            0, winreg.KEY_READ | getattr(winreg, "KEY_WOW64_64KEY", 0)) as key:
            return winreg.QueryValueEx(key, "MachineGuid")[0]
    except (ImportError, OSError):
        pass
    for path in ("/etc/machine-id", "/var/lib/dbus/machine-id"):      # development on other systems
        try:
            return Path(path).read_text().strip()
        except OSError:
            continue
    return str(uuid.getnode())


def pc_id(raw=None):
    return hashlib.sha256(PC_ID_SALT + (raw or _machine_guid()).encode("utf-8")).hexdigest()


def pc_name():
    return (os.environ.get("COMPUTERNAME") or socket.gethostname() or "PC")[:64]


def normalise_key(key):
    key = re.sub(r"\s+", "", str(key or "")).upper()
    if not KEY_RE.match(key):
        raise LicenceError("That doesn't look like a licence key. It should look like OMNI-XXXX-XXXX-XXXX-XXXX.")
    return key


# ---- certificates ----------------------------------------------------------------------------

def _b64decode(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def b64encode(data):
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def verify(certificate, expected_pc_id, keys=None):
    """Returns the Licence, or raises LicenceError saying why the certificate can't be used."""
    keys = trusted_keys() if keys is None else keys
    try:
        payload_b64, sig_b64 = str(certificate).strip().split(".")
        payload_bytes, signature = _b64decode(payload_b64), _b64decode(sig_b64)
        payload = json.loads(payload_bytes)
    except (ValueError, binascii.Error):
        raise LicenceError("The activation file is damaged or isn't an OmniRAG activation.") from None
    if not isinstance(payload, dict) or payload.get("v") != 1:
        raise LicenceError("This activation is for a different version of OmniRAG.")

    public = keys.get(payload.get("key_id"))
    if not public:
        raise LicenceError("This activation wasn't issued by the OmniRAG licence server.")
    try:
        Ed25519PublicKey.from_public_bytes(_b64decode(public)).verify(signature, payload_bytes)
    except (InvalidSignature, ValueError):
        raise LicenceError("This activation wasn't issued by the OmniRAG licence server.") from None

    if payload.get("pc_id") != expected_pc_id:
        raise LicenceError("This activation belongs to a different PC. Activate OmniRAG on this PC.")
    domains = payload.get("domains")
    if not isinstance(domains, list) or not all(isinstance(d, str) for d in domains):
        raise LicenceError("The activation file is damaged or isn't an OmniRAG activation.")
    return Licence(
        licence_id=str(payload.get("licence", "")),
        customer=str(payload.get("customer", "")),
        domains=tuple(domains),
        pc_id=payload["pc_id"],
        issued=str(payload.get("issued", "")),
        key_id=payload["key_id"],
    )


class LicenceState:
    """The licence of this install, kept in <data>/licence/activation.cert."""

    def __init__(self, folder, this_pc_id=None, keys=None):
        self.folder = Path(folder)
        self.pc_id = this_pc_id or pc_id()
        self.keys = keys
        self.licence = None
        self.problem = NOT_ACTIVATED
        self.reload()

    @property
    def path(self):
        return self.folder / CERT_FILE

    def reload(self):
        self.licence, self.problem = None, NOT_ACTIVATED
        if not self.path.is_file():
            return
        try:
            self.licence = verify(self.path.read_text(encoding="utf-8"), self.pc_id, self.keys)
            self.problem = None
        except (OSError, LicenceError) as exc:
            self.problem = str(exc) if isinstance(exc, LicenceError) else "The saved activation can't be read."
            log.warning("licence not usable: %s", self.problem)

    def install(self, certificate):
        """Checks a certificate for this PC and saves it; raises LicenceError if it isn't valid."""
        licence = verify(certificate, self.pc_id, self.keys)
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(str(certificate).strip(), encoding="utf-8")
        tmp.replace(self.path)
        self.licence, self.problem = licence, None
        return licence


# ---- activating ------------------------------------------------------------------------------

def activation_request(key, this_pc_id):
    """What the portal needs to activate this PC; also the offline request file's contents."""
    return {"type": "omnirag-activation-request", "v": 1, "licence_key": normalise_key(key),
            "pc_id": this_pc_id, "pc_name": pc_name(), "app_version": APP_VERSION}


async def fetch_certificate(portal_url, request, timeout=20):
    """Online activation: asks the portal for this PC's certificate."""
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(f"{portal_url.rstrip('/')}/api/v1/activate", json=request)
    except httpx.HTTPError:
        raise LicenceError(PORTAL_DOWN) from None
    try:
        body = resp.json()
    except ValueError:
        body = {}
    if resp.status_code != 200:
        raise LicenceError(body.get("error") or f"The licence server refused the activation ({resp.status_code}).")
    if not body.get("certificate"):
        raise LicenceError("The licence server sent an unexpected answer. Please try again.")
    return body["certificate"]
