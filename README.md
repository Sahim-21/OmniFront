<p align="center"><img src="docs/images/banner.svg" width="480" alt="OmniFront answers questions from your documents and cites its sources, fully offline"></p>

# OmniFront

OmniFront is a desktop assistant that answers questions from your own documents and shows where each answer came from. The language model, search index, chats and files all stay on your PC. Customers see it under the name **OmniRAG**.

It goes online only to download models and to activate a licence once.

## What it does

- **Cites its sources.** Answers point to the passages they came from, and the app checks that every citation refers to a passage it really retrieved.
- **Says when it doesn't know.** If the documents don't hold enough evidence, it says so instead of guessing.
- **Reads your documents.** Each user gets a separate search index for the files they upload.
- **Fits your PC.** It checks your memory and graphics card, then recommends one of three model sizes.
- **Takes dictation.** Speech is turned into text locally with Whisper.

## How it works

```mermaid
flowchart LR
    D[Documents] --> C[Split by section]
    C --> I[(Local index)]
    Q[Question] --> S[Keyword + embedding search]
    I --> S
    S --> M[Local model in Ollama]
    M --> V[Citation check]
    V --> A[Answer with sources]
```

Embedding search finds passages with a similar meaning but can miss exact names and numbers. BM25 keyword search is strong at those, so OmniFront runs both and merges the two rankings with Reciprocal Rank Fusion. The code is in [`backend/rag`](backend/rag).

## Test results

We ran each model on the same 20 questions about 73 IEEE COSMIC 2025 papers. The search had to find the right paper by itself. Three more questions had no answer in the papers, so the right response was to decline.

| Model | Correct | Declined correctly | Typical time per answer | Memory |
|---|---|---|---|---|
| **Ministral 3 3B** (chosen for the small tier) | **18/20** | **3/3** | 18 s | 3.3 GB |
| Phi-4-mini | 17/20 | 3/3 | 15 s | 3.7 GB |
| Llama 3.2 3B | 14/20 | 2/3 | 13 s | 3.1 GB |
| Granite 3.3 2B | 6/20 | 3/3 | 19 s | 2.4 GB |
| Qwen 2.5 3B | 2 to 7/20 | 3/3 | 6 s | 2.4 GB |

These are small tests on one PC without a dedicated graphics card, so treat them as a guide. The reasoning is in the [decision log](docs/decision.md), and every saved answer is in [`docs/eval`](docs/eval).

## Run it from source

You need Windows, Python 3.12 or newer, Node 22 or newer, and [Ollama](https://ollama.com). These commands are for PowerShell.

1. Install the dependencies and models:

   ```powershell
   git clone https://github.com/Sahim-21/OmniFront
   cd OmniFront
   python -m venv backend/.venv
   backend/.venv/Scripts/python -m pip install -r backend/requirements.txt
   npm install
   ollama pull ministral-3:3b
   ollama pull nomic-embed-text
   ```

2. Start the backend. The first setting skips licence activation, which works only when running from source. The second loads the sample IEEE papers.

   ```powershell
   $env:OMNI_DEV_SKIP_LICENCE = "1"
   $env:OMNI_BUNDLED_DOMAINS_DIR = "domain-packs"
   backend/.venv/Scripts/python backend/run.py
   ```

3. In a second terminal, start the app and open http://localhost:5173:

   ```powershell
   npm run dev
   ```

Run the tests with:

```powershell
backend/.venv/Scripts/python -m pytest backend
npm test
```

To build the Windows installer, follow the [handover guide](docs/HANDOVER.md).

## Where things are

| Folder | Contents |
|---|---|
| [`src`](src) | React interface |
| [`backend/app`](backend/app) | FastAPI server: accounts, chats, documents, models, speech, licensing |
| [`backend/rag`](backend/rag) | Chunking, embeddings, search and answer checking |
| [`backend/eval`](backend/eval) | Scripts that run the model tests |
| [`desktop`](desktop) | Tauri desktop app and installer build |
| [`docs`](docs) | Decisions, test results and progress |

## Status

The app, installer and licence activation work. Still to do before a public release: code signing, testing voice with a real microphone, and timing on an 8 GB laptop. See the [progress notes](docs/PROGRESS.md).

OmniFront is built by a team of eight.
