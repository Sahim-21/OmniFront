# OmniRAG licence portal: build brief

This is everything needed to build the **licence portal** (a separate project, e.g. a new repo
`OmniFront-portal`) on any PC, without reading the app's code. The app side is finished and tested
(Phase 7.4); the portal only has to honour the contract below.

Background: `docs/phase7_plan.md` section 5. Reference implementation of the activation rules:
`backend/tools/dev_portal.py` (a small stand-in used for testing; same behaviour, no website).

---

## 1. What the portal is

The only online part of OmniRAG. Three areas:

| Area | Who | Features |
|---|---|---|
| **Admin** | Owner only (strong password + TOTP two-factor) | Create licence (customer, email, domains, **max PCs**, notes); list licences and their activated PCs (PC name, first activated, app version, method); **release a PC** (frees a slot; owner only, never customers); revoke a licence; offline activation on a customer's behalf; audit log |
| **Customer** | Customers (login) | See their key, domains and activated PCs (read-only); download the installer; **offline activation page** (upload request file, download activation file) |
| **Public** | Anyone | Landing page: product, domains, pricing, contact / buy |

Suggested stack (owner's skills match the app): FastAPI + PostgreSQL + React, managed hosting
(Render, Railway or similar) with managed backups. Payments later.

## 2. Data model

| Table | Fields |
|---|---|
| `customers` | id, name, email, created_at |
| `licences` | id (shown as `L-000123`), customer_id, key_hash, domains (list of domain ids, e.g. `["ieee"]`), max_pcs, status (`active`/`revoked`), notes, created_at |
| `activations` | id, licence_id, pc_id, pc_name, app_version, method (`online`/`offline`), activated_at, released_at |
| `audit_log` | who, what, when, details |

- Store licence keys **hashed** (like passwords); show the key once when created.
- Used slots = activations of the licence with `released_at` empty.

## 3. Licence keys

Format the app accepts (it upper-cases and strips spaces first):

    OMNI-XXXX-XXXX-XXXX-XXXX        regex  ^OMNI(-[A-Z0-9]{4}){4}$

Generate randomly (e.g. 16 characters from A-Z0-9, avoiding look-alikes like O/0, I/1 if you
like). The key is only a lookup; trust comes from the signed certificate.

## 4. Online activation API (the app calls this)

    POST <portal>/api/v1/activate
    Content-Type: application/json

    {
      "type": "omnirag-activation-request", "v": 1,
      "licence_key": "OMNI-7K2Q-M9XD-4TPA-W8RC",
      "pc_id": "<64 lowercase hex chars>",
      "pc_name": "RECEPTION-PC",
      "app_version": "1.0.0"
    }

Decision, in this order (exactly what `dev_portal.py` `issue()` does):

| Case | HTTP | Body |
|---|---|---|
| Key malformed or unknown | 404 | `{"error": "That licence key isn't valid."}` |
| `pc_id` not 64 characters | 400 | `{"error": "The activation request is damaged. Create a new one in OmniRAG."}` |
| Licence revoked | 410 | `{"error": "This licence has been revoked. Contact us if you think this is a mistake."}` |
| This `pc_id` already active for this licence | 200 | re-issue the certificate (**no new slot**); used after the owner adds a domain |
| Free slot | 200 | record the activation, return the certificate |
| No free slot | 403 | `{"error": "This licence is already used on its maximum of N PCs. Contact us to free one."}` |

Success body: `{"certificate": "<certificate>"}`.

The app shows the portal's `error` text to the customer as-is, so keep it plain and friendly.

## 5. Offline activation (PC without internet)

1. The app saves `OmniRAG-activation-request.json`: the same JSON as the online request above.
2. The customer uploads it on the portal (customer area, or the owner does it in admin).
3. The portal runs the **same decision** and offers the certificate as a download, a text file named
   e.g. `OmniRAG-activation.lic` containing only the certificate string.
4. The customer opens that file in the app.

## 6. The certificate (must match exactly)

    payload     = {"v": 1, "licence": "L-000123", "customer": "Acme Ltd", "domains": ["ieee"],
                   "pc_id": "<the request's pc_id>", "issued": "2026-11-05", "key_id": "2026-1"}
    data        = UTF-8 bytes of the payload JSON (any key order / spacing; the app verifies these bytes)
    certificate = base64url(data, no padding) + "." + base64url(Ed25519 signature of data, no padding)

The app checks, offline and on every start: valid signature by a key it trusts (by `key_id`),
`v == 1`, `pc_id` equals this PC, `domains` is a list of strings. Only listed domains can be used.

Python signing (as in `dev_portal.py`):

    data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    cert = b64url(data) + "." + b64url(private_key.sign(data))

## 7. Signing keys (the important security part)

- Generate one **production** Ed25519 key pair, `key_id` e.g. `"2026-1"`.
- The **private key lives only on the portal server** (host secret / env var or a KMS). Never in
  any git repo, never on a laptop, never in the app.
- The **public key** (raw 32 bytes, base64url without padding) goes into the app:
  `backend/app/licence.py` → `PRODUCTION_KEYS = {"2026-1": "<public key>"}`. Until then, release
  builds of the app refuse to build (`backend/packaging/build_backend.py --channel release`).
- `key_id` lets you rotate later: add the new public key to the app, sign new certificates with it.
- Also set the app's default portal address: `backend/app/config.py` → `portal_url`
  (currently `http://127.0.0.1:9100`, the dev portal), or the installer's environment.

The development key `dev-1` (public half in `licence.py` `DEV_KEYS`) is only for testing: it is
trusted when running from source and in **test** builds, never in release builds. Its private half
is not in git (see `docs/HANDOVER.md`).

## 8. Releasing a PC (owner only)

Set `released_at` on the activation; the slot is free again. Known limit: an offline PC can't be
switched off remotely, so a released PC's certificate keeps working. That's why only the owner
releases (e.g. after the customer confirms a PC was replaced). Later app versions can carry a
revocation list.

## 9. Testing the portal against the real app

1. Build a **test** installer pointing at your portal: run the app from source with
   `OMNI_PORTAL_URL=https://<your portal>` (or change `portal_url`), using a key pair whose public
   half is in `DEV_KEYS` or `PRODUCTION_KEYS`.
2. Create a licence with `max_pcs = 1`, activate online in the app's setup: activated.
3. Make a request file for another `pc_id` (any 64-hex string) and upload it: refused (slot full).
4. Release the PC in admin, try again: works.
5. Revoke the licence: new activations refused with the revoked message.

`dev_portal.py list` / `serve` / `sign-request` show the same behaviour locally for comparison.
