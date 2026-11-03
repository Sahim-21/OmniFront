"""Backend settings, read from environment variables with local-first defaults."""

import os
from dataclasses import dataclass, field
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _list(name, default):
    raw = os.environ.get(name)
    if not raw:
        return list(default)
    return [item.strip() for item in raw.split(",") if item.strip()]


@dataclass
class Settings:
    db_path: Path = field(
        default_factory=lambda: Path(os.environ.get("OMNI_DB_PATH", BACKEND_DIR / "data" / "omnifront.db"))
    )
    # Origins allowed to call the API from a browser (the Vite dev server by default).
    allowed_origins: list = field(
        default_factory=lambda: _list(
            "OMNI_ALLOWED_ORIGINS", ["http://localhost:5173", "http://127.0.0.1:5173"]
        )
    )
    # Host headers accepted. Rejecting others blocks DNS-rebinding pages.
    allowed_hosts: list = field(default_factory=lambda: _list("OMNI_ALLOWED_HOSTS", ["127.0.0.1", "localhost"]))
    session_days: int = int(os.environ.get("OMNI_SESSION_DAYS", "30"))
    # Local Ollama server; the backend refuses any other host.
    ollama_host: str = os.environ.get("OMNI_OLLAMA_HOST", "http://127.0.0.1:11434")
    embed_model: str = os.environ.get("OMNI_EMBED_MODEL", "nomic-embed-text")
    # Where Ollama keeps downloaded models; used for the free disk space check.
    ollama_models_dir: Path = field(
        default_factory=lambda: Path(os.environ.get("OLLAMA_MODELS") or Path.home() / ".ollama" / "models")
    )
    # Paper index built by the IEEE RAG pipeline (not committed; copied in at install time).
    rag_index_path: Path = field(
        default_factory=lambda: Path(os.environ.get("OMNI_RAG_INDEX", BACKEND_DIR / "data" / "rag_index.sqlite"))
    )
    # Uploaded files and each user's own search index of them.
    uploads_dir: Path = field(
        default_factory=lambda: Path(os.environ.get("OMNI_UPLOADS_DIR", BACKEND_DIR / "data" / "uploads"))
    )
    user_index_dir: Path = field(
        default_factory=lambda: Path(os.environ.get("OMNI_USER_INDEX_DIR", BACKEND_DIR / "data" / "user_indexes"))
    )
    max_upload_mb: int = int(os.environ.get("OMNI_MAX_UPLOAD_MB", "25"))
    # Offline voice dictation: Whisper model name and where it is stored.
    whisper_model: str = os.environ.get("OMNI_WHISPER_MODEL", "base.en")
    whisper_dir: Path = field(
        default_factory=lambda: Path(os.environ.get("OMNI_WHISPER_DIR", BACKEND_DIR / "data" / "whisper"))
    )
    max_audio_mb: int = 10
    # Run indexing in the request instead of a background thread (tests).
    index_inline: bool = False
    # Failed logins allowed per email + client within the window before 429.
    login_max_failures: int = 5
    login_window_seconds: int = 15 * 60
