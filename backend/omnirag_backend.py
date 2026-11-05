"""Entry point of the packaged backend (omnirag-backend.exe, built with PyInstaller).

The desktop app starts it as:  omnirag-backend.exe --port <free port>
and passes OMNI_OLLAMA_HOST for the bundled Ollama. Everything else has packaged defaults
(config.py): data in C:\\ProgramData\\OmniRAG, screens and shipped domain packs next to the exe.

Development keeps using backend/run.py.
"""

import argparse
import multiprocessing
import os
import sys


def _log_to_file():
    """A windowed exe has no console (stdout/stderr are None); send the log to a file instead."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    from app.config import data_dir
    logs = data_dir() / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    stream = open(logs / "backend.log", "a", encoding="utf-8", buffering=1)  # noqa: SIM115 - kept open for the process
    sys.stdout = sys.stdout or stream
    sys.stderr = sys.stderr or stream


def main():
    multiprocessing.freeze_support()
    _log_to_file()
    parser = argparse.ArgumentParser(description="OmniRAG local backend")
    parser.add_argument("--port", type=int, default=int(os.environ.get("OMNI_PORT", "8000")))
    args = parser.parse_args()

    import uvicorn
    from app.main import create_app

    # 127.0.0.1 only: never reachable from other machines.
    uvicorn.run(create_app(), host="127.0.0.1", port=args.port, log_level="info")


if __name__ == "__main__":
    main()
