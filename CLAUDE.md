# OmniFront: notes for Claude

Read this first. It carries the project's context between PCs and sessions.

## What this is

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

Next:
1. Hands-on checklist (not written yet): install, sign up, upload, ask, download/cancel a model,
   real microphone, internet off, backend/Ollama down, 401 mid-session.
2. Time Ministral 3 3B on a real 8 GB laptop with a browser open (settles the minimum RAM).
3. Then Phase 7: installer (Tauri/Electron + PyInstaller), offline licence key, bundled models,
   model licence notices, Ollama 0.13.1+ (needed by Ministral 3).

Open owner decisions (details in `docs/decision.md`):
- Official minimum RAM: 8 GB or 16 GB (OmniFront uses ~4.2-4.6 GB on the low tier).
- Medium tier: Ministral 3 3B (low) now outscores Qwen 7B (medium).
- Ministral sometimes ends a reply with `INSUFFICIENT_EVIDENCE` instead of starting with it; the
  app then shows the raw code. Possible fix in `rag_engine.py`.
- One user per PC or several (active model is currently one setting per PC).
- Windows only or macOS too; what the one-time payment includes.
- Fine-tuned model: the colleagues only prepared training data (no trained model or GGUF exists).
- The colleagues' demo had "General Assistant" and "Math Tutor" modes; not in OmniFront.

## Layout

- `src/`: React 19 + Vite 8 + Tailwind 4. `src/api/client.js` is the only place that talks to the
  backend (`VITE_API_URL`, default http://127.0.0.1:8000).
- `backend/app/`: FastAPI. `main.py` (`create_app` factory, test doubles injected via kwargs),
  `auth`, `chats` (SSE `/chat`), `documents` + `indexer`, `models` + `catalog` + `device`,
  `speech` (faster-whisper), `ollama.py` (local-only client).
- `backend/rag/`: retrieval modules copied unchanged from `ieee_project/scripts` (commit dec5798);
  only imports made package-relative. Settings: top 6, max 3 per paper, hybrid search, abstracts,
  temperature 0, num_ctx 8192, seed 42.
- `backend/data/` (gitignored): `omnifront.db`, `rag_index.sqlite` (copy from
  `ieee_project/data/rag/index/`), `uploads/`, `user_indexes/`, `whisper/`.

## Commands (Windows)

```bash
python -m venv backend/.venv
backend/.venv/Scripts/python -m pip install -r backend/requirements.txt
npm install
backend/.venv/Scripts/python backend/run.py      # backend on 127.0.0.1:8000
npm run dev                                       # frontend on localhost:5173
backend/.venv/Scripts/python -m pytest backend   # 84 tests
npm test                                          # 13 tests
npm run lint && npm run build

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

- Every backend error is `{"error": "<user-safe message>"}`; the frontend toasts it.
- Backend binds to 127.0.0.1 only, with TrustedHost + CORS. Keep it local-only.
- Licences must allow commercial sale: pypdf (not PyMuPDF/AGPL), faster-whisper (MIT),
  models too (Qwen 2.5 3B is non-commercial; check `ollama show <model> --license`).
- Windows Smart App Control (on the test PC) blocks `ctranslate2`'s DLL, so voice dictation can
  fail there with "An Application Control policy has blocked this file". Not an app bug.
- Small models drift from the answer format: the app only treats a reply as a refusal when it
  *starts* with `INSUFFICIENT_EVIDENCE`. Read eval answers, not just scores.
- `av` is pinned to 15.1: av 16+ breaks faster-whisper 1.2.1's audio decoding.
- Never fire toasts inside React state updaters (strict mode runs them twice); use refs.
- On low-RAM PCs, unload Ollama models before `npm run build`:
  `POST /api/generate {"model": "...", "keep_alive": 0}`.
- PowerShell `Set-Content` adds a BOM; write files with other tools. Commit messages go in a
  file and use `git commit -F`.
- Ask before committing or pushing; each phase was committed only after approval.
- Test accounts use `@omnifront.test` emails.
