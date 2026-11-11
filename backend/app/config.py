"""Backend settings, read from environment variables with local-first defaults."""

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent


def install_dir() -> Path | None:
    """The packaged app's own folder (PyInstaller sets sys.frozen); None when running from source."""
    return Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else None


def data_dir() -> Path:
    """Folder for everything the app writes. The packaged app uses ProgramData (one folder shared
    by every user of the PC); development keeps backend/data."""
    if os.environ.get("OMNI_DATA_DIR"):
        return Path(os.environ["OMNI_DATA_DIR"])
    if install_dir():
        return Path(os.environ.get("PROGRAMDATA") or "C:/ProgramData") / "OmniRAG"
    return BACKEND_DIR / "data"


def _beside_app(env_name, folder):
    """A folder from its variable, else (packaged app only) the one next to the exe if it exists."""
    def pick():
        if os.environ.get(env_name):
            return Path(os.environ[env_name])
        here = install_dir()
        return here / folder if here and (here / folder).is_dir() else None
    return pick


def _path(env_name, *parts):
    """A path from its own variable if set, otherwise inside the data folder."""
    return lambda: Path(os.environ.get(env_name) or data_dir().joinpath(*parts))


def _ollama_lib():
    """Ollama's library folder inside the install (packaged app only): <install>/ollama/lib/ollama."""
    if os.environ.get("OMNI_OLLAMA_LIB_DIR"):
        return Path(os.environ["OMNI_OLLAMA_LIB_DIR"])
    here = install_dir()
    lib = here.parent / "ollama" / "lib" / "ollama" if here else None
    return lib if lib and lib.is_dir() else None


def _gpu_pin():
    """The GPU pack's fixed description (size, checksum) that the installer ships next to ollama.exe."""
    if os.environ.get("OMNI_GPU_PIN"):
        return Path(os.environ["OMNI_GPU_PIN"])
    lib = _ollama_lib()
    pin = lib.parent.parent / "gpu-pack.json" if lib else None
    return pin if pin and pin.is_file() else None


def _list(name, default):
    raw = os.environ.get(name)
    if not raw:
        return list(default)
    return [item.strip() for item in raw.split(",") if item.strip()]


@dataclass
class Settings:
    db_path: Path = field(
        default_factory=_path("OMNI_DB_PATH", "omnifront.db")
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
        default_factory=_path("OMNI_RAG_INDEX", "rag_index.sqlite")
    )
    # Domain packs (see domains.py): downloaded ones in the data folder, plus any shipped with the
    # installer (read-only, in the install folder). The paper index above is the IEEE fallback.
    domains_dir: Path = field(default_factory=_path("OMNI_DOMAINS_DIR", "domains"))
    bundled_domains_dir: Path | None = field(default_factory=_beside_app("OMNI_BUNDLED_DOMAINS_DIR", "domains"))
    # Uploaded files and each user's own search index of them.
    uploads_dir: Path = field(
        default_factory=_path("OMNI_UPLOADS_DIR", "uploads")
    )
    user_index_dir: Path = field(
        default_factory=_path("OMNI_USER_INDEX_DIR", "user_indexes")
    )
    max_upload_mb: int = int(os.environ.get("OMNI_MAX_UPLOAD_MB", "25"))
    # Offline voice dictation: Whisper model name and where it is stored.
    whisper_model: str = os.environ.get("OMNI_WHISPER_MODEL", "base.en")
    whisper_dir: Path = field(
        default_factory=_path("OMNI_WHISPER_DIR", "whisper")
    )
    max_audio_mb: int = 10
    # Optional NVIDIA GPU support (gpu.py), used by the installer variant that doesn't bundle the
    # GPU files: where the downloaded files go (via a junction made by the installer), where to get
    # them from (an https address or a folder), and the pinned description of the pack.
    gpu_dir: Path = field(default_factory=_path("OMNI_GPU_DIR", "gpu"))
    gpu_pack_source: str = os.environ.get("OMNI_GPU_PACK_URL", "")
    ollama_lib_dir: Path | None = field(default_factory=_ollama_lib)
    gpu_pin_path: Path | None = field(default_factory=_gpu_pin)
    # Licence (licence.py): the activation certificate's folder, the licence portal, and whether a
    # licence is needed at all. Skipping it is only possible when running from source (development
    # and tests); the packaged app always requires one.
    licence_dir: Path = field(default_factory=_path("OMNI_LICENCE_DIR", "licence"))
    portal_url: str = os.environ.get("OMNI_PORTAL_URL", "https://omnirag-portal.pages.dev")   # live portal; OMNI_PORTAL_URL points at the dev portal
    licence_required: bool = field(
        default_factory=lambda: not (os.environ.get("OMNI_DEV_SKIP_LICENCE") == "1" and not getattr(sys, "frozen", False))
    )
    # Built screens (`npm run build` output). When set, the backend serves them itself, so the
    # installed app needs no separate web server. Unset in development (Vite serves them).
    frontend_dir: Path | None = field(default_factory=_beside_app("OMNI_FRONTEND_DIR", "frontend"))
    # Run indexing in the request instead of a background thread (tests).
    index_inline: bool = False
    # Failed logins allowed per email + client within the window before 429.
    login_max_failures: int = 5
    login_window_seconds: int = 15 * 60
