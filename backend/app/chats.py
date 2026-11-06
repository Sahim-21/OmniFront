"""Chat history (GET/POST /chats, PATCH/DELETE /chats/:id, GET /chats/:id/messages)
and the streaming answer endpoint (POST /chat). Every query is scoped to the logged-in user."""

import asyncio
import json
import sqlite3
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from rag.rag_answer import INSUFFICIENT_MESSAGE

from .auth import current_user, get_db
from .db import connect
from .errors import ApiError
from .licensing import require_domain
from .ollama import OllamaError, OllamaUnavailable
from .rag_engine import LLM_OPTIONS, InvalidQuestion, RagUnavailable

router = APIRouter(tags=["chats"])

DEFAULT_TITLE = "New chat"
MAX_TITLE = 120
MAX_MESSAGE = 4000
OLLAMA_DOWN = "Ollama isn't running. Start Ollama and try again."


def _now():
    return datetime.now(timezone.utc).isoformat()


def _chat_out(row):
    return {"id": row["id"], "title": row["title"], "createdAt": row["created_at"], "updatedAt": row["updated_at"]}


def _message_out(row):
    return {
        "id": row["id"],
        "role": row["role"],
        "content": row["content"],
        "status": row["status"],
        "sources": json.loads(row["sources"]),
        "warnings": json.loads(row["warnings"]),
        "model": row["model"],
        "createdAt": row["created_at"],
    }


def _own_chat(db, user_id, chat_id):
    row = db.execute("SELECT * FROM chats WHERE id = ? AND user_id = ?", (chat_id, user_id)).fetchone()
    if row is None:
        raise ApiError(404, "That chat doesn't exist or was deleted.")
    return row


def _clean_title(title):
    title = " ".join((title or "").split())
    if not title:
        raise ApiError(400, "Chat title can't be empty.")
    return title[:MAX_TITLE]


def _insert_chat(db, user_id, title):
    now = _now()
    chat_id = uuid.uuid4().hex
    db.execute(
        "INSERT INTO chats (id, user_id, title, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
        (chat_id, user_id, title, now, now),
    )
    db.commit()
    return db.execute("SELECT * FROM chats WHERE id = ?", (chat_id,)).fetchone()


# ---------------------------------------------------------------------------
# Chat history
# ---------------------------------------------------------------------------

class ChatCreate(BaseModel):
    title: str | None = None


class ChatRename(BaseModel):
    title: str


@router.get("/chats")
def list_chats(user=Depends(current_user), db: sqlite3.Connection = Depends(get_db)):
    rows = db.execute(
        "SELECT * FROM chats WHERE user_id = ? ORDER BY updated_at DESC", (user["id"],)
    ).fetchall()
    return {"chats": [_chat_out(r) for r in rows]}


@router.post("/chats", status_code=201)
def create_chat(body: ChatCreate, user=Depends(current_user), db: sqlite3.Connection = Depends(get_db)):
    title = _clean_title(body.title) if body.title is not None else DEFAULT_TITLE
    return {"chat": _chat_out(_insert_chat(db, user["id"], title))}


@router.patch("/chats/{chat_id}")
def rename_chat(chat_id: str, body: ChatRename, user=Depends(current_user),
                db: sqlite3.Connection = Depends(get_db)):
    _own_chat(db, user["id"], chat_id)
    db.execute("UPDATE chats SET title = ?, updated_at = ? WHERE id = ?", (_clean_title(body.title), _now(), chat_id))
    db.commit()
    return {"chat": _chat_out(_own_chat(db, user["id"], chat_id))}


@router.delete("/chats/{chat_id}")
def delete_chat(chat_id: str, user=Depends(current_user), db: sqlite3.Connection = Depends(get_db)):
    _own_chat(db, user["id"], chat_id)
    db.execute("DELETE FROM chats WHERE id = ?", (chat_id,))
    db.commit()
    return {"ok": True}


@router.get("/chats/{chat_id}/messages")
def list_messages(chat_id: str, user=Depends(current_user), db: sqlite3.Connection = Depends(get_db)):
    _own_chat(db, user["id"], chat_id)
    rows = db.execute(
        "SELECT * FROM messages WHERE chat_id = ? ORDER BY created_at, rowid", (chat_id,)
    ).fetchall()
    return {"messages": [_message_out(r) for r in rows]}


# ---------------------------------------------------------------------------
# Streaming answers
# ---------------------------------------------------------------------------

class ChatSend(BaseModel):
    chatId: str | None = None
    message: str
    modelId: str
    tier: str


def _release(state, lock):
    state.generating_model = None
    lock.release()


class _ClientGone(Exception):
    """The browser stopped listening (Stop button, New chat, closed tab)."""


def _sse(event, data):
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/chat")
async def send(body: ChatSend, request: Request, user=Depends(current_user)):
    """Answers a question from the indexed papers, streamed as Server-Sent Events:

    meta  {chatId, chat, userMessage, assistantMessageId}   once, first
    token {text}                                             many: the answer as it is written
    done  {message}                                          the saved answer, citations checked
    error {error, message}                                   instead of done when generation fails
    """
    state = request.app.state
    question = body.message.strip()
    if not question:
        raise ApiError(400, "Type a question first.")
    if len(question) > MAX_MESSAGE:
        raise ApiError(400, f"Questions can be at most {MAX_MESSAGE} characters.")
    model = state.catalog.resolve(body.modelId, body.tier)
    if model is None:
        raise ApiError(400, "Unknown model. Pick one from Models.")
    domain = state.catalog.domain(body.modelId)
    require_domain(state, domain)

    try:
        installed = await state.ollama.installed_models()
    except OllamaUnavailable:
        raise ApiError(503, OLLAMA_DOWN)
    if model not in installed:
        raise ApiError(409, f"This model version ({model}) isn't downloaded yet. Download it from Models first.")

    lock: asyncio.Lock = state.generation_lock
    if lock.locked():
        raise ApiError(409, "Another answer is still being written. Please wait for it to finish.")
    await lock.acquire()
    state.generating_model = model
    try:
        db = connect(state.settings.db_path)
        try:
            if body.chatId:
                chat = _own_chat(db, user["id"], body.chatId)
            else:
                chat = _insert_chat(db, user["id"], DEFAULT_TITLE)
            evidence = await run_in_threadpool(state.rag.evidence, question, user["id"], domain.index_path)

            now = _now()
            first_message = db.execute("SELECT 1 FROM messages WHERE chat_id = ? LIMIT 1", (chat["id"],)).fetchone() is None
            title = chat["title"]
            if first_message and title == DEFAULT_TITLE:
                title = question[:60] + ("…" if len(question) > 60 else "")
            user_msg_id, ai_msg_id = uuid.uuid4().hex, uuid.uuid4().hex
            db.execute(
                "INSERT INTO messages (id, chat_id, role, content, status, model, created_at) "
                "VALUES (?, ?, 'user', ?, 'sent', NULL, ?)",
                (user_msg_id, chat["id"], question, now),
            )
            db.execute(
                "INSERT INTO messages (id, chat_id, role, content, status, model, created_at) "
                "VALUES (?, ?, 'assistant', '', 'streaming', ?, ?)",
                (ai_msg_id, chat["id"], model, now),
            )
            db.execute("UPDATE chats SET title = ?, updated_at = ? WHERE id = ?", (title, now, chat["id"]))
            db.commit()
            chat = db.execute("SELECT * FROM chats WHERE id = ?", (chat["id"],)).fetchone()
            user_msg = db.execute("SELECT * FROM messages WHERE id = ?", (user_msg_id,)).fetchone()
        finally:
            db.close()
    except InvalidQuestion as exc:
        _release(state, lock)
        raise ApiError(400, str(exc))
    except RagUnavailable as exc:
        _release(state, lock)
        raise ApiError(503, str(exc))
    except BaseException:
        _release(state, lock)
        raise

    async def stream():
        parts = []
        status, final_text, sources, warnings = "failed", "", [], []
        try:
            yield _sse("meta", {"chatId": chat["id"], "chat": _chat_out(chat),
                                "userMessage": _message_out(user_msg), "assistantMessageId": ai_msg_id})
            if not evidence:
                status, final_text = "insufficient_evidence", INSUFFICIENT_MESSAGE
            else:
                if await request.is_disconnected():
                    raise _ClientGone()
                pieces = state.ollama.stream_chat(model, state.rag.messages(question, evidence), LLM_OPTIONS)
                try:
                    async for piece in pieces:
                        # The server doesn't tell a streaming response that the browser left (Stop,
                        # New chat, closed tab), so ask after every piece; otherwise the model keeps
                        # writing unseen and the next question is refused until it finishes.
                        if await request.is_disconnected():
                            raise _ClientGone()
                        parts.append(piece)
                        yield _sse("token", {"text": piece})
                finally:
                    # Closing the stream closes the connection to Ollama, which stops generating.
                    aclose = getattr(pieces, "aclose", None)
                    if aclose:
                        await aclose()
                status, final_text, sources, warnings = state.rag.check("".join(parts), evidence)
            saved = _finish(state, ai_msg_id, final_text, status, sources, warnings)
            yield _sse("done", {"message": saved})
        except _ClientGone:
            _finish(state, ai_msg_id, "".join(parts), "failed", [], [{"type": "stopped", "detail": "the reply was stopped"}])
        except (OllamaError, RagUnavailable) as exc:
            message = OLLAMA_DOWN if isinstance(exc, OllamaUnavailable) else "The model stopped before finishing the answer. Please try again."
            saved = _finish(state, ai_msg_id, "".join(parts), "failed", [], [{"type": "generation_failed", "detail": str(exc)[:300]}])
            yield _sse("error", {"error": message, "message": saved})
        except asyncio.CancelledError:
            # The user closed the page or stopped the request: keep what was written, marked failed.
            _finish(state, ai_msg_id, "".join(parts), "failed", [], [{"type": "stopped", "detail": "the reply was interrupted"}])
            raise
        finally:
            _release(state, lock)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _finish(state, message_id, content, status, sources, warnings):
    db = connect(state.settings.db_path)
    try:
        db.execute(
            "UPDATE messages SET content = ?, status = ?, sources = ?, warnings = ? WHERE id = ?",
            (content, status, json.dumps(sources), json.dumps(warnings), message_id),
        )
        db.commit()
        return _message_out(db.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone())
    finally:
        db.close()
