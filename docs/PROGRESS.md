# OmniRAG (OmniFront repo): progress and context for the next session

Last updated **6 Nov 2026**. Read `CLAUDE.md` first (layout, commands, gotchas), then this file
(what has happened, where things live, what comes next). `docs/HANDOVER.md` covers setting up a new
PC. The licence portal is a separate repo with its own `docs/PROGRESS.md`.

No secret values are written here, only where they live.

## 1. The product in one paragraph

OmniRAG (internal/repo name OmniFront) is an offline RAG assistant sold for a one-time payment.
Everything runs on the customer's PC: Tauri desktop app, local FastAPI backend (PyInstaller),
bundled Ollama, local Whisper. First domain pack: 73 IEEE COSMIC 2025 papers; customers can add
their own documents. The only online part is one-time licence activation (and model downloads).

## 2. Where everything is

| Thing | Where |
|---|---|
| App repo | github.com/Sahim-21/OmniFront (`main` is the truth; local copy `D:\Sahim\OmniFront`) |
| Licence portal repo | github.com/omnirag/omnirag-portal (private; Sahim-21 is a collaborator; local copy `D:\Sahim\OmniRAG-portal`) |
| Live portal | https://omnirag-portal.pages.dev (Cloudflare Pages, connected to the portal repo: push to `main` redeploys) |
| Portal database + logins | Supabase project `vskelinqiksxakjrkjes` (free tier) |
| Cloudflare account | ragmodel10@gmail.com |
| Production signing key (private) | **Only** in the portal's Cloudflare Pages secrets and the owner's password manager. Never in any repo |
| Production public key the app trusts | `PRODUCTION_KEYS["2026-1"]` in `backend/app/licence.py` |
| Dev signing key (test channel only) | `D:\Sahim\omnirag-dev-keys\dev-1.pem` (outside git) |
| Build output | `E:\OmniRAG-build` (D: has ~2 GB free; installer at `cargo-target\release\bundle\nsis\OmniRAG_1.0.0_x64-setup.exe`) |
| Test PC data | `C:\ProgramData\OmniRAG` (installed app), `E:\OmniFront-*` (test folders) |
| Docs (claude.ai) | Roadmap https://claude.ai/artifact/KdkknQ1BSV9MdjoG3XEjUc; owner guide https://claude.ai/artifact/HY1gv91qpeSyo5asD98FqW; signing + licensing for the team https://claude.ai/artifact/VMBZpX6SFZg5gTBYZS1ZAd |

## 3. What is done

| Phase | State | Commit / note |
|---|---|---|
| 0-5 App: auth, streaming RAG chat, documents, models, voice | Done | merged (PR #1, d029af3) |
| 6 Testing | Eval done (low tier Ministral 3 3B 18/20); hands-on checklist 8/10, bugs fixed. Left: real microphone, 8 GB laptop timing | `docs/phase6_results.md` |
| 7.1-7.5 Self-contained app, domain packs, first-run setup, licence check, packaged backend + Tauri installer | Done | merge 0bdfce5 |
| 7.6 Installer permissions (Users get modify on ProgramData\OmniRAG), uninstaller data choice, third-party notices, readable launcher log times | Done, tested by owner | 25ed60a |
| Licence portal (separate repo) | **Built, deployed, working** | see its PROGRESS.md |
| 7.7 App pointed at the live portal | Done | 6f71910 on `main` |

**Verified end to end on 6 Nov 2026:** a release installer (built from 6f71910's source) was
installed on the test PC and activated online with a real licence created in the live portal's
admin screen. That proves: production key matches, live address works, certificate format matches.

## 4. How licensing works (short)

1. Owner creates a licence in the portal admin (customer, domains, number of PCs); gets a key
   `OMNI-XXXX-XXXX-XXXX-XXXX` and emails it to the customer.
2. In OmniRAG setup the customer enters the key. The app sends key + PC id (hash of Windows
   MachineGuid) to `POST /api/v1/activate`; the portal checks the PC limit and answers with a
   certificate signed with the private key.
3. The app verifies it with the public key and stores `<data>\licence\activation.cert`. It never
   contacts the portal again. Offline PCs use a request file + the portal's `/offline` page.
4. Only the owner frees a PC slot (admin "Release"). The same PC re-activating is re-issued
   without using a new slot. Contract: portal repo `docs/ACTIVATION_CONTRACT.md` (must stay in
   step with `backend/app/licence.py` and `licensing.py`).

Channels: **test** builds trust the dev key; **release** builds trust only the production key
(refuse to build without one). Running from source trusts both. `OMNI_PORTAL_URL` overrides the
portal address (e.g. `http://127.0.0.1:9100` for the local dev portal).

## 5. Build and release (Windows)

```bash
backend/.venv/Scripts/python -m pytest backend          # 147 tests
backend/.venv/Scripts/python backend/packaging/build_backend.py --channel release --domains domain-packs --out E:/OmniRAG-build
backend/.venv/Scripts/python desktop/build_desktop.py --out E:/OmniRAG-build
```

The backend step takes minutes, packing the installer (895 MB) another ~8. Run builds as tracked
background tasks (a stray `&` once started two makensis processes). The `.sha256` next to the
installer can be stale; compute your own. GitHub pre-release `v1.0.0-test` still holds the old
**test-channel** installer (dev key). **No release-channel installer has been published**, and none
should reach customers until code signing is done.

## 6. Open items, in suggested order

1. **Code signing** (owner + team decide; options and costs are in the team document). Windows
   Smart App Control blocks unsigned native code on customer PCs. Blocker for selling.
2. **EULA text** and the **IEEE papers' distribution rights** (can the papers be shipped to customers?).
3. **Custom domain for the portal** (optional). The portal address is baked into every installed
   app, so decide before customers install. Changing it later means a rebuild.
4. Tests still needing hardware: real microphone (voice dictation), 8 GB laptop timing (sets the
   official minimum RAM: 8 GB or 16 GB).
5. Owner decisions in `docs/decision.md`: medium tier now that Ministral 3B (low) beats Qwen 7B;
   one user vs several per PC; Windows only or macOS; what the payment includes; fine-tuned model
   (only training data exists); "General Assistant"/"Math Tutor" demo modes (not built).
6. Portal operations: add Supabase custom SMTP when sign-up emails matter; Supabase free tier
   pauses after about a week idle (open the dashboard now and then or go Pro); back up the three
   production secrets in two places.
7. Rejected models (~14 GB) are still in the test PC's Ollama; ask before deleting.

## 7. Working agreements and lessons

- **Ask before committing or pushing** (the owner approves each; commit messages go in a file and
  `git commit -F`, ending with the attribution line the session gives). Owner likes: side-by-side
  tables, plain language, PDF reports, decisions recorded in `docs/decision.md`.
- Never put a production key in any repo or in the app. The private key can't be recovered from the
  portal; if lost, a new key id is needed (`2026-2`) and a rebuilt app that trusts both.
- Cloudflare Pages: a Git-connected project can't be switched to direct upload and back. A one-off
  "Unknown internal error" on publishing the Function happened; the real cause was a wrong
  `SIGNING_KEY` secret value, and the portal now names a missing or malformed secret on `/api/config`.
  `npx wrangler login` needs the **device flow** (`--device --browser=false`) if the browser link
  gives a CSRF error. Vercel's free Hobby plan forbids commercial use, so it was not chosen.
- Files written with a BOM or LF/CRLF mix cause noise; edit with tools that keep each file's
  line endings (the repo files are CRLF on this PC).
- Windows: unload Ollama models before `npm run build` on low-RAM PCs; keep big build output on E:.

## 8. Alternate build: small installer, NVIDIA files only where needed (branch `phase8-gpu-download`, 11 Nov 2026)

The original build (896 MB installer, `E:\OmniRAG-build`) is unchanged and still the default (`--gpu-packs bundled`).
The alternate build (`--gpu-packs download`) leaves CUDA and Vulkan out of the installer (103 MiB, about 0.4 GB installed):
the installer makes `<install>\ollama\lib\ollama\cuda_v12` a junction to `C:\ProgramData\OmniRAG\gpu\cuda_v12`
(`desktop/src-tauri/windows/hooks-gpu.nsh`); the app downloads the 934 MB pack only on PCs with an NVIDIA card
of 4 GB or more and a CUDA 12+ driver (`backend/app/gpu.py`, `GET/POST/DELETE /gpu`, Models screen card). The pack's size and
SHA-256 are pinned in `<install>\ollama\gpu-pack.json` (built by `desktop/make_gpu_packs.py`). Source: `OMNI_GPU_PACK_URL` or
`<data>\gpu\source.txt` (https address or folder). Build output `E:\OmniRAG-build-gpu` (installer, `gpu-packs\cuda_v12.zip`, `nvidia-test-kit`).

Tested: 19 new backend tests (166 total pass), screens lint and tests pass, the installer compiles with the GPU hooks.

**NVIDIA PC test, 16 Nov 2026** (RTX 3050 Laptop, 4 GB, driver 592.27 reporting CUDA 13.1; `docs/gpu-test/TEST_ALTERNATE_BUILD.md`).
Passed: junction created by the installer (installed size 383 MB); `library=cpu` before the pack; pack download and install
(14 files + `installed.json`); **after a restart `library=CUDA ... libdirs=ollama,cuda_v12` through the junction, 2760 MiB in use per
`nvidia-smi`**; an emptied DLL falls back to `library=cpu` without a crash; the Install again and Remove buttons work; uninstall with
the data box ticked removes `Program Files\OmniRAG` and `ProgramData\OmniRAG`.
A second run the same day (owner-reported) passed the update over an install and the uninstall with the data box unticked
with the pack present (tests 1-3 of the follow-up), and the tampered-zip checksum rejection. Test 4, speed: the same question was
about 30 s faster with the GPU files installed (a 4 GB card can't hold the 3.3 GB model plus context, so part of the model stays
on the CPU; cards of 6 GB or more should gain more). The first attempt showed no gain because OmniRAG hadn't been restarted.
Note: Task Manager's default GPU graph hides compute work; use its Cuda view or `nvidia-smi`.
On the AMD test PC (no NVIDIA) the small installer installed over the release build as an update: junction present, GPU folder empty,
licence kept, 383 MB installed. **Not yet confirmed by eye:** that Models shows no Graphics card box on that PC.
**Before release:** permanent hosting for the 934 MB pack, then set the default `OMNI_GPU_PACK_URL` (today only `source.txt` or the
environment variable work, so customers can't download it yet). Whisper stays on the CPU. Ollama also ignores
`OLLAMA_LIBRARY_PATH`, which is why a junction is used (see `docs/gpu-test/README.md`).
