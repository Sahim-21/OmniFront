"""Hardware check and model management: list, download (through Ollama), cancel, delete, activate.

Downloads run as background jobs inside the backend, so they keep going when the page is
refreshed or closed; the frontend polls GET /models for progress.
"""

import asyncio
import logging
from dataclasses import dataclass, field

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from . import catalog
from .auth import current_user
from .db import connect
from .errors import ApiError
from .ollama import OllamaError, OllamaUnavailable

log = logging.getLogger(__name__)
router = APIRouter()

OLLAMA_DOWN = "Ollama isn't running. Start Ollama and try again."
OFFLINE = "Couldn't reach the model download server. Check your internet connection and try again."
ACTIVE_KEY = "active_model"


def tagged(name):
    """Ollama lists 'nomic-embed-text' as 'nomic-embed-text:latest'."""
    return name if ":" in name else f"{name}:latest"


BUSY = "The model download server is busy right now. Please try again in a few minutes."
# Server-side hiccups worth retrying: Ollama's registry sometimes answers 5xx or times out.
TRANSIENT = ("503", "502", "504", "500 internal", "upstream", "service unavailable", "bad gateway",
             "timeout", "timed out", "connection reset", "eof")


def is_transient(message):
    low = message.lower()
    return any(s in low for s in TRANSIENT) and "no such host" not in low


def friendly_pull_error(message):
    low = message.lower()
    if any(s in low for s in ("503", "502", "504", "upstream", "service unavailable", "bad gateway")):
        return BUSY
    if any(s in low for s in ("dial tcp", "no such host", "lookup ", "timeout", "connection reset",
                              "connection refused", "network is unreachable", "tls", "eof")):
        return OFFLINE
    if "no space" in low or "not enough space" in low:
        return "There isn't enough disk space to finish the download. Free some space and try again."
    if "file does not exist" in low or "manifest unknown" in low:
        return "The download server doesn't have this model version."
    return f"The download stopped: {message[:160]}"


# ---- download jobs ---------------------------------------------------------------------------

@dataclass
class Job:
    expected: int                  # bytes we expect, from the catalog sizes
    status: str = "downloading"    # downloading | failed
    phase: str = "Starting"
    completed: int = 0
    total: int = 0
    error: str | None = None
    task: asyncio.Task | None = field(default=None, repr=False)

    @property
    def progress(self):
        total = max(self.total, self.expected)
        return round(min(99.9, 100 * self.completed / total), 1) if total else 0.0


class Downloads:
    retry_waits = (3, 10)      # seconds before the 2nd and 3rd attempt of a part (tests set 0)

    def __init__(self, ollama, db_path):
        self.ollama = ollama
        self.db_path = db_path
        self.jobs: dict[str, Job] = {}

    def start(self, key, pulls, expected_bytes, labels=None):
        """`labels` names parts in error messages, e.g. {"nomic-embed-text:latest": "the search model"}."""
        job = Job(expected=expected_bytes)
        self.jobs[key] = job
        job.task = asyncio.create_task(self._run(key, job, pulls, labels or {}))
        return job

    def cancel(self, key):
        job = self.jobs.pop(key, None)
        if job and job.task and not job.task.done():
            job.task.cancel()
        return job is not None

    async def _pull(self, job, name, finished):
        """One part, retried when the download server has a temporary problem. Returns its bytes."""
        attempts = len(self.retry_waits) + 1
        for attempt in range(1, attempts + 1):
            layers = {}
            try:
                async for event in self.ollama.pull(name):
                    status = event.get("status", "")
                    if event.get("digest") and event.get("total"):
                        layers[event["digest"]] = (event.get("completed") or 0, event["total"])
                        job.phase = "Downloading"
                    elif status.startswith("verifying"):
                        job.phase = "Verifying"
                    elif status.startswith("writing") or status.startswith("removing"):
                        job.phase = "Finishing"
                    job.completed = finished + sum(c for c, _ in layers.values())
                    job.total = finished + sum(t for _, t in layers.values())
                return sum(t for _, t in layers.values())
            except OllamaError as exc:
                if isinstance(exc, OllamaUnavailable) or attempt == attempts or not is_transient(str(exc)):
                    raise
                log.warning("pull of %s failed (attempt %d of %d), retrying: %s", name, attempt, attempts, exc)
                job.phase = f"Server busy, retrying ({attempt + 1} of {attempts})"
                await asyncio.sleep(self.retry_waits[attempt - 1])

    async def _run(self, key, job, pulls, labels):
        finished = 0       # bytes of the pulls already completed
        name = None
        try:
            for name in pulls:
                finished += await self._pull(job, name, finished)
        except asyncio.CancelledError:
            raise
        except OllamaUnavailable:
            self._fail(job, OLLAMA_DOWN)
            return
        except OllamaError as exc:
            log.warning("pull failed for %s (%s): %s", key, name, exc)
            reason = friendly_pull_error(str(exc))
            part = labels.get(name)
            self._fail(job, f"Couldn't download {part}. {reason}" if part else reason)
            return
        except Exception:
            log.exception("pull crashed for %s", key)
            self._fail(job, "The download stopped unexpectedly. Please try again.")
            return
        if self.jobs.get(key) is job:
            del self.jobs[key]
        # The first model downloaded becomes the active one, so the client can start chatting.
        if read_active(self.db_path) is None:
            write_active(self.db_path, key)

    @staticmethod
    def _fail(job, message):
        job.status, job.error, job.task = "failed", message, None


# ---- active model ----------------------------------------------------------------------------

def read_active(db_path):
    conn = connect(db_path)
    try:
        row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (ACTIVE_KEY,)).fetchone()
    finally:
        conn.close()
    return row["value"] if row and row["value"] else None


def write_active(db_path, key):
    conn = connect(db_path)
    try:
        conn.execute(
            "INSERT INTO app_settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (ACTIVE_KEY, key),
        )
        conn.commit()
    finally:
        conn.close()


# ---- response shapes -------------------------------------------------------------------------

def _size_label(gb):
    return f"{gb:g} GB" if gb >= 1 else f"{round(gb * 1000)} MB"


def device_summary(device):
    vram = (device.get("gpu") or {}).get("vramGB")
    tier = catalog.recommend(catalog.TIERS, device.get("ramGB"), vram)
    return {
        **device,
        "recommendedTier": tier,
        "minimumRamGB": catalog.MINIMUM_RAM_GB,
        "belowMinimum": tier is None,
    }


async def models_state(state):
    """The catalog with each version's download state, as the frontend shows it."""
    settings, downloads = state.settings, state.downloads
    try:
        installed = await state.ollama.installed_models()
        running = True
    except OllamaUnavailable:
        installed, running = set(), False

    device = await run_in_threadpool(state.device_probe)
    vram = (device.get("gpu") or {}).get("vramGB")

    active = read_active(settings.db_path)
    if active:
        model_id, _, tier = active.partition(":")
        if running and state.catalog.resolve(model_id, tier) not in installed:
            active = None          # removed outside OmniFront (e.g. `ollama rm`)

    models = []
    for model in state.catalog.models:
        versions = []
        for v in model.versions:
            key = f"{model.id}:{v.tier}"
            job = downloads.jobs.get(key)
            if job and job.status == "downloading":
                status = "downloading"
            elif active == key:
                status = "active"
            elif v.ollama_model in installed:
                status = "installed"
            else:
                status = "not-installed"
            versions.append({
                "tier": v.tier,
                "ollamaModel": v.ollama_model,
                "size": _size_label(v.size_gb),
                "sizeGB": v.size_gb,
                "minRam": v.min_ram,
                "minVram": v.gpu_vram,
                "speed": v.speed,
                "quality": v.quality,
                "fits": catalog.fits(v, device.get("ramGB"), vram),
                "status": status,
                "progress": job.progress if job and status == "downloading" else (100 if status in ("installed", "active") else 0),
                "phase": job.phase if job and status == "downloading" else None,
                "error": job.error if job and job.status == "failed" else None,
            })
        models.append({
            "id": model.id,
            "name": model.name,
            "description": model.description,
            "available": model.available,
            "recommendedTier": catalog.recommend(model.versions, device.get("ramGB"), vram) if model.available else None,
            "versions": versions,
        })

    embed = tagged(settings.embed_model)
    return {
        "ollamaRunning": running,
        "active": dict(zip(("modelId", "tier"), active.split(":", 1))) if active else None,
        "embedding": {"model": embed, "installed": embed in installed, "size": _size_label(catalog.EMBED_SIZE_GB)},
        "models": models,
    }


def _version_or_404(state, model_id, tier):
    model = state.catalog.get_model(model_id)
    if model is None:
        raise ApiError(404, "Unknown model.")
    if not model.available:
        raise ApiError(400, f"{model.name} is coming soon and can't be downloaded yet.")
    version = state.catalog.get_version(model_id, tier)
    if version is None:
        raise ApiError(404, "Unknown model version.")
    return model, version


async def _installed_or_503(state):
    try:
        return await state.ollama.installed_models()
    except OllamaUnavailable:
        raise ApiError(503, OLLAMA_DOWN)


# ---- endpoints -------------------------------------------------------------------------------

@router.get("/device")
async def get_device(request: Request, user=Depends(current_user)):
    device = await run_in_threadpool(request.app.state.device_probe)
    return {"device": device_summary(device)}


@router.get("/models")
async def list_models(request: Request, user=Depends(current_user)):
    return await models_state(request.app.state)


@router.post("/models/{model_id}/{tier}/download", status_code=202)
async def download(model_id: str, tier: str, request: Request, user=Depends(current_user)):
    state = request.app.state
    model, version = _version_or_404(state, model_id, tier)
    key = f"{model_id}:{tier}"
    label = f"{model.name} ({tier})"

    job = state.downloads.jobs.get(key)
    if job and job.status == "downloading":
        raise ApiError(409, f"{label} is already downloading.")

    installed = await _installed_or_503(state)
    pulls = [name for name in (version.ollama_model, tagged(state.settings.embed_model)) if name not in installed]
    if not pulls:
        raise ApiError(409, f"{label} is already downloaded.")

    sizes = {version.ollama_model: version.size_gb, tagged(state.settings.embed_model): catalog.EMBED_SIZE_GB}
    needed_gb = sum(sizes[name] for name in pulls)
    device = await run_in_threadpool(state.device_probe)
    free = device.get("diskFreeGB")
    if free is not None and free < needed_gb * 1.1 + 1:
        raise ApiError(507, f"Not enough disk space: {label} needs about {needed_gb:.1f} GB and {free:.1f} GB is free.")

    state.downloads.jobs.pop(key, None)       # forget an earlier failure
    state.downloads.start(key, pulls, int(needed_gb * catalog.GB),
                          labels={tagged(state.settings.embed_model): "the search model"})
    return await models_state(state)


@router.delete("/models/{model_id}/{tier}/download")
async def cancel_download(model_id: str, tier: str, request: Request, user=Depends(current_user)):
    """Stops a download, or clears the error of one that failed."""
    state = request.app.state
    _version_or_404(state, model_id, tier)
    if not state.downloads.cancel(f"{model_id}:{tier}"):
        raise ApiError(404, "That model isn't downloading.")
    return await models_state(state)


@router.delete("/models/{model_id}/{tier}")
async def delete_model(model_id: str, tier: str, request: Request, user=Depends(current_user)):
    state = request.app.state
    model, version = _version_or_404(state, model_id, tier)
    key = f"{model_id}:{tier}"
    job = state.downloads.jobs.get(key)
    if job and job.status == "downloading":
        raise ApiError(409, "Cancel the download first.")
    # Only the model writing the current answer is protected; any other one can go.
    if state.generation_lock.locked() and state.generating_model == version.ollama_model:
        raise ApiError(409, "This model is writing an answer. Wait for it to finish, then delete the model.")
    installed = await _installed_or_503(state)
    if version.ollama_model in installed:
        try:
            await state.ollama.delete(version.ollama_model)
        except OllamaUnavailable:
            raise ApiError(503, OLLAMA_DOWN)
        except OllamaError as exc:
            log.warning("delete failed for %s: %s", key, exc)
            raise ApiError(502, f"Couldn't delete {model.name} ({tier}). Please try again.")
    if read_active(state.settings.db_path) == key:
        write_active(state.settings.db_path, None)
    return await models_state(state)


class ActiveBody(BaseModel):
    modelId: str
    tier: str


@router.put("/models/active")
async def set_active(body: ActiveBody, request: Request, user=Depends(current_user)):
    state = request.app.state
    model, version = _version_or_404(state, body.modelId, body.tier)
    installed = await _installed_or_503(state)
    if version.ollama_model not in installed:
        raise ApiError(409, f"Download {model.name} ({body.tier}) before making it active.")
    write_active(state.settings.db_path, f"{body.modelId}:{body.tier}")
    return await models_state(state)
