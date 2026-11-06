"""First-run setup: whether this install has been set up, and finishing it.

The setup screens create the first account early, so every step after it (choosing a domain and a
model, downloading) uses the normal logged-in endpoints. Only the status check is public: the
screens need it before anyone can log in, and it reveals nothing beyond "set up yet or not".

An install counts as set up once setup has been finished here, or if a model is already active
(installs from before the setup screens existed).
"""

import sqlite3

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from .auth import current_user, get_db
from .errors import ApiError
from .licensing import is_licensed, require_domain
from .models import OLLAMA_DOWN, read_active, tagged, write_active
from .ollama import OllamaUnavailable

router = APIRouter()

SETUP_DONE_KEY = "setup_done"


def is_set_up(db: sqlite3.Connection, db_path) -> bool:
    row = db.execute("SELECT value FROM app_settings WHERE key = ?", (SETUP_DONE_KEY,)).fetchone()
    return bool(row and row["value"] == "1") or read_active(db_path) is not None


@router.get("/setup/status")
def setup_status(request: Request, db: sqlite3.Connection = Depends(get_db)):
    has_users = db.execute("SELECT 1 FROM users LIMIT 1").fetchone() is not None
    state = request.app.state
    return {"setupDone": is_set_up(db, state.settings.db_path), "hasUsers": has_users, "licensed": is_licensed(state)}


class FinishBody(BaseModel):
    domainId: str
    tier: str


@router.post("/setup/finish")
async def finish_setup(body: FinishBody, request: Request, user=Depends(current_user),
                       db: sqlite3.Connection = Depends(get_db)):
    """Makes the chosen domain and tier active and marks the install as set up."""
    state = request.app.state
    domain = state.catalog.domain(body.domainId)
    if domain is None:
        raise ApiError(404, "Unknown domain.")
    require_domain(state, domain)
    if not domain.installed:
        raise ApiError(409, f"{domain.name} isn't installed on this PC yet.")
    model = state.catalog.resolve(body.domainId, body.tier)
    if model is None:
        raise ApiError(404, "Unknown model version.")
    try:
        installed = await state.ollama.installed_models()
    except OllamaUnavailable:
        raise ApiError(503, OLLAMA_DOWN)
    if model not in installed:
        raise ApiError(409, "Download the model first, then finish setup.")
    if tagged(state.settings.embed_model) not in installed:
        raise ApiError(409, "Download the search model first (Try again on the Install step), then finish setup.")

    write_active(state.settings.db_path, f"{body.domainId}:{body.tier}")
    db.execute(
        "INSERT INTO app_settings (key, value) VALUES (?, '1') ON CONFLICT(key) DO UPDATE SET value = '1'",
        (SETUP_DONE_KEY,),
    )
    db.commit()
    return {"setupDone": True, "hasUsers": True, "licensed": True}
