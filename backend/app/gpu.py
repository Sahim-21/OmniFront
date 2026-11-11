"""Optional NVIDIA GPU support for the installer variant that does not bundle the GPU files.

The small installer ships Ollama without its CUDA library folder. The installer makes
`<install>\\ollama\\lib\\ollama\\cuda_v12` a folder junction pointing into the shared data folder
(`C:\\ProgramData\\OmniRAG\\gpu\\cuda_v12`), which every user can write. On a PC with a suitable
NVIDIA card this module downloads the pack into that folder, so Ollama finds it next time it starts.
Other PCs never download it.

What the pack is (size, checksum) is fixed at build time in `gpu-pack.json`, next to ollama.exe, so
a changed or tampered download is refused. Where the file comes from is a setting: an https address,
or a folder (used for testing and for PCs without internet): `OMNI_GPU_PACK_URL`, else the first
line of `<data>\\gpu\\source.txt`.

The full installer (GPU files inside) needs none of this: the status is then just "bundled".
"""

import asyncio
import hashlib
import json
import logging
import os
import re
import shutil
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import url2pathname

import httpx
from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool

from .auth import current_user
from .device import disk_free_gb
from .errors import ApiError
from .ollama import OllamaError

log = logging.getLogger(__name__)
router = APIRouter()

PACK = "cuda_v12"
DLL = "ggml-cuda.dll"
MIN_VRAM_GB = 4.0
MIN_CUDA = (12, 0)
CHUNK = 1024 * 1024
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


class GpuError(Exception):
    """The message is safe to show to the user."""


# ---- files and settings ----------------------------------------------------------------------

def _read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, TypeError):
        return None


def slot_path(settings):
    """Where Ollama looks for the pack: <install>/ollama/lib/ollama/cuda_v12 (a junction in the small installer)."""
    return settings.ollama_lib_dir / PACK if settings.ollama_lib_dir else None


def installed_path(settings):
    return settings.gpu_dir / "installed.json"


def _is_link(path):
    isjunction = getattr(os.path, "isjunction", lambda p: False)
    return isjunction(path) or Path(path).is_symlink()


def build_kind(settings):
    """'bundled' (GPU files inside the installer), 'slot' (small installer, pack can be downloaded),
    or None (nothing to manage: running from source, or no pack description)."""
    slot = slot_path(settings)
    if slot is None or not slot.is_dir():
        return None
    if (slot / DLL).is_file() and not _is_link(slot) and not installed_path(settings).exists():
        return "bundled"
    if settings.gpu_pin_path is None or _read_json(settings.gpu_pin_path) is None:
        return None
    return "slot"


@dataclass
class Source:
    kind: str                  # "http" | "folder"
    where: str | Path
    problem: str | None = None


def resolve_source(settings):
    raw = (settings.gpu_pack_source or "").strip()
    if not raw:
        try:
            raw = (settings.gpu_dir / "source.txt").read_text(encoding="utf-8-sig").splitlines()[0]
        except (OSError, IndexError):
            raw = ""
    raw = raw.strip().strip('"')
    if not raw:
        return None
    if re.match(r"(?i)^https?://", raw):
        url = urlparse(raw)
        problem = None
        if url.scheme.lower() == "http" and url.hostname not in LOCAL_HOSTS:
            problem = "The GPU download address must start with https://."
        return Source("http", raw.rstrip("/") + "/", problem)
    path = Path(url2pathname(urlparse(raw).path)) if raw.lower().startswith("file://") else Path(raw)
    if path.suffix.lower() == ".zip":
        path = path.parent
    return Source("folder", path, None if path.is_dir() else f"The GPU files folder wasn't found: {path}")


def sha256_file(path, on_progress=None):
    digest, done = hashlib.sha256(), 0
    with open(path, "rb") as handle:
        while chunk := handle.read(CHUNK):
            digest.update(chunk)
            done += len(chunk)
            if on_progress:
                on_progress(done)
    return digest.hexdigest()


def check_installed(settings, pin):
    """('none' | 'ok' | 'damaged' | 'needs-update', record) for the pack currently in the slot."""
    record = _read_json(installed_path(settings))
    if not record:
        return "none", None
    slot = slot_path(settings)
    for rel, size in (record.get("files") or {}).items():
        f = slot / rel
        if not f.is_file() or f.stat().st_size != size:
            return "damaged", record
    if record.get("sha256") != pin.get("sha256"):
        return "needs-update", record
    return "ok", record


def _install_zip(zip_path, settings, pin):
    """Unpacks the verified zip into the slot and records what was installed. Runs in a thread."""
    slot = slot_path(settings)
    tmp = settings.gpu_dir / ".install"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        root = tmp.resolve()
        with zipfile.ZipFile(zip_path) as archive:
            for info in archive.infolist():                       # refuse paths that escape the folder
                target = (tmp / info.filename).resolve()
                if target != root and root not in target.parents:
                    raise GpuError("The GPU file is damaged (unsafe path inside it). Please try again.")
            archive.extractall(tmp)
        files = {p.relative_to(tmp).as_posix(): p.stat().st_size for p in tmp.rglob("*") if p.is_file()}
        if DLL not in files:
            raise GpuError("The GPU file is incomplete (its main library is missing). Please try again.")
        slot.mkdir(parents=True, exist_ok=True)
        for child in list(slot.iterdir()):                       # empty the slot, never the slot itself
            if child.is_dir() and not _is_link(child):
                shutil.rmtree(child)
            else:
                child.unlink()
        for child in list(tmp.iterdir()):
            shutil.move(str(child), str(slot / child.name))
        record = {"pack": PACK, "ollama": pin.get("ollama"), "sha256": pin.get("sha256"), "files": files,
                  "installedAt": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        part = installed_path(settings).with_suffix(".tmp")
        part.write_text(json.dumps(record, indent=2), encoding="utf-8")
        os.replace(part, installed_path(settings))
    except PermissionError:
        raise GpuError("A GPU file is in use. Close OmniRAG, open it again and install before loading a model.") from None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _remove_pack(settings):
    slot = slot_path(settings)
    try:
        if slot and slot.is_dir():
            for child in list(slot.iterdir()):
                if child.is_dir() and not _is_link(child):
                    shutil.rmtree(child)
                else:
                    child.unlink()
        installed_path(settings).unlink(missing_ok=True)
    except PermissionError:
        raise GpuError("A GPU file is in use. Close OmniRAG, open it again and remove it before loading a model.") from None


# ---- the download job ------------------------------------------------------------------------

@dataclass
class Job:
    expected: int
    status: str = "downloading"        # downloading | failed
    phase: str = "Starting"
    completed: int = 0
    total: int = 0
    error: str | None = None
    task: asyncio.Task | None = field(default=None, repr=False)

    @property
    def progress(self):
        total = max(self.total, self.expected)
        return round(min(99.9, 100 * self.completed / total), 1) if total else 0.0


class GpuManager:
    retry_waits = (3, 10)              # seconds before the 2nd and 3rd attempt (tests set 0)

    def __init__(self, settings):
        self.settings = settings
        self.job: Job | None = None
        self.installed_now = False     # installed in this run: Ollama must be restarted to see it

    def start(self, pin, source):
        job = Job(expected=int(pin.get("bytes") or 0))
        self.job = job
        job.task = asyncio.create_task(self._run(job, pin, source))
        return job

    def cancel(self):
        job, self.job = self.job, None
        if job and job.task and not job.task.done():
            job.task.cancel()
        return job is not None

    async def _run(self, job, pin, source):
        part = None
        try:
            name = pin["file"]
            if source.kind == "http":
                part = self.settings.gpu_dir / ".download" / f"{name}.part"
                zip_path = await self._download(job, source.where + name, part, int(pin.get("bytes") or 0))
            else:
                zip_path = Path(source.where) / name
                if not zip_path.is_file():
                    raise GpuError(f"{name} isn't in the GPU files folder ({source.where}).")
            job.phase, job.completed, job.total = "Checking", 0, zip_path.stat().st_size
            progress = lambda done: setattr(job, "completed", done)       # noqa: E731
            digest = await run_in_threadpool(sha256_file, zip_path, progress)
            if digest != pin.get("sha256"):
                if part:
                    part.unlink(missing_ok=True)
                raise GpuError("The GPU file didn't match its checksum, so it was not installed. Please try again or ask for a new copy.")
            job.phase = "Installing"
            await run_in_threadpool(_install_zip, zip_path, self.settings, pin)
            if part:
                part.unlink(missing_ok=True)
            self.installed_now = True
            if self.job is job:
                self.job = None
        except asyncio.CancelledError:
            if part:
                part.unlink(missing_ok=True)
            raise
        except GpuError as exc:
            self._fail(job, str(exc))
        except Exception:
            log.exception("GPU pack install crashed")
            self._fail(job, "GPU support couldn't be installed. Please try again.")

    @staticmethod
    def _fail(job, message):
        job.status, job.error, job.task = "failed", message, None

    async def _download(self, job, url, part, expected):
        """Downloads to `part`, resuming a partial file and retrying when the server has a hiccup."""
        part.parent.mkdir(parents=True, exist_ok=True)
        attempts = len(self.retry_waits) + 1
        job.phase = "Downloading"
        for attempt in range(1, attempts + 1):
            offset = part.stat().st_size if part.exists() else 0
            headers = {"Range": f"bytes={offset}-"} if offset else {}
            try:
                timeout = httpx.Timeout(60.0, connect=10.0)
                async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
                    async with client.stream("GET", url, headers=headers) as resp:
                        if resp.status_code == 416:                      # nothing left to fetch, or bad range
                            part.unlink(missing_ok=True)
                            continue
                        if resp.status_code not in (200, 206):
                            raise GpuError(f"The download server answered {resp.status_code}. Please try again later.")
                        if resp.status_code == 200:
                            offset = 0                                   # server ignored the range: start over
                        length = int(resp.headers.get("content-length") or 0)
                        job.total = offset + length if length else expected
                        job.completed = offset
                        with open(part, "ab" if offset else "wb") as handle:
                            async for chunk in resp.aiter_bytes(CHUNK):
                                handle.write(chunk)
                                job.completed += len(chunk)
                return part
            except (httpx.HTTPError, OSError) as exc:
                if isinstance(exc, OSError) and not isinstance(exc, httpx.HTTPError):
                    raise GpuError("Couldn't save the GPU file. Check the disk space and try again.") from exc
                if attempt == attempts:
                    raise GpuError("Couldn't reach the download server. Check the internet connection and try again.") from exc
                log.warning("GPU download failed (attempt %d of %d): %s", attempt, attempts, exc)
                job.phase = f"Connection problem, retrying ({attempt + 1} of {attempts})"
                await asyncio.sleep(self.retry_waits[attempt - 1])
        raise GpuError("The download server didn't give the GPU file. Please try again later.")


# ---- the API ---------------------------------------------------------------------------------

def _cuda_tuple(text):
    try:
        major, minor = str(text).split(".")[:2]
        return int(major), int(minor)
    except ValueError:
        return None


async def _active(ollama):
    """True if a loaded model sits in graphics memory, False if loaded but not, None if nothing is loaded."""
    try:
        loaded = await ollama.loaded_models()
    except (OllamaError, AttributeError):
        return None
    if not loaded:
        return None
    return any((m.get("size_vram") or 0) > 0 for m in loaded)


def _mb(n):
    return round(int(n or 0) / 1_000_000)


async def gpu_state(state):
    """Everything the screen needs about GPU support, as one dictionary."""
    settings, manager = state.settings, state.gpu
    nvidia = await run_in_threadpool(state.gpu_probe)
    out = {"status": "unsupported", "pack": PACK, "nvidia": nvidia, "downloadMB": None, "progress": 0,
           "phase": None, "error": None, "restartNeeded": False, "active": None,
           "message": "This installation doesn't manage GPU support."}
    kind = build_kind(settings)
    if kind is None:
        return out
    if kind == "bundled":
        out.update(status="bundled", active=await _active(state.ollama),
                   message="GPU support is built into this installation." + (" Your NVIDIA card is used automatically." if nvidia else ""))
        return out

    pin = _read_json(settings.gpu_pin_path)
    out["downloadMB"] = _mb(pin.get("bytes"))
    job = manager.job
    if job:
        if job.status == "downloading":
            out.update(status="downloading", progress=job.progress, phase=job.phase,
                       message=f"{job.phase} the GPU files...")
        else:
            out.update(status="failed", error=job.error, message=job.error)
        return out
    if not nvidia:
        out.update(status="no-nvidia", message="No NVIDIA graphics card was found, so GPU support isn't needed. OmniRAG runs on the processor.")
        return out
    if nvidia["vramGB"] < MIN_VRAM_GB:
        out.update(status="too-small", message=f"Your NVIDIA card has {nvidia['vramGB']:g} GB of memory; GPU support needs at least {MIN_VRAM_GB:g} GB. OmniRAG runs on the processor.")
        return out
    cuda = _cuda_tuple(nvidia.get("cuda"))
    if cuda is not None and cuda < MIN_CUDA:
        out.update(status="driver-old", message=f"Your NVIDIA driver is too old for GPU support (it supports CUDA {nvidia['cuda']}; 12.0 is needed). Update the NVIDIA driver to use it.")
        return out

    state_name, _ = await run_in_threadpool(check_installed, settings, pin)
    if state_name == "ok":
        active = await _active(state.ollama)
        restart = manager.installed_now and active is not True
        message = "GPU support is installed." + (" Close and reopen OmniRAG to start using it." if restart else
                                                  " Your NVIDIA card is being used." if active else "")
        out.update(status="installed", active=active, restartNeeded=restart, message=message)
    elif state_name == "damaged":
        out.update(status="damaged", message="The GPU files are damaged or incomplete. Install them again.")
    elif state_name == "needs-update":
        out.update(status="needs-update", message="The GPU files are from an older version of OmniRAG. Install them again to keep using your graphics card.")
    else:
        source = await run_in_threadpool(resolve_source, settings)
        if source is None:
            out.update(status="no-source", message="GPU support isn't available to download yet. OmniRAG runs on the processor.")
        elif source.problem:
            out.update(status="no-source", message=source.problem)
        else:
            out.update(status="not-installed", message=f"Your NVIDIA graphics card ({nvidia['name']}) can make answers much faster. Download the GPU files (about {out['downloadMB']} MB).")
    return out


@router.get("/gpu")
async def get_gpu(request: Request, user=Depends(current_user)):
    return await gpu_state(request.app.state)


@router.post("/gpu/install", status_code=202)
async def install(request: Request, user=Depends(current_user)):
    state = request.app.state
    settings, manager = state.settings, state.gpu
    current = await gpu_state(state)
    status = current["status"]
    if status == "downloading":
        raise ApiError(409, "The GPU files are already downloading.")
    if status in ("unsupported", "bundled", "no-nvidia", "too-small", "driver-old", "no-source"):
        raise ApiError(409, current["message"])
    if status == "installed":
        raise ApiError(409, "GPU support is already installed.")
    pin = _read_json(settings.gpu_pin_path)
    source = await run_in_threadpool(resolve_source, settings)
    needed_gb = (int(pin.get("bytes") or 0) + int(pin.get("unpackedBytes") or pin.get("bytes") or 0) * 1.1) / 1e9
    free = await run_in_threadpool(disk_free_gb, settings.gpu_dir)
    if free is not None and free < needed_gb + 0.5:
        raise ApiError(507, f"Not enough disk space: the GPU files need about {needed_gb:.1f} GB and {free:.1f} GB is free.")
    manager.job = None                        # forget an earlier failure
    manager.start(pin, source)
    return await gpu_state(state)


@router.delete("/gpu/install")
async def cancel_install(request: Request, user=Depends(current_user)):
    """Stops the download, or clears the error of one that failed."""
    state = request.app.state
    if not state.gpu.cancel():
        raise ApiError(404, "The GPU files aren't downloading.")
    return await gpu_state(state)


@router.delete("/gpu")
async def remove(request: Request, user=Depends(current_user)):
    state = request.app.state
    if state.gpu.job and state.gpu.job.status == "downloading":
        raise ApiError(409, "Cancel the download first.")
    if build_kind(state.settings) != "slot":
        raise ApiError(409, "This installation doesn't manage GPU support.")
    try:
        await run_in_threadpool(_remove_pack, state.settings)
    except GpuError as exc:
        raise ApiError(409, str(exc))
    state.gpu.installed_now = False
    return await gpu_state(state)
