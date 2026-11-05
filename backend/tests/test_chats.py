import asyncio
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.ollama import OllamaError, OllamaUnavailable
from app.rag_engine import RagEngine, RagUnavailable
from rag.rag_answer import INSUFFICIENT_MESSAGE, Evidence

INSTALLED = "ministral-3:3b"
SEND = {"message": "Which classifiers does HeartGuard combine?", "modelId": "ieee", "tier": "low"}


def make_evidence(n=2):
    return [
        Evidence(id=f"E{i}", chunk_id=f"c{i}", paper_id="heartguard", title="HeartGuard",
                 section_heading="III. METHODOLOGY", page_start=3, page_end=3, score=0.8,
                 citation=f"HeartGuard, p. 3 (chunk {i})", citation_complete=True, missing_metadata=[],
                 text="HeartGuard combines Logistic Regression, SVM and XGBoost in a hard voting ensemble.")
        for i in range(1, n + 1)
    ]


class FakeRag(RagEngine):
    def __init__(self):
        self.result = make_evidence()
        self.error = None
        self.questions = []
        self.indexes = []           # which domain index each question searched

    def evidence(self, question, user_id=None, index_path=None):
        self.questions.append(question)
        self.indexes.append(index_path)
        if self.error:
            raise self.error
        return self.result


class FakeOllama:
    def __init__(self):
        self.installed = {INSTALLED, "nomic-embed-text:latest"}
        self.reply = ["HeartGuard combines ", "Logistic Regression, SVM and XGBoost ", "[E1]."]
        self.fail_after = None      # raise OllamaError after this many pieces
        self.down = False
        self.calls = []
        self.closed = False         # the stream was closed (the real client then drops the connection)

    async def installed_models(self):
        if self.down:
            raise OllamaUnavailable("connection refused")
        return self.installed

    async def stream_chat(self, model, messages, options):
        self.calls.append({"model": model, "messages": messages, "options": options})
        try:
            for i, piece in enumerate(self.reply):
                if self.fail_after is not None and i >= self.fail_after:
                    raise OllamaError("model crashed")
                yield piece
        finally:
            self.closed = True


@pytest.fixture
def env(tmp_path):
    settings = Settings(db_path=tmp_path / "t.db", allowed_hosts=["testserver"])
    ollama, rag = FakeOllama(), FakeRag()
    app = create_app(settings, ollama=ollama, rag=rag)
    client = TestClient(app)
    token = client.post("/auth/signup", json={"email": "ana@example.com", "password": "secret123"}).json()["token"]
    client.headers["Authorization"] = f"Bearer {token}"
    return {"client": client, "app": app, "ollama": ollama, "rag": rag, "settings": settings}


def events(response):
    out = []
    for block in response.text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        out.append((lines["event"], json.loads(lines["data"])))
    return out


def other_user(env):
    c = TestClient(env["app"])
    token = c.post("/auth/signup", json={"email": "ben@example.com", "password": "secret123"}).json()["token"]
    c.headers["Authorization"] = f"Bearer {token}"
    return c


# ---------------------------------------------------------------- chat history

def test_chat_crud(env):
    c = env["client"]
    assert c.get("/chats").json() == {"chats": []}
    first = c.post("/chats", json={}).json()["chat"]
    assert first["title"] == "New chat"
    second = c.post("/chats", json={"title": "  Papers   on  IoT "}).json()["chat"]
    assert second["title"] == "Papers on IoT"

    renamed = c.patch(f"/chats/{first['id']}", json={"title": "HeartGuard questions"}).json()["chat"]
    assert renamed["title"] == "HeartGuard questions"
    ids = [ch["id"] for ch in c.get("/chats").json()["chats"]]
    assert ids == [first["id"], second["id"]]          # most recently updated first

    assert c.delete(f"/chats/{second['id']}").json() == {"ok": True}
    assert [ch["id"] for ch in c.get("/chats").json()["chats"]] == [first["id"]]
    assert c.get(f"/chats/{first['id']}/messages").json() == {"messages": []}


def test_empty_title_is_rejected(env):
    chat = env["client"].post("/chats", json={}).json()["chat"]
    r = env["client"].patch(f"/chats/{chat['id']}", json={"title": "   "})
    assert r.status_code == 400 and r.json() == {"error": "Chat title can't be empty."}


def test_chats_are_private_to_their_owner(env):
    chat = env["client"].post("/chats", json={}).json()["chat"]
    ben = other_user(env)
    assert ben.get("/chats").json() == {"chats": []}
    for call in (lambda: ben.get(f"/chats/{chat['id']}/messages"),
                 lambda: ben.patch(f"/chats/{chat['id']}", json={"title": "mine"}),
                 lambda: ben.delete(f"/chats/{chat['id']}"),
                 lambda: ben.post("/chat", json={**SEND, "chatId": chat["id"]})):
        assert call().status_code == 404
    assert env["client"].get(f"/chats/{chat['id']}/messages").status_code == 200


def test_chats_need_login(env):
    anon = TestClient(env["app"])
    assert anon.get("/chats").status_code == 401
    assert anon.post("/chat", json=SEND).status_code == 401


# ---------------------------------------------------------------- streaming answers

def test_answer_streams_and_is_saved(env):
    c = env["client"]
    r = c.post("/chat", json=SEND)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    evs = events(r)
    names = [e for e, _ in evs]
    assert names[0] == "meta" and names[-1] == "done"
    assert "".join(d["text"] for e, d in evs if e == "token") == "".join(env["ollama"].reply)

    meta, done = evs[0][1], evs[-1][1]["message"]
    assert meta["chat"]["title"] == SEND["message"]          # a new chat is titled after its first question
    assert meta["userMessage"]["content"] == SEND["message"]
    assert done["status"] == "answered"
    assert done["sources"][0]["id"] == "E1" and done["sources"][0]["title"] == "HeartGuard"
    assert done["model"] == INSTALLED

    saved = c.get(f"/chats/{meta['chatId']}/messages").json()["messages"]
    assert [(m["role"], m["status"]) for m in saved] == [("user", "sent"), ("assistant", "answered")]
    assert saved[1]["content"] == "".join(env["ollama"].reply)

    call = env["ollama"].calls[0]
    assert call["model"] == INSTALLED
    assert call["options"]["temperature"] == 0.0
    assert "<evidence id=\"E1\">" in call["messages"][1]["content"]


def test_answer_continues_an_existing_chat(env):
    c = env["client"]
    chat = c.post("/chats", json={"title": "Kept title"}).json()["chat"]
    r = c.post("/chat", json={**SEND, "chatId": chat["id"]})
    meta = events(r)[0][1]
    assert meta["chatId"] == chat["id"] and meta["chat"]["title"] == "Kept title"


def test_uncited_answer_is_flagged(env):
    env["ollama"].reply = ["It uses several classifiers."]
    done = events(env["client"].post("/chat", json=SEND))[-1][1]["message"]
    assert done["status"] == "answered_with_warnings"
    assert done["warnings"][0]["type"] == "uncited"


def test_model_says_insufficient(env):
    env["ollama"].reply = ["INSUFFICIENT_EVIDENCE"]
    done = events(env["client"].post("/chat", json=SEND))[-1][1]["message"]
    assert done["status"] == "insufficient_evidence"
    assert done["content"] == INSUFFICIENT_MESSAGE


@pytest.mark.parametrize("reply", [
    "The evidence does **not** mention a chest X-ray study.\n\n**INSUFFICIENT_EVIDENCE**",   # Ministral 3 3B
    "The evidence does not say. Therefore, the answer is INSUFFICIENT_EVIDENCE.",          # Llama 3.2 3B
    "Reasoning: nothing relevant.\n\nAnswer: INSUFFICIENT_EVIDENCE.",
    "[INSUFFICIENT_EVIDENCE]",
])
def test_refusal_code_at_the_end_counts_as_insufficient(env, reply):
    env["ollama"].reply = [reply]
    done = events(env["client"].post("/chat", json=SEND))[-1][1]["message"]
    assert done["status"] == "insufficient_evidence"
    assert done["content"] == INSUFFICIENT_MESSAGE


def test_cited_partial_answer_ending_with_the_code_is_kept(env):
    # The model answered part of the question with a citation; only the rest is unsupported.
    reply = "HeartGuard uses XGBoost [E1]. The evidence does not cover the second paper.\nINSUFFICIENT_EVIDENCE"
    env["ollama"].reply = [reply]
    done = events(env["client"].post("/chat", json=SEND))[-1][1]["message"]
    assert done["status"] == "answered"
    assert done["content"] == reply


def test_code_mentioned_earlier_in_an_answer_is_not_a_refusal(env):
    env["ollama"].reply = ["If nothing matched I would say INSUFFICIENT_EVIDENCE.\nBut it uses XGBoost."]
    done = events(env["client"].post("/chat", json=SEND))[-1][1]["message"]
    assert done["status"] == "answered_with_warnings"     # uncited, but still shown


def browser_leaves_after(monkeypatch, checks):
    """Pretend the browser disconnects once the server has asked `checks` times."""
    from starlette.requests import Request
    asked = {"n": 0}

    async def is_disconnected(self):
        asked["n"] += 1
        return asked["n"] > checks

    monkeypatch.setattr(Request, "is_disconnected", is_disconnected)


def test_browser_leaving_mid_answer_stops_the_model_and_frees_the_next_question(env, monkeypatch):
    browser_leaves_after(monkeypatch, 2)    # asked before starting and at the first piece; gone at the second
    evs = events(env["client"].post("/chat", json=SEND))
    assert [e for e, _ in evs] == ["meta", "token"]
    assert env["ollama"].closed

    chat_id = evs[0][1]["chatId"]
    answer = env["client"].get(f"/chats/{chat_id}/messages").json()["messages"][-1]
    assert answer["status"] == "failed" and answer["content"] == "HeartGuard combines "
    assert answer["warnings"][0]["type"] == "stopped"

    monkeypatch.undo()
    assert events(env["client"].post("/chat", json=SEND))[-1][0] == "done"   # not "still being written"


def test_browser_leaving_before_the_answer_starts_never_calls_the_model(env, monkeypatch):
    browser_leaves_after(monkeypatch, 0)
    evs = events(env["client"].post("/chat", json=SEND))
    assert [e for e, _ in evs] == ["meta"]
    assert env["ollama"].calls == []
    answer = env["client"].get(f"/chats/{evs[0][1]['chatId']}/messages").json()["messages"][-1]
    assert answer["status"] == "failed" and answer["content"] == ""


def test_the_writing_model_is_remembered_until_the_answer_ends(env):
    seen = []
    original = env["ollama"].stream_chat

    async def watching(model, messages, options):
        seen.append(env["app"].state.generating_model)
        async for piece in original(model, messages, options):
            yield piece

    env["ollama"].stream_chat = watching
    events(env["client"].post("/chat", json=SEND))
    assert seen == [INSTALLED]
    assert env["app"].state.generating_model is None


def test_no_evidence_skips_the_model(env):
    env["rag"].result = []
    evs = events(env["client"].post("/chat", json=SEND))
    assert [e for e, _ in evs] == ["meta", "done"]
    assert evs[-1][1]["message"]["content"] == INSUFFICIENT_MESSAGE
    assert env["ollama"].calls == []


@pytest.mark.parametrize("body,status,error", [
    ({**SEND, "message": "   "}, 400, "Type a question first."),
    ({**SEND, "message": "x" * 4001}, 400, "Questions can be at most 4000 characters."),
    ({**SEND, "tier": "ultra"}, 400, "Unknown model. Pick one from Models."),
    ({**SEND, "tier": "medium"}, 409, "This model version (qwen2.5:7b-instruct) isn't downloaded yet. Download it from Models first."),
])
def test_bad_requests(env, body, status, error):
    r = env["client"].post("/chat", json=body)
    assert r.status_code == status and r.json() == {"error": error}
    assert env["client"].get("/chats").json() == {"chats": []}   # nothing was created


def test_ollama_down(env):
    env["ollama"].down = True
    r = env["client"].post("/chat", json=SEND)
    assert r.status_code == 503 and r.json() == {"error": "Ollama isn't running. Start Ollama and try again."}


def test_retrieval_unavailable_releases_the_lock(env):
    env["rag"].error = RagUnavailable("The paper index is missing. Reinstall OmniRAG or rebuild the index.")
    r = env["client"].post("/chat", json=SEND)
    assert r.status_code == 503 and "paper index is missing" in r.json()["error"]
    env["rag"].error = None
    assert env["client"].post("/chat", json=SEND).status_code == 200


def test_model_failure_mid_answer(env):
    env["ollama"].fail_after = 1
    evs = events(env["client"].post("/chat", json=SEND))
    assert [e for e, _ in evs] == ["meta", "token", "error"]
    err = evs[-1][1]
    assert err["error"] == "The model stopped before finishing the answer. Please try again."
    assert err["message"]["status"] == "failed"
    assert err["message"]["content"] == env["ollama"].reply[0]   # what was written is kept
    env["ollama"].fail_after = None
    assert events(env["client"].post("/chat", json=SEND))[-1][0] == "done"   # the lock was released


def test_one_answer_at_a_time(env):
    lock = env["app"].state.generation_lock
    asyncio.run(lock.acquire())
    try:
        r = env["client"].post("/chat", json=SEND)
        assert r.status_code == 409
        assert r.json() == {"error": "Another answer is still being written. Please wait for it to finish."}
    finally:
        lock.release()


def test_answers_cut_off_by_a_restart_are_marked_failed(env):
    events(env["client"].post("/chat", json=SEND))
    db = sqlite3.connect(env["settings"].db_path)
    db.execute("UPDATE messages SET status = 'streaming' WHERE role = 'assistant'")
    db.commit()
    create_app(env["settings"], ollama=FakeOllama(), rag=FakeRag())   # simulates the next start
    (status,) = db.execute("SELECT status FROM messages WHERE role = 'assistant'").fetchone()
    assert status == "failed"
