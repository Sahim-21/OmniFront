"""Turns an uploaded file into searchable chunks in its owner's own index.

file -> Markdown with page markers -> rag_chunking (same chunker as the IEEE papers)
-> nomic-embed-text vectors -> data/user_indexes/<user id>.sqlite
Runs on one background thread so uploads return at once.
"""

import logging
import queue
import re
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PdfReadError
from rag import rag_chunking, rag_embeddings, rag_store

from .db import connect
from .rag_engine import RagUnavailable, user_index_path

log = logging.getLogger("omnifront.indexer")

NO_TEXT = "No text could be read from this file. Scanned PDFs need OCR, which isn't supported yet."
MIN_TEXT_CHARS = 40


class DocumentError(Exception):
    """Indexing failed for a reason the user can act on (user-safe message)."""


def _now():
    return datetime.now(timezone.utc).isoformat()


def _clean(text):
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def to_markdown(path: Path, title: str):
    """Returns (markdown, page_count). Page markers let answers cite the page."""
    ext = path.suffix.lower()
    if ext == ".pdf":
        try:
            reader = PdfReader(str(path))
            if reader.is_encrypted and not reader.decrypt(""):
                raise DocumentError("This PDF is password-protected. Remove the password and upload it again.")
            pages = [_clean(page.extract_text()) for page in reader.pages]
        except DocumentError:
            raise
        except (PdfReadError, ValueError, KeyError, TypeError, OSError) as exc:
            raise DocumentError("This PDF couldn't be read. It may be damaged.") from exc
        if sum(len(p) for p in pages) < MIN_TEXT_CHARS:
            raise DocumentError(NO_TEXT)
        body = "\n\n".join(f"**[Page {i}]**\n\n{text}" for i, text in enumerate(pages, start=1) if text)
        return f"# {title}\n\n{body}\n", len(pages)

    text = _clean(path.read_text(encoding="utf-8", errors="replace"))
    if len(text) < MIN_TEXT_CHARS:
        raise DocumentError(NO_TEXT)
    if ext == ".md" and text.startswith("# "):
        return text + "\n", None
    return f"# {title}\n\n{text}\n", None


def remove_from_user_index(settings, user_id, doc_id):
    """Deletes a document's chunks without needing the embedding model."""
    path = user_index_path(settings, user_id)
    if not path.is_file():
        return
    conn = sqlite3.connect(path)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("DELETE FROM papers WHERE paper_id = ?", (doc_id,))
        conn.commit()
    finally:
        conn.close()


class Indexer:
    def __init__(self, settings, rag):
        self.settings = settings
        self.rag = rag
        self._queue = queue.Queue()
        self._thread = None
        self._lock = threading.Lock()

    def submit(self, doc_id):
        if self.settings.index_inline:
            self.process(doc_id)
            return
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, name="omnifront-indexer", daemon=True)
                self._thread.start()
        self._queue.put(doc_id)

    def _run(self):
        while True:
            doc_id = self._queue.get()
            try:
                self.process(doc_id)
            except Exception:  # never let one bad file stop the worker
                log.exception("indexing %s crashed", doc_id)
                self._set_failed(doc_id, "Indexing failed unexpectedly. Try uploading the file again.")

    def _set_failed(self, doc_id, message):
        db = connect(self.settings.db_path)
        try:
            db.execute("UPDATE documents SET status = 'failed', error = ?, updated_at = ? WHERE id = ?",
                       (message, _now(), doc_id))
            db.commit()
        finally:
            db.close()

    def process(self, doc_id):
        db = connect(self.settings.db_path)
        try:
            doc = db.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
        finally:
            db.close()
        if doc is None:
            return  # deleted before its turn

        path = Path(self.settings.uploads_dir) / str(doc["user_id"]) / doc["stored_as"]
        title = Path(doc["filename"]).stem
        try:
            markdown, pages = to_markdown(path, title)
            chunks, _review = rag_chunking.chunk_document(doc_id, doc["filename"], markdown, doc["sha256"])
            if not chunks:
                raise DocumentError(NO_TEXT)
            embedder = self.rag.get_embedder()
            vectors = rag_embeddings.embed_in_batches(embedder, [c["text"] for c in chunks])
            with rag_store.VectorStore(user_index_path(self.settings, doc["user_id"]), embedder.config()) as store:
                store.replace_paper({"paper_id": doc_id, "filename": doc["filename"], "title": title,
                                     "source_sha256": doc["sha256"]}, chunks, vectors)
        except DocumentError as exc:
            self._set_failed(doc_id, str(exc))
            return
        except RagUnavailable as exc:
            self._set_failed(doc_id, str(exc))
            return
        except rag_embeddings.EmbeddingError:
            self._set_failed(doc_id, "The search model stopped responding. Check that Ollama is running, then upload again.")
            return

        db = connect(self.settings.db_path)
        try:
            cur = db.execute(
                "UPDATE documents SET status = 'ready', error = NULL, pages = ?, chunks = ?, updated_at = ? WHERE id = ?",
                (pages, len(chunks), _now(), doc_id),
            )
            db.commit()
            deleted_meanwhile = cur.rowcount == 0
        finally:
            db.close()
        if deleted_meanwhile:
            remove_from_user_index(self.settings, doc["user_id"], doc_id)
