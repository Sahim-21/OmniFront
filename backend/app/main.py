"""OmniFront local backend. Runs on the client's own PC and only listens on 127.0.0.1."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware

from . import auth
from .config import Settings
from .db import init_db
from .errors import install_error_handlers


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    init_db(settings.db_path)

    app = FastAPI(title="OmniFront backend", version="0.1.0")
    app.state.settings = settings
    app.state.login_limiter = auth.LoginLimiter(settings.login_max_failures, settings.login_window_seconds)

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
    return app
