import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.rag_engine import RagEngine
from app.speech import SpeechError, SpeechNotInstalled, Transcriber


class FakeTranscriber:
    def __init__(self):
        self.installed = True
        self.downloading = False
        self.text = "Which classifiers does HeartGuard combine?"
        self.error = None
        self.received = []

    def status(self):
        return {"model": "base.en", "size": "140 MB", "installed": self.installed,
                "downloading": self.downloading, "error": None}

    def start_download(self):
        self.downloading = True

    def transcribe(self, audio):
        self.received.append(audio)
        if not self.installed:
            raise SpeechNotInstalled()
        if self.error:
            raise self.error
        return self.text


@pytest.fixture
def env(tmp_path):
    settings = Settings(db_path=tmp_path / "t.db", allowed_hosts=["testserver"], max_audio_mb=1)
    fake = FakeTranscriber()
    app = create_app(settings, rag=RagEngine(settings), transcriber=fake, device_probe=lambda: {})
    client = TestClient(app)
    token = client.post("/auth/signup", json={"email": "ana@example.com", "password": "secret123"}).json()["token"]
    client.headers["Authorization"] = f"Bearer {token}"
    return client, fake


def send(client, data=b"fake-webm-audio"):
    return client.post("/transcribe", files={"file": ("dictation.webm", data, "audio/webm")})


def test_transcribes_a_recording(env):
    client, fake = env
    res = send(client)
    assert res.status_code == 200
    assert res.json() == {"text": "Which classifiers does HeartGuard combine?"}
    assert fake.received == [b"fake-webm-audio"]


def test_needs_login(env):
    client, _ = env
    del client.headers["Authorization"]
    assert send(client).status_code == 401
    assert client.get("/speech").status_code == 401


def test_empty_and_oversized_recordings(env):
    client, fake = env
    assert send(client, b"").json()["error"] == "The recording was empty. Please try again."
    res = send(client, b"x" * (1024 * 1024 + 1))
    assert res.status_code == 413 and "at most 1 MB" in res.json()["error"]
    assert fake.received == []


def test_unreadable_recording(env):
    client, fake = env
    fake.error = SpeechError()
    res = send(client)
    assert res.status_code == 400 and res.json()["error"] == "Couldn't read the recording. Please try again."


def test_missing_speech_model(env):
    client, fake = env
    fake.installed = False
    res = send(client)
    assert res.status_code == 409 and "Download it from Models" in res.json()["error"]


def test_speech_model_status_and_download(env):
    client, fake = env
    assert client.get("/speech").json()["speech"]["installed"] is True
    assert client.post("/speech/download").status_code == 409     # already there
    fake.installed = False
    res = client.post("/speech/download")
    assert res.status_code == 202 and res.json()["speech"]["downloading"] is True


def test_real_transcriber_reports_a_missing_model(tmp_path):
    transcriber = Transcriber("base.en", tmp_path / "whisper", "140 MB")
    status = transcriber.status()
    assert status["installed"] is False and status["downloading"] is False
    with pytest.raises(SpeechNotInstalled):
        transcriber.transcribe(b"audio")
