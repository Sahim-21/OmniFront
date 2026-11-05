"""Development stand-in for the OmniRAG licence portal (the real one is a separate project).

It implements the activation API from docs/phase7_plan.md section 5 so the app can be tested end
to end, and shows the behaviour the real portal must have:
  - unknown or revoked key -> refused
  - this PC already activated for the licence -> certificate re-issued, no extra slot used
  - free slot -> PC recorded, certificate issued
  - no free slot -> refused with the owner's contact message

Licences live in dev_licences.json and activations in dev_activations.json, next to the dev
signing key (outside the repo). Never use this with the production signing key.

  python backend/tools/dev_portal.py serve [--port 9100]
  python backend/tools/dev_portal.py sign-request <request.json> <activation.lic>   (offline activation)
  python backend/tools/dev_portal.py list
"""

import argparse
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from cryptography.hazmat.primitives import serialization

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.licence import b64encode, normalise_key, LicenceError  # noqa: E402

KEYS_DIR = Path(r"D:\Sahim\omnirag-dev-keys")
KEY_ID = "dev-1"
LICENCES = KEYS_DIR / "dev_licences.json"
ACTIVATIONS = KEYS_DIR / "dev_activations.json"

SAMPLE_LICENCES = {
    "OMNI-DEV1-IEEE-2PCS-0001": {"licence": "L-DEV-001", "customer": "Dev tester", "domains": ["ieee"],
                                 "max_pcs": 2, "status": "active"},
    "OMNI-DEV2-IEEE-1PCS-0002": {"licence": "L-DEV-002", "customer": "Single-PC customer", "domains": ["ieee"],
                                 "max_pcs": 1, "status": "active"},
    "OMNI-DEV3-REVO-KEDX-0003": {"licence": "L-DEV-003", "customer": "Revoked customer", "domains": ["ieee"],
                                 "max_pcs": 1, "status": "revoked"},
}


class Refused(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def _load(path, default):
    if not path.exists():
        path.write_text(json.dumps(default, indent=2), encoding="utf-8")
    return json.loads(path.read_text(encoding="utf-8"))


def _signing_key():
    return serialization.load_pem_private_key((KEYS_DIR / f"{KEY_ID}.pem").read_bytes(), password=None)


def issue(request):
    """The portal's activation decision for one request; returns the certificate."""
    licences = _load(LICENCES, SAMPLE_LICENCES)
    activations = _load(ACTIVATIONS, [])
    try:
        key = normalise_key(request.get("licence_key"))
    except LicenceError:
        raise Refused(404, "That licence key isn't valid.")
    pc = str(request.get("pc_id") or "")
    if len(pc) != 64:
        raise Refused(400, "The activation request is damaged. Create a new one in OmniRAG.")
    lic = licences.get(key)
    if lic is None:
        raise Refused(404, "That licence key isn't valid.")
    if lic["status"] != "active":
        raise Refused(410, "This licence has been revoked. Contact us if you think this is a mistake.")

    live = [a for a in activations if a["licence"] == lic["licence"] and not a.get("released_at")]
    if not any(a["pc_id"] == pc for a in live):
        if len(live) >= lic["max_pcs"]:
            raise Refused(403, f"This licence is already used on its maximum of {lic['max_pcs']} "
                               f"PC{'s' if lic['max_pcs'] != 1 else ''}. Contact us to free one.")
        activations.append({"licence": lic["licence"], "pc_id": pc, "pc_name": request.get("pc_name"),
                            "app_version": request.get("app_version"),
                            "activated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
        ACTIVATIONS.write_text(json.dumps(activations, indent=2), encoding="utf-8")

    payload = {"v": 1, "licence": lic["licence"], "customer": lic["customer"], "domains": lic["domains"],
               "pc_id": pc, "issued": date.today().isoformat(), "key_id": KEY_ID}
    data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return f"{b64encode(data)}.{b64encode(_signing_key().sign(data))}"


def serve(port):
    import uvicorn
    from fastapi import FastAPI, Request
    from fastapi.responses import JSONResponse

    app = FastAPI(title="OmniRAG dev licence portal")

    @app.post("/api/v1/activate")
    async def activate(request: Request):
        try:
            return {"certificate": issue(await request.json())}
        except Refused as exc:
            return JSONResponse({"error": str(exc)}, status_code=exc.status)

    print(f"Dev licence portal on http://127.0.0.1:{port}  (licences: {LICENCES})")
    uvicorn.run(app, host="127.0.0.1", port=port)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--port", type=int, default=9100)
    r = sub.add_parser("sign-request")
    r.add_argument("request_file", type=Path)
    r.add_argument("activation_file", type=Path)
    sub.add_parser("list")
    args = ap.parse_args()

    if args.cmd == "serve":
        serve(args.port)
    elif args.cmd == "sign-request":
        try:
            cert = issue(json.loads(args.request_file.read_text(encoding="utf-8")))
        except Refused as exc:
            sys.exit(f"Refused: {exc}")
        args.activation_file.write_text(cert, encoding="utf-8")
        print(f"Activation file written: {args.activation_file}")
    else:
        for key, lic in _load(LICENCES, SAMPLE_LICENCES).items():
            used = [a for a in _load(ACTIVATIONS, []) if a["licence"] == lic["licence"] and not a.get("released_at")]
            print(f"{key}  {lic['licence']}  {lic['customer']:<22} {lic['status']:<8} PCs {len(used)}/{lic['max_pcs']}  domains {lic['domains']}")


if __name__ == "__main__":
    main()
