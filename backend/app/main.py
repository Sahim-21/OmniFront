"""OmniFront local backend. Runs on the client's own PC and only listens on 127.0.0.1."""

import asyncio

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware

from . import auth, chats, documents, domains, gpu, licensing, models, setup, speech
from .catalog import Catalog
from .config import Settings
from .domains import load_domains
from .db import connect, init_db
from .device import nvidia_info, probe
from .errors import install_error_handlers
from .frontend import mount_frontend
from .indexer import Indexer
from .licence import LicenceState
from .ollama import OllamaClient
from .rag_engine import RagEngine


def _fail_interrupted_answers(db_path):
    """An answer still marked 'streaming' at startup was cut off when the backend stopped."""
    conn = connect(db_path)
    try:
        conn.execute(
            "UPDATE messages SET status = 'failed', warnings = ? WHERE status = 'streaming'",
            ('[{"type": "stopped", "detail": "the backend stopped while answering"}]',),
        )
        conn.commit()
    finally:
        conn.close()


def _resume_indexing(db_path, indexer):
    """Documents still 'indexing' at startup were cut off when the backend stopped: index them again."""
    conn = connect(db_path)
    try:
        ids = [r["id"] for r in conn.execute("SELECT id FROM documents WHERE status = 'indexing' ORDER BY created_at")]
    finally:
        conn.close()
    for doc_id in ids:
        indexer.submit(doc_id)


def reload_domains(app):
    """(Re)reads the domain packs; call again after a pack is installed or removed."""
    settings = app.state.settings
    app.state.domains = load_domains([settings.domains_dir, settings.bundled_domains_dir], settings.rag_index_path)
    app.state.catalog = Catalog(app.state.domains)


def create_app(settings: Settings | None = None, *, ollama=None, rag=None, device_probe=None, transcriber=None,
               licence=None, gpu_probe=None) -> FastAPI:
    settings = settings or Settings()
    init_db(settings.db_path)
    _fail_interrupted_answers(settings.db_path)

    app = FastAPI(title="OmniRAG backend", version="0.4.0")
    app.state.settings = settings
    app.state.login_limiter = auth.LoginLimiter(settings.login_max_failures, settings.login_window_seconds)
    app.state.ollama = ollama or OllamaClient(settings.ollama_host)
    app.state.rag = rag or RagEngine(settings)
    reload_domains(app)
    app.state.licence = licence or LicenceState(settings.licence_dir)
    # One answer at a time: a laptop running one local model can't usefully do more.
    app.state.generation_lock = asyncio.Lock()
    app.state.generating_model = None   # Ollama name of the model writing that answer, if any
    app.state.indexer = Indexer(settings, app.state.rag)
    _resume_indexing(settings.db_path, app.state.indexer)
    app.state.device_probe = device_probe or (lambda: probe(settings.ollama_models_dir))
    app.state.downloads = models.Downloads(app.state.ollama, settings.db_path)
    app.state.gpu = gpu.GpuManager(settings)
    app.state.gpu_probe = gpu_probe or nvidia_info
    app.state.transcriber = transcriber or speech.Transcriber(settings.whisper_model, settings.whisper_dir, "140 MB")

    install_error_handlers(app)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)
    # Bearer tokens, not cookies, so no credentials mode is needed.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.get("/health")
    def health():
        return {"status": "ok"}

    app.include_router(auth.router)
    app.include_router(chats.router)
    app.include_router(documents.router)
    app.include_router(domains.router)
    app.include_router(models.router)
    app.include_router(gpu.router)
    app.include_router(speech.router)
    app.include_router(setup.router)
    app.include_router(licensing.router)
    # Last, so every API route above takes priority over the screens' catch-all.
    if settings.frontend_dir:
        mount_frontend(app, settings.frontend_dir)
    return app
