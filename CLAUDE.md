# OmniFront: notes for Claude

Read this first. It carries the project's context between PCs and sessions. Then read
`docs/PROGRESS.md` (6 Nov 2026: what is done, where everything lives, open items, lessons).
On a new PC also read `docs/HANDOVER.md` (setup, build, what isn't in git); the licence portal
is briefed in `docs/licence_portal_brief.md`.

## What this is

**Name:** customers see **OmniRAG** (screens, messages, installer, folder and exe names). OmniFront
is only the internal/repo name; code identifiers, `OMNI_*` settings and storage keys keep it.

An offline RAG assistant sold to clients for a one-time payment. Everything runs on the
**client's own PC**: React frontend + local FastAPI backend + Ollama. The client picks a model
tier (low / medium / high) and the app recommends one from their hardware. First corpus: 73
IEEE COSMIC 2025 papers; clients can add their own documents. Nothing leaves the PC except
one-time model downloads.

Docs (claude.ai, same account):
- Technical roadmap: https://claude.ai/artifact/KdkknQ1BSV9MdjoG3XEjUc
- Owner guide (plain language): https://claude.ai/artifact/HY1gv91qpeSyo5asD98FqW

## Status (3 Nov 2026)

Phases 0-5 done and merged into `main` (pull request #1, merge commit d029af3). No mock code
left in the frontend.

| Phase | Commit |
|---|---|
| 1 Auth (argon2, bearer tokens, login rate limit) | 319f99b |
| 2 Streaming RAG chat + saved chats | 18cba63 |
| 3 Document upload + per-user index | c179626 |
| 4 Real models: hardware check, Ollama downloads | 2de1719 |
| Voice dictation (local Whisper) | 9eaa7b2 |

**Phase 6, testing: in progress.** Test PC: Windows 11, 63 GB RAM, CPU only (AMD Radeon
integrated graphics), Python 3.14, Node 26, Ollama 0.40. Data files are in place:
`backend/data/rag_index.sqlite` and `D:\Sahim\ieee_project\eval\questions_v1.json`.

Done (3 Nov 2026):
1. Test PC set up; all Ollama models downloaded; Whisper model pre-downloaded.
2. Eval of every tier plus low-tier candidates. Results: `docs/model_evaluation_2026-11-03.pdf`;
   decisions: `docs/decision.md`. Scores (20 questions, open mode): Qwen 14B 18/20 (50 s/answer),
   Qwen 7B 16/20 (23 s), **Ministral 3 3B 18/20 (18 s, 3.3 GB), now the low tier**, Phi-4-mini
   17/20 (15 s, 3.7 GB, the tested fallback), Qwen 3B 2-7/20 (dropped: non-commercial licence,
   citation-only answers). 3-bit and compressed-memory builds were tried and rejected.
3. The colleagues' original "17/20" was "selected" mode (papers pre-picked). Their open-mode score
   was 16/20, which the app reproduces exactly; compare future runs with 16/20. Code, index and
   questions are identical to `ieee_project`.

4. Hands-on checklist run 5 Nov 2026 on a fresh clone at `E:\OmniFront-fresh` (D: has only
   ~2 GB free): 8 of 10 sections pass; results in `docs/phase6_results.md`. Fixed during testing:
   Stop button, scrolling during an answer, backend generating on after the browser left
   (Starlette 1.10/Uvicorn 0.54 don't signal disconnects; `chats.py` now polls
   `request.is_disconnected()`), only the model that is writing is protected from delete; copy
   buttons added.

Still to do for Phase 6 (needs hardware): voice with a real microphone; timing on an 8 GB laptop
(settles the minimum RAM). Both can be done with the Phase 7 installer.

**Phase 7, installer: in progress**; 7.1-7.5 merged into `main` (6 Nov 2026); plan in `docs/phase7_plan.md`.
7.1 (self-contained app), 7.2 (domain packs), 7.3 (first-run setup) 7.4 (licence check) and 7.5 (packaged backend, bundled Ollama, Tauri app, NSIS installer) done;
7.6 merged into `main` (25ed60a: permissions, uninstaller, notices; code signing awaits a team
decision). 7.7 done: the licence portal is **live** at https://omnirag-portal.pages.dev (private repo
https://github.com/omnirag/omnirag-portal; Supabase + Cloudflare Pages), the app trusts its
production key and defaults to that address (6f71910), and a release installer was installed and
activated with a real licence. The portal's `docs/ACTIVATION_CONTRACT.md` must stay in step with
`backend/app/licence.py`. No release installer is published; code signing comes first. Decided: **Tauri** desktop shell. Planned: self-contained app
(backend serves the built frontend, data in ProgramData\OmniRAG shared by all users), bundled Ollama 0.13.1+ on a private port,
PyInstaller backend, first-run setup (activation key, domain, model with hardware recommendation;
more can be added later), signed licence keys managed from a separate licence portal (seat
limits per licence), code-signed installer. Code signing is required: Smart App Control blocks
unsigned native code.

Open owner decisions (details in `docs/decision.md`):
- Official minimum RAM: 8 GB or 16 GB (OmniFront uses ~4.2-4.6 GB on the low tier).
- Medium tier: Ministral 3 3B (low) now outscores Qwen 7B (medium).
- One user per PC or several (active model is currently one setting per PC).
- Windows only or macOS too; what the one-time payment includes.
- Fine-tuned model: the colleagues only prepared training data (no trained model or GGUF exists).
- The colleagues' demo had "General Assistant" and "Math Tutor" modes; not in OmniFront.

## Layout

- `src/`: React 19 + Vite 8 + Tailwind 4. `src/api/client.js` is the only place that talks to the
  backend (`VITE_API_URL`, default http://127.0.0.1:8000).
- `backend/app/`: FastAPI. `main.py` (`create_app` factory, test doubles injected via kwargs),
  `auth`, `chats` (SSE `/chat`), `documents` + `indexer`, `models` + `catalog` + `device`,
  `domains` (domain packs: `<data>/domains/<id>/domain.json` + index; the catalog is domains ×
  the shared tiers; API `modelId` = domain id, e.g. `ieee`),
  `setup` (first-run status/finish), `speech` (faster-whisper), `ollama.py` (local-only client).
- `backend/rag/`: retrieval modules copied unchanged from `ieee_project/scripts` (commit dec5798);
  only imports made package-relative. Settings: top 6, max 3 per paper, hybrid search, abstracts,
  temperature 0, num_ctx 8192, seed 42.
- `backend/data/` (gitignored): `omnifront.db`, `rag_index.sqlite` (copy from
  `ieee_project/data/rag/index/`), `uploads/`, `user_indexes/`, `whisper/`. `OMNI_DATA_DIR`
  moves all of it (the installed app will use `C:\ProgramData\OmniRAG`); each path also has
  its own `OMNI_*` variable. `backend/app/frontend.py` serves `dist/` when `OMNI_FRONTEND_DIR`
  is set (API routes always win).

## Commands (Windows)

```bash
python -m venv backend/.venv
backend/.venv/Scripts/python -m pip install -r backend/requirements.txt
npm install
OMNI_DEV_SKIP_LICENCE=1 backend/.venv/Scripts/python backend/run.py   # backend on 127.0.0.1:8000, no licence needed (source only)
npm run dev                                       # frontend on localhost:5173
backend/.venv/Scripts/python -m pytest backend   # 147 tests
npm test                                          # 17 tests
npm run lint && npm run build

# Run like the installed app: backend serves dist/, all data in one folder (Phase 7.1)
OMNI_DATA_DIR=E:/some/folder OMNI_FRONTEND_DIR=dist backend/.venv/Scripts/python backend/run.py --port 8123

# Packaged backend (Phase 7.5): build output on E: because D: is nearly full
backend/.venv/Scripts/python -m pip install -r backend/requirements-build.txt
backend/.venv/Scripts/python backend/packaging/build_backend.py --channel test --domains domain-packs --out E:/OmniRAG-build
backend/.venv/Scripts/python desktop/build_desktop.py --out E:/OmniRAG-build   # installer (needs Rust + VS Build Tools, Ollama unzipped in <out>/ollama)

# Licence testing: the app now defaults to the live portal (https://omnirag-portal.pages.dev, key 2026-1);
# for the dev portal set OMNI_PORTAL_URL=http://127.0.0.1:9100 and run from source or a test build.
# Dev portal on :9100 (sample keys: `dev_portal.py list`; private dev key and
# licence/activation records live outside the repo in D:\Sahim\omnirag-dev-keys)
backend/.venv/Scripts/python backend/tools/dev_portal.py serve
backend/.venv/Scripts/python backend/tools/dev_portal.py sign-request <request.json> <activation.lic>

# Eval (needs Ollama + the model; ~5-20 min per model)
backend/.venv/Scripts/python backend/eval/run_eval.py ministral-3:3b qwen2.5:7b-instruct
backend/.venv/Scripts/python backend/eval/live_dashboard.py <run_eval console log>  # http://127.0.0.1:8765
backend/.venv/Scripts/python backend/eval/make_report.py   # PDF report via Edge
```

Ollama models: `ministral-3:3b` (low, needs Ollama 0.13.1+), `qwen2.5:7b-instruct` (medium),
`qwen2.5:14b-instruct` (high), `nomic-embed-text` (must match the index: 768 dims). The app
downloads them from the Models screen. Catalog names must match Ollama's tag exactly (a bare
name like `phi4-mini` is listed as `phi4-mini:latest`).

## Conventions and gotchas

- **Licence:** the backend requires a valid activation certificate (`backend/app/licence.py`)
  unless `OMNI_DEV_SKIP_LICENCE=1`, which only works when running from source (tests set it in
  `backend/tests/conftest.py`). Never put a production signing key in the repo; the app only holds
  public keys (`PRODUCTION_KEYS`, filled once the portal exists).
- Every backend error is `{"error": "<user-safe message>"}`; the frontend toasts it.
- Backend binds to 127.0.0.1 only, with TrustedHost + CORS. Keep it local-only.
- Licences must allow commercial sale: pypdf (not PyMuPDF/AGPL), faster-whisper (MIT),
  models too (Qwen 2.5 3B is non-commercial; check `ollama show <model> --license`).
- Windows Smart App Control blocks unsigned native code (it blocked `ctranslate2`'s DLL on the
  test PC until it was turned off): "An Application Control policy has blocked this file".
  Customers' PCs will do the same, hence code signing in Phase 7.
- Streaming answers: the server isn't told when the browser leaves, so `chats.py` checks
  `request.is_disconnected()` itself. Keep that check if the chat stream is changed.
- Small models drift from the answer format. `rag_answer` (copied, unchanged) only treats a reply
  as a refusal when it *starts* with `INSUFFICIENT_EVIDENCE`; `RagEngine.check` also accepts an
  uncited reply whose last line gives the code. Read eval answers, not just scores.
- `av` is pinned to 15.1: av 16+ breaks faster-whisper 1.2.1's audio decoding.
- Never fire toasts inside React state updaters (strict mode runs them twice); use refs.
- On low-RAM PCs, unload Ollama models before `npm run build`:
  `POST /api/generate {"model": "...", "keep_alive": 0}`.
- PowerShell `Set-Content` adds a BOM; write files with other tools. Commit messages go in a
  file and use `git commit -F`.
- Ask before committing or pushing; each phase was committed only after approval.
- Test accounts use `@omnifront.test` emails.
