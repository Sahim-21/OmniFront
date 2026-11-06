# Phase 7 plan: installer, setup and licensing (OmniRAG)

Goal: a customer gets **one installer and a licence key**. They double-click, activate, pick a
domain and a model (with the one that suits their PC highlighted), and from then on OmniRAG
works offline. More domains and models can be added later from inside the app.

Status: planning done 5 Nov 2026. **Step 7.1 done** on branch `phase7-installer`: the backend can
serve the built screens (`OMNI_FRONTEND_DIR`) and all app data sits under one folder
(`OMNI_DATA_DIR`); a production build calls the API at the address it was loaded from.
Checked end to end on port 8123 with `dist/` and a separate data folder.
**Step 7.2 done** (uncommitted): domains are packs (`backend/app/domains.py`) found in
`<data>/domains` and an optional bundled folder; IEEE falls back to the older `rag_index_path`
when no pack exists. The catalog is domains × the same three tiers (`catalog.Catalog`), the
Atlas/Sage placeholders are gone, each question searches its domain's index, index stats follow
the active domain, and `GET /domains` lists them. `reload_domains(app)` picks up newly installed
packs. Checked live on port 8123 with the IEEE index as a real pack.
**Step 7.3 done:** first-run setup (`src/pages/Setup.jsx`): Welcome → Account → Domain → Model
(PC hardware shown, recommended tier highlighted, any tier selectable) → Install (download with
progress and cancel, optional voice model) → Finish. The account is created first so later steps
use the normal logged-in endpoints; only `GET /setup/status` is public. `POST /setup/finish`
checks the domain and model are installed, makes them active and marks the install set up.
Installs with an active model from before count as set up. Tested by the owner on a fresh
data folder (port 8124). The licence step goes before Account in 7.4.
**Step 7.4 done:** licence check in the app. `backend/app/licence.py` (PC id = SHA-256 of a salt +
Windows `MachineGuid`; Ed25519 certificate check; `<data>/licence/activation.cert`),
`licensing.py` (endpoints, `require_domain`), setup's new Licence step and an `/activate` screen
for installs that lose their licence. Online and offline (request file / activation file)
activation. Only licensed domains can be used; replacing a working licence needs a login.
`PRODUCTION_KEYS` is empty until the portal's key exists; the development key (`dev-1`, private
half in `D:\Sahim\omnirag-dev-keys`) and `OMNI_DEV_SKIP_LICENCE` work only when running from
source. `backend/tools/dev_portal.py` implements the activation API (seat limits, revocation,
re-issue for the same PC) as the reference for the real portal. Tested by the owner offline on
port 8125; seat limits and refusals checked live.
**Step 7.5a done:** packaged backend. `backend/omnirag_backend.py` (entry point; windowed exe logs
to `<data>/logs/backend.log`), `backend/packaging/omnirag-backend.spec` (collects faster-whisper,
ctranslate2, onnxruntime, av, tokenizers), `build_backend.py` (screens + PyInstaller + `frontend/`
and `domains/` next to the exe). Packaged defaults: data in `C:\ProgramData\OmniRAG`, screens and
shipped packs next to the exe. Trusted licence keys are chosen per build: test builds add the dev
key; release builds need `PRODUCTION_KEYS` and refuse to build without it. The exe was tested on its
own (no Python): setup, answers, PDF indexing and voice transcription all work. 287 MB + packs.
**Step 7.5b-c done:** Tauri desktop app (`desktop/`), bundled Ollama 0.40.14 (CPU, Vulkan, CUDA 12),
NSIS installer (~0.9 GB, `desktop/build_desktop.py`); tested by the owner on 5 Nov 2026.
**Step 7.6 in progress** (branch `phase7.6-finishing`): data-folder permissions for all users and
the uninstaller's keep/delete-data choice (`desktop/src-tauri/windows/hooks.nsh`), generated
`THIRD_PARTY_NOTICES.txt` (`desktop/notices.py`), readable launcher log times, OmniRAG favicon.
Remaining: code signing (team decision), an EULA, and the IEEE papers' distribution rights.

---

## 1. Decisions (owner, 5 Nov 2026)

| Topic | Decision |
|---|---|
| Desktop shell | **Tauri** (small, uses the Edge WebView2 built into Windows 10/11) |
| Licence management | **Our own licence portal** (website), not a third-party service |
| Releasing a PC slot | **Only the owner** (from the portal's admin side), never customers |
| Users per install | **Several people share one install** (one PC, several OmniRAG accounts) |
| Domain and model choice | In a **first-run setup** inside the app, reachable again later |
| Offline activation | **Yes** (assumed, recommended): PCs that are never online can still activate |
| Platform | Windows only for now |

Still open: what the one-time payment includes; official minimum RAM (8 GB laptop test);
whether models ship inside the installer or download during setup (see section 6).

---

## 2. What gets installed where

Several people share one install, so app data is **per PC**, not per Windows user.

| Location | Contents | Who writes |
|---|---|---|
| `C:\Program Files\OmniRAG\` | Desktop app, packaged backend, bundled Ollama, built screens, domain packs shipped with the installer (IEEE index) | Installer only |
| `C:\ProgramData\OmniRAG\` | `omnifront.db` (accounts, chats), `uploads\`, `user_indexes\`, `whisper\`, `models\` (Ollama), `domains\` (downloaded packs), `licence\` (activation certificate) | The app (installer grants all local users write access) |

The backend already reads every path from settings; 7.1 adds one `OMNI_DATA_DIR` setting so the
launcher only has to pass a single folder.

---

## 3. How the pieces run

```
OmniRAG.exe (Tauri window)
  ├─ starts ollama.exe serve      127.0.0.1:<private port>, OLLAMA_MODELS=ProgramData\...\models
  ├─ starts omnirag-backend.exe 127.0.0.1:<free port>,  OMNI_DATA_DIR=ProgramData\OmniRAG
  │     └─ serves the built screens and the API from the same address
  └─ opens its window on http://127.0.0.1:<port>/ ; stops both processes on exit
```

- **Bundled Ollama** (MIT licence, version 0.13.1+ for Ministral 3) on a **private port**, so it
  never clashes with an Ollama the customer may have installed themselves.
- **Same address for screens and API**, so no cross-origin setup is needed in the packaged app.
  Development stays as it is (Vite on 5173, backend on 8000).
- Everything still listens on 127.0.0.1 only.

---

## 4. First-run setup (and "add more later")

Shown on first launch, and again from Settings for anything not yet installed.

| Step | Screen | Notes |
|---|---|---|
| 1 | **Activate** | Enter licence key → online activation. "No internet on this PC?" → offline activation (section 5.4) |
| 2 | **Choose domain** | Domains in the licence are selectable; others shown as "not in your licence". Only **IEEE** today |
| 3 | **Choose model** | PC's RAM and graphics card, **recommended tier highlighted** (existing hardware check), size and speed of each tier |
| 4 | **Install** | Downloads with progress and cancel: chosen model, search model, optional voice model, domain pack if not bundled |
| 5 | **Create the first account** | Then the normal app |

**Later, from inside the app:** *Manage models* (exists), new *Manage domains* (add a licensed
domain), new *Licence* page (enter an upgraded key; re-activates to pick up new domains).

**Domains** become a list instead of the hard-wired IEEE index. A domain pack is a folder:

```
domains/ieee/
  domain.json        {"id": "ieee", "name": "IEEE COSMIC 2025", "version": 1,
                      "embed_model": "nomic-embed-text", "index": "rag_index.sqlite"}
  rag_index.sqlite
```

The catalog's model list ("IEEE Model", "Atlas", "Sage") is reorganised as domains × tiers.

---

## 5. Licensing

### 5.1 The licence portal (separate project, separate repo: `omnirag/omnirag-portal`)

The only online part of OmniRAG.

| Area | Features |
|---|---|
| **Admin (owner only)** | Create licence (customer, email, domains, **max PCs**, notes) · see each licence's PCs (name, first activated, app version) · **release a PC** (frees a slot) · revoke licence · issue offline activation files · audit log |
| **Customer** | Log in, see their key, domains and activated PCs (read-only), download the installer, offline activation page |
| **Public landing page** | Product, domains, pricing, contact / buy |

Stack: FastAPI + PostgreSQL + React (same skills as the app), hosted on a managed service
(Render/Railway or similar) with managed backups. Admin login with a strong password + TOTP
two-factor. Payments later.

**Data model**

| Table | Main fields |
|---|---|
| `customers` | id, name, email, created_at |
| `licences` | id, customer_id, key_hash, domains[], max_pcs, status (active/revoked), notes, created_at |
| `activations` | id, licence_id, pc_id, pc_name, app_version, method (online/offline), activated_at, released_at |
| `audit_log` | who, what, when |

Licence keys are stored hashed, like passwords. Used slots = activations with `released_at` empty.

### 5.2 Keys, PC identity and certificates

- **Licence key**: random, human-typeable, e.g. `OMNI-7K2Q-M9XD-4TPA-W8RC`. It's only a lookup;
  all trust comes from the signed certificate.
- **PC id**: SHA-256 of Windows' `MachineGuid` (same for every Windows user on the PC, which
  suits a shared install) with an OmniRAG-specific salt. Changes if Windows is reinstalled,
  which then needs a new activation.
- **Activation certificate**: issued by the portal, stored in `ProgramData\OmniRAG\licence\`,
  checked **offline on every app start** with the portal's public key built into the app:

```
payload (JSON):  {"v": 1, "licence": "L-000123", "customer": "Acme Ltd",
                  "domains": ["ieee"], "pc_id": "<sha256>", "issued": "2026-11-05",
                  "key_id": "2026-1"}
certificate   =  base64url(payload) + "." + base64url(Ed25519 signature of payload)
```

- **The private signing key exists only on the portal server** (as a secret), never in the app,
  the repo or a laptop. `key_id` allows replacing the key later.

### 5.3 Online activation (normal case)

```
App → POST https://<portal>/api/v1/activate
      {"licence_key": "...", "pc_id": "...", "pc_name": "RECEPTION-PC", "app_version": "1.0.0"}
Portal: key valid and active?  this pc_id already active for it?  (re-issue, no new slot)
        else used slots < max_pcs?  → record activation, return {"certificate": "..."}
        else 403 {"error": "This licence is already used on its maximum of 3 PCs. Contact us to free one."}
```

The same call with an already-activated PC refreshes the certificate, e.g. after the owner adds a
domain to the licence. It never uses a second slot.

### 5.4 Offline activation (PC never online)

1. The app shows a **request file / code** (licence key + pc_id + PC name).
2. The customer carries it to any online device (USB stick or typing it) and uploads it on the
   portal's offline page; the same slot check runs.
3. The portal returns an **activation file**, carried back and opened in the app.

A signed certificate is ~150 characters, too long to type comfortably, so files (or copy and
paste) are the main path.

### 5.5 Releasing PCs (owner only)

The owner releases a PC in the admin area (e.g. the customer replaced a PC), which frees its slot.
**Known limit:** an offline PC can't be switched off remotely, so a released PC's certificate
keeps working. Mitigations: releases only by the owner (decided), the app can produce an
"uninstalled" confirmation code to show the owner, and future app updates can carry a
revocation list.

---

## 6. Packaging and installer

- **Backend:** PyInstaller (one folder) → `omnirag-backend.exe`. Native libraries to verify:
  ctranslate2, onnxruntime, av, numpy, argon2. Pin a Python version PyInstaller supports.
- **Screens:** `npm run build`, served by the backend.
- **Shell:** Tauri v2 app launching both sidecars, WebView2 window, one instance only, tray icon
  optional.
- **Installer:** Tauri's NSIS bundler: Program Files install, ProgramData folder with write
  access for local users, Start-menu and desktop shortcuts, uninstaller (asks whether to keep
  data), EULA screen, third-party notices.
- **Models in the installer?** Options for the owner:
  - Small installer, models downloaded in setup step 4 (one-time internet) **recommended for v1**
  - "Offline edition": installer or USB pack with the search model + Low (~3.5 GB)
- **Code signing (required):** Smart App Control blocks unsigned native code (seen on the test
  PC). Buy a code-signing certificate (Azure Trusted Signing or an OV certificate) and sign the
  installer, the Tauri exe, the backend exe and bundled DLLs.
- **Licence notices:** Ministral 3 (Apache 2.0), Qwen 2.5 7B/14B (Apache 2.0), nomic-embed-text
  (Apache 2.0), Whisper base.en (MIT), Ollama (MIT), Python and npm dependencies (generated list).

---

## 7. Build order

| Step | App (this repo) | Portal (new repo) |
|---|---|---|
| 7.1 | **Self-contained app:** backend serves the built screens; one data folder setting | Agree the activation API and certificate format (section 5) |
| 7.2 | Domains as packs; catalog = domains × tiers | Database + admin dashboard (create licence, PCs, release) |
| 7.3 | First-run setup screens + Manage domains | Activation API + offline activation page |
| 7.4 | Licence check: PC id, certificate verify, activation screen (against a local fake portal) | Customer page + landing page, hosting |
| 7.5 | Packaging: PyInstaller + bundled Ollama + Tauri | Production signing key, backups |
| 7.6 | Installer, code signing, notices | Payments (later) |
| 7.7 | Test on a clean Windows PC and the 8 GB laptop (also finishes Phase 6: microphone, minimum RAM) | |

The app and portal meet only at the activation API and certificate format, so they can be built
in parallel once section 5 is agreed.
