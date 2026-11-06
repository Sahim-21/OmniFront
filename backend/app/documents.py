"""Uploaded documents (POST/GET /documents, DELETE /documents/:id) and GET /index/stats.

Every document belongs to one user, is indexed into that user's own index, and only
ever shows up in that user's answers.
"""

import hashlib
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, Request, UploadFile

from .auth import current_user, get_db
from .errors import ApiError
from .indexer import remove_from_user_index
from .models import read_active

router = APIRouter(tags=["documents"])

ALLOWED = {".pdf", ".txt", ".md"}
READ_CHUNK = 1024 * 1024


def _now():
    return datetime.now(timezone.utc).isoformat()


def _doc_out(row):
    return {
        "id": row["id"],
        "name": row["filename"],
        "sizeBytes": row["size_bytes"],
        "status": row["status"],
        "error": row["error"],
        "pages": row["pages"],
        "chunks": row["chunks"],
        "createdAt": row["created_at"],
    }


def _safe_name(name):
    name = Path((name or "").replace("\\", "/")).name.strip()
    return name[:200] or "document"


@router.post("/documents", status_code=201)
async def upload(request: Request, file: UploadFile = File(...), user=Depends(current_user)):
    settings = request.app.state.settings
    name = _safe_name(file.filename)
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED:
        raise ApiError(415, "Only PDF, .txt and .md files can be added.")

    limit = settings.max_upload_mb * 1024 * 1024
    data = bytearray()
    while chunk := await file.read(READ_CHUNK):
        data.extend(chunk)
        if len(data) > limit:
            raise ApiError(413, f"Files can be at most {settings.max_upload_mb} MB.")
    if not data:
        raise ApiError(400, "That file is empty.")
    if ext == ".pdf" and not bytes(data[:1024]).lstrip().startswith(b"%PDF-"):
        raise ApiError(415, "That file isn't a valid PDF.")
    if ext != ".pdf":
        try:
            bytes(data).decode("utf-8")
        except UnicodeDecodeError:
            raise ApiError(415, "Text files must be saved as UTF-8.")

    sha = hashlib.sha256(data).hexdigest()
    doc_id = uuid.uuid4().hex
    stored_as = doc_id + ext
    folder = Path(settings.uploads_dir) / str(user["id"])
    folder.mkdir(parents=True, exist_ok=True)

    db = sqlite3.connect(settings.db_path)
    db.row_factory = sqlite3.Row
    try:
        if db.execute("SELECT 1 FROM documents WHERE user_id = ? AND sha256 = ?", (user["id"], sha)).fetchone():
            raise ApiError(409, "This file is already in your documents.")
        (folder / stored_as).write_bytes(data)
        now = _now()
        db.execute(
            "INSERT INTO documents (id, user_id, filename, stored_as, size_bytes, sha256, status, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'indexing', ?, ?)",
            (doc_id, user["id"], name, stored_as, len(data), sha, now, now),
        )
        db.commit()
    finally:
        db.close()

    request.app.state.indexer.submit(doc_id)

    db = sqlite3.connect(settings.db_path)
    db.row_factory = sqlite3.Row
    try:
        return {"document": _doc_out(db.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone())}
    finally:
        db.close()


@router.get("/documents")
def list_documents(user=Depends(current_user), db: sqlite3.Connection = Depends(get_db)):
    rows = db.execute("SELECT * FROM documents WHERE user_id = ? ORDER BY created_at DESC", (user["id"],)).fetchall()
    return {"documents": [_doc_out(r) for r in rows]}


@router.delete("/documents/{doc_id}")
def delete_document(doc_id: str, request: Request, user=Depends(current_user),
                    db: sqlite3.Connection = Depends(get_db)):
    row = db.execute("SELECT * FROM documents WHERE id = ? AND user_id = ?", (doc_id, user["id"])).fetchone()
    if row is None:
        raise ApiError(404, "That document doesn't exist or was already removed.")
    settings = request.app.state.settings
    db.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
    db.commit()
    remove_from_user_index(settings, user["id"], doc_id)
    (Path(settings.uploads_dir) / str(user["id"]) / row["stored_as"]).unlink(missing_ok=True)
    return {"ok": True}


def _paper_index_stats(path: Path):
    if not path.is_file():
        return None
    conn = sqlite3.connect(path)
    try:
        meta = dict(conn.execute("SELECT key, value FROM meta"))
        cfg = json.loads(meta.get("embedder_config") or "{}")
        return {
            "papers": conn.execute("SELECT COUNT(*) FROM papers").fetchone()[0],
            "chunks": conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0],
            "embeddingModel": (cfg.get("name") or "").removeprefix("ollama/"),
            "dimensions": int(meta.get("dim", 0)),
        }
    except sqlite3.Error:
        return None
    finally:
        conn.close()


@router.get("/index/stats")
def index_stats(request: Request, user=Depends(current_user), db: sqlite3.Connection = Depends(get_db)):
    state = request.app.state
    # The active domain's index; IEEE (always first) when no model is active yet.
    active = read_active(state.settings.db_path)
    domain = state.catalog.domain(active.split(":", 1)[0]) if active else None
    papers = _paper_index_stats((domain or state.domains[0]).index_path)
    docs = db.execute(
        "SELECT COUNT(*), COALESCE(SUM(chunks), 0) FROM documents WHERE user_id = ? AND status = 'ready'",
        (user["id"],),
    ).fetchone()
    return {
        "engine": "SQLite + NumPy",
        "search": "Hybrid (embeddings + keywords)",
        "embeddingModel": papers["embeddingModel"] if papers else None,
        "dimensions": papers["dimensions"] if papers else None,
        "papers": papers["papers"] if papers else 0,
        "paperChunks": papers["chunks"] if papers else 0,
        "documents": docs[0],
        "documentChunks": docs[1],
        "paperIndexMissing": papers is None,
    }
