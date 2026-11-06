# OmniRAG handover: continue on another PC

Written 5 Nov 2026 at the end of a long session on the test PC, so work can continue anywhere
(updated 6 Nov 2026: 7.6 merged, licence portal built). Read with `CLAUDE.md` (always
loaded by Claude Code), `docs/phase7_plan.md`, `docs/decision.md` and
`docs/licence_portal_brief.md`.

## 1. Where things stand

**Product:** OmniRAG (repo/internal name OmniFront): an offline RAG assistant sold for a one-time
payment. Runs entirely on the customer's PC: desktop app (Tauri) → local backend (FastAPI,
packaged with PyInstaller) → bundled Ollama. First domain: 73 IEEE COSMIC 2025 papers.

| Phase | State |
|---|---|
| 0-5 App (auth, chat, documents, models, voice) | Done, merged into `main` |
| 6 Testing | Eval done (low tier = Ministral 3 3B); hands-on checklist 8/10 pass, 4 bugs fixed. Left: real microphone, 8 GB laptop |
| 7.1 Self-contained app | Done |
| 7.2 Domain packs | Done |
| 7.3 First-run setup | Done |
| 7.4 Licence check + activation (app side) | Done |
| 7.5 Packaging: backend exe, bundled Ollama, Tauri app, installer | Done; installer tested by the owner (install, online activation, download, answer, clean shutdown) |
| 7.6 Signing, notices, permissions, uninstaller | Done and merged, except code signing (awaits a team decision) |
| Licence portal (separate project) | **Live** at https://omnirag-portal.pages.dev (private repo `omnirag/omnirag-portal`, Sahim-21 is a collaborator); the app points at it since 6f71910. Details: `docs/PROGRESS.md` |

**Git:** everything is merged into **`main`** (6 Nov 2026: Phase 6 via pull request #2, Phase
7.1-7.5 via merge 0bdfce5), so a plain clone gets it all:

    git clone https://github.com/Sahim-21/OmniFront

**Test installer:** attached to the GitHub Release `v1.0.0-test` (854 MB, too big for git). It is a
**test build**: it trusts the development licence key, so activate it with a dev-portal key
(section 4). Not for customers.

## 2. Set up a new PC for development

Windows 11. Python 3.14, Node 22+, Git, Ollama (from ollama.com).

    git clone https://github.com/Sahim-21/OmniFront
    cd OmniFront
    python -m venv backend/.venv
    backend/.venv/Scripts/python -m pip install -r backend/requirements.txt
    npm install
    ollama pull ministral-3:3b
    ollama pull nomic-embed-text

Run from source (no licence needed when running from source with this flag; the IEEE pack is in
the repo):

    set OMNI_DEV_SKIP_LICENCE=1
    set OMNI_BUNDLED_DOMAINS_DIR=domain-packs
    backend/.venv/Scripts/python backend/run.py        (backend on 127.0.0.1:8000)
    npm run dev                                         (app on localhost:5173)

Tests: `backend/.venv/Scripts/python -m pytest backend` (147) and `npm test` (17).

What used to live outside the repo and is now in it:
- `domain-packs/ieee/`: the IEEE paper index as a domain pack (`domain.json` + `rag_index.sqlite`).
- `docs/eval/`: the 20-question eval set and every saved model result.
- `docs/test-files/`: upload test files for the Phase 6 checklist.

## 3. Build the installer

Extra tools (one time): Rust (`winget install Rustlang.Rustup`), Visual Studio 2022 Build Tools with
the C++ workload (`winget install Microsoft.VisualStudio.2022.BuildTools --override "--passive --wait
--add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"`), and
`backend/.venv/Scripts/python -m pip install -r backend/requirements-build.txt`.

Use a drive with ~10 GB free for `--out` (the test PC used E:):

    # 1. Ollama: download and unzip the official Windows build into <out>/ollama
    #    https://github.com/ollama/ollama/releases/download/v0.40.14/ollama-windows-amd64.zip
    # 2. Packaged backend (+ screens + IEEE pack)
    backend/.venv/Scripts/python backend/packaging/build_backend.py --channel test --domains domain-packs --out E:/OmniRAG-build
    # 3. Desktop app + installer (cd desktop && npm install first)
    backend/.venv/Scripts/python desktop/build_desktop.py --out E:/OmniRAG-build
    #    -> <out>/cargo-target/release/bundle/nsis/OmniRAG_1.0.0_x64-setup.exe

`--channel release` builds refuse to run until the portal's public key is in `PRODUCTION_KEYS`.
Ollama ships with CUDA 12 (NVIDIA) and Vulkan (AMD/Intel); CUDA 13 is left out (see
`desktop/build_desktop.py`).

Installed layout: `C:\Program Files\OmniRAG\` (app, `backend\`, `ollama\`) and
`C:\ProgramData\OmniRAG\` (database, licence, uploads, models, logs; shared by all Windows users).

## 4. Licensing: what exists and the dev key

- App side done: `backend/app/licence.py`, `licensing.py`, setup's Licence step, `/activate` screen.
- `backend/tools/dev_portal.py`: local stand-in portal implementing the activation rules; its
  licence and activation records are JSON files kept next to the dev key.
- **The development private key is NOT in git** (on the test PC: `D:\Sahim\omnirag-dev-keys\dev-1.pem`,
  with `dev_licences.json`, `dev_activations.json`). Keys don't belong in repositories, even
  private ones. To test on another PC either:
  - copy that folder across by USB and set the path in `dev_portal.py` (`KEYS_DIR`), or
  - generate a new dev key pair there and replace the public key in `licence.py` `DEV_KEYS`
    (test builds then need rebuilding).
- Sample dev keys (from `dev_portal.py`): `OMNI-DEV1-IEEE-2PCS-0001` (2 PCs),
  `OMNI-DEV2-IEEE-1PCS-0002` (1 PC), `OMNI-DEV3-REVO-KEDX-0003` (revoked).
- **The real portal is live** (6 Nov 2026): https://omnirag-portal.pages.dev, repo
  github.com/omnirag/omnirag-portal (its own `docs/PROGRESS.md` and `README.md`). The app trusts its
  production key (`PRODUCTION_KEYS["2026-1"]`) and defaults to that address; release builds
  (`--channel release`) trust only that key. A release installer was installed and activated with
  a real licence. `docs/licence_portal_brief.md` is the original brief (now historical).

## 5. Owner decisions still open

- **Rights to the IEEE papers:** the IEEE domain pack ships text excerpts of the COSMIC 2025 papers
  inside every installer. Confirm the permission (IEEE and/or the authors) to distribute them
  commercially before selling. Legal question, not technical.
- **Code-signing route:** team decision from the shared brief (section 6).
- Official minimum RAM: 8 GB or 16 GB (time Ministral 3 3B on a real 8 GB laptop; OmniRAG uses
  ~4.2-4.6 GB on the low tier).
- Medium tier: Ministral 3 3B (low, 18/20) outscores Qwen 2.5 7B (medium, 16/20); consider
  Ministral 3 8B.
- What the one-time payment includes; Windows only or macOS too.
- Fine-tuned model: colleagues only prepared training data (no model exists).
- Colleagues' demo had "General Assistant" and "Math Tutor" modes; not in OmniRAG.

## 6. Phase 7.6 (done) and known loose ends

7.6 is merged into `main`; the one part still open is:
- **Code signing** (required: Smart App Control blocks unsigned native code). Buy a certificate
  (Azure Trusted Signing or OV) and sign the installer, `OmniRAG.exe`, `omnirag-backend.exe`, DLLs.
  The team decides the route from the shared brief "Code signing and licensing"
  (https://claude.ai/artifact/VMBZpX6SFZg5gTBYZS1ZAd; private, shared from its Share menu).
- Done in 7.6 (merged, 6 Nov 2026):
  - **ProgramData permissions:** `desktop/src-tauri/windows/hooks.nsh` creates
    `C:\ProgramData\OmniRAG` after install/update and grants the built-in Users group
    (`*S-1-5-32-545`) modify rights, so every Windows user of the PC can use OmniRAG.
  - **Uninstaller:** Tauri's "Delete the application data" checkbox now also removes
    `C:\ProgramData\OmniRAG`; unticked (and always during updates) everything is kept.
  - **Licence notices:** `desktop/notices.py` writes `THIRD_PARTY_NOTICES.txt` at each build (models,
    Ollama/ggml/CUDA, every Python package, JavaScript package and Rust crate with licence texts);
    installed next to `OmniRAG.exe`.
  - Launcher log times are readable UTC dates; the favicon is the OmniRAG icon; Vite's unused
    template icons (`public/icons.svg`) are removed.
  - The program is `OmniRAG.exe` (`mainBinaryName`), and each install/update first empties the
    program's `backend\` and `ollama\` folders so no old version's files linger.
  - Tested by the owner on 6 Nov 2026: update over an existing install (data, licence and models
    kept; Users group gets modify rights), uninstall with the data box unticked (data kept),
    reinstall (straight to login). Not tested: uninstall with the box ticked (owner skipped it).
- Still open: an end-user licence agreement (EULA) for the installer (owner/legal to write);
  "New chat" silently stops a running answer (a confirm prompt could be friendlier).

Known limit of the shared install: every Windows user can read `C:\ProgramData\OmniRAG`, so a
technically skilled user could open the database directly and read other users' chats. Accounts
separate people inside the app, not on disk.

Phase 6 leftovers: voice with a real microphone; the 8 GB laptop timing (both easy with the installer).

## 7. Notes from the test PC (not needed elsewhere, for reference)

- D: had only ~2 GB free, so builds and test installs went to E: (`E:\OmniRAG-build`,
  `E:\OmniFront-fresh`, `E:\OmniFront-7x-data`).
- About 14 GB of rejected models are still in the test PC's own Ollama (qwen2.5:3b, phi4-mini,
  llama3.2:3b, granite3.3:2b, test quantisations). Ask the owner before deleting.
- Smart App Control was turned off on the test PC during Phase 6.
- Earlier packaged-exe test data was moved to `C:\ProgramData\OmniRAG.before-installer-test`.

## 8. Working with the owner

- Show options as a compact comparison table with a recommendation; the owner decides.
- Write decisions in `docs/decision.md`; keep `CLAUDE.md` current.
- The owner approves commits and pushes; ask first.
- The owner likes PDF reports for results (`backend/eval/make_report.py`) and live views for long runs.

## 9. Handing the project to someone else: access checklist

Read `CLAUDE.md`, `docs/PROGRESS.md` (this repo) and `docs/PROGRESS.md` in the portal repo first.
Everything below is **not in git** and has to be handed over by the owner:

| What | Why / where |
|---|---|
| GitHub access | App repo `Sahim-21/OmniFront`; portal repo `omnirag/omnirag-portal` (private; the new person needs an invite from the `omnirag` account) |
| Cloudflare access | Account ragmodel10@gmail.com, Pages project `omnirag-portal` (secrets, deployments, custom domain). Add them as a member rather than sharing the login |
| Supabase access | Project `vskelinqiksxakjrkjes` (database, users, the admins table, auth settings). Invite as a team member |
| Portal admin login | Their own Supabase user + a row in the `admins` table + their own authenticator app. Don't share the owner's |
| **Production signing key** (`SIGNING_KEY`) and `KEY_ENCRYPTION_KEY` | Only in Cloudflare secrets and the owner's password manager. The new person normally does not need them; they only need them to move the portal to another host. The private key can't be read back from Cloudflare, so the password-manager copy is the only backup |
| Dev signing key | `D:\Sahim\omnirag-dev-keys\dev-1.pem` on the test PC (test builds only; see section 4) |
| Release installer | Built from `main` 6f71910 and kept off GitHub (896 MB). Rebuild with the commands in `docs/PROGRESS.md` section 5, or take the copy the owner saved. It is unsigned: do not distribute before code signing |
| Build tools | Python 3.14, Node 22+, Rust + Visual Studio Build Tools, NSIS (comes with Tauri), Ollama unzipped into `<out>\ollama` (section 3). Output on a drive with 10+ GB free |
| Eval data | `ieee_project\eval\questions_v1.json` (only needed to re-run model evaluations) |
| Open owner decisions | Code signing, EULA, IEEE distribution rights, minimum RAM, product scope (section 5) |

Before the person starts: make sure `main` in both repos is what they clone, and tell them the
rules in `CLAUDE.md` (ask before committing/pushing; never put a private key in a repo).
