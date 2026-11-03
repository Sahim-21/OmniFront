"""Offline voice dictation with a local Whisper model (faster-whisper, MIT licence).

Audio never leaves the PC. The speech model (about 140 MB) is downloaded once, on request,
from Hugging Face; after that everything runs offline.
"""

import io
import logging
import os
import threading

# No usage reporting, and no noisy symlink warnings on Windows.
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

from fastapi import APIRouter, Depends, File, Request, UploadFile  # noqa: E402
from fastapi.concurrency import run_in_threadpool  # noqa: E402

from .auth import current_user  # noqa: E402
from .errors import ApiError  # noqa: E402

log = logging.getLogger(__name__)
router = APIRouter()

READ_CHUNK = 256 * 1024
OFFLINE = "Couldn't download the speech model. Check your internet connection and try again."


class SpeechNotInstalled(Exception):
    pass


class SpeechError(Exception):
    """The recording couldn't be read."""


class Transcriber:
    def __init__(self, model_name, model_dir, size_label):
        self.model_name = model_name
        self.model_dir = str(model_dir)
        self.size_label = size_label
        self._model = None
        self._load_lock = threading.Lock()
        self._run_lock = threading.Lock()   # one transcription at a time; Whisper uses every CPU core
        self._downloading = False
        self._error = None

    def _installed(self):
        from faster_whisper.utils import download_model
        try:
            download_model(self.model_name, local_files_only=True, cache_dir=self.model_dir)
            return True
        except Exception:
            return False

    def status(self):
        return {
            "model": self.model_name,
            "size": self.size_label,
            "installed": self._model is not None or self._installed(),
            "downloading": self._downloading,
            "error": self._error,
        }

    def start_download(self):
        if self._downloading:
            return
        self._downloading, self._error = True, None
        threading.Thread(target=self._download, daemon=True).start()

    def _download(self):
        from faster_whisper.utils import download_model
        try:
            download_model(self.model_name, cache_dir=self.model_dir)
        except Exception as exc:
            log.warning("speech model download failed: %s", exc)
            self._error = OFFLINE
        finally:
            self._downloading = False

    def _load(self):
        with self._load_lock:
            if self._model is None:
                if not self._installed():
                    raise SpeechNotInstalled()
                from faster_whisper import WhisperModel
                self._model = WhisperModel(self.model_name, device="cpu", compute_type="int8",
                                           download_root=self.model_dir, local_files_only=True)
            return self._model

    def transcribe(self, audio: bytes) -> str:
        model = self._load()
        with self._run_lock:
            try:
                segments, _ = model.transcribe(io.BytesIO(audio), beam_size=1, vad_filter=True)
                return " ".join(s.text.strip() for s in segments).strip()
            except Exception as exc:
                log.warning("transcription failed: %s", exc)
                raise SpeechError() from exc


@router.get("/speech")
def speech_status(request: Request, user=Depends(current_user)):
    return {"speech": request.app.state.transcriber.status()}


@router.post("/speech/download", status_code=202)
def download_speech_model(request: Request, user=Depends(current_user)):
    transcriber = request.app.state.transcriber
    if transcriber.status()["installed"]:
        raise ApiError(409, "The speech model is already downloaded.")
    transcriber.start_download()
    return {"speech": transcriber.status()}


@router.post("/transcribe")
async def transcribe(request: Request, file: UploadFile = File(...), user=Depends(current_user)):
    """Turns a short recording (any common format, e.g. the browser's webm/opus) into text."""
    settings = request.app.state.settings
    limit = settings.max_audio_mb * 1024 * 1024
    data = bytearray()
    while chunk := await file.read(READ_CHUNK):
        data.extend(chunk)
        if len(data) > limit:
            raise ApiError(413, f"Recordings can be at most {settings.max_audio_mb} MB. Try a shorter one.")
    if not data:
        raise ApiError(400, "The recording was empty. Please try again.")
    try:
        text = await run_in_threadpool(request.app.state.transcriber.transcribe, bytes(data))
    except SpeechNotInstalled:
        raise ApiError(409, "Voice dictation needs the speech model. Download it from Models first.")
    except SpeechError:
        raise ApiError(400, "Couldn't read the recording. Please try again.")
    return {"text": text}
