"""
Persistent local vector store: SQLite (standard library) + NumPy.

One SQLite file holds chunk text, metadata and float32 embeddings. Search
is exact cosine similarity (vectors are L2-normalised, so a dot product)
over the rows that pass the metadata filter — adequate for a corpus of
tens of papers / a few thousand chunks.

Safety
  * The index is bound to one embedder fingerprint (model, revision,
    dimension, normalisation, text preparation). Opening it with a
    different fingerprint raises IncompatibleIndexError, so vectors from
    different models are never mixed.
  * Per-paper replacement runs in a single transaction: a failure leaves
    the paper's previous chunks intact.
  * Upserts are keyed by the stable chunk_id, so re-indexing is idempotent.
"""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

SCHEMA_VERSION = "1"

CHUNK_COLUMNS = ["chunk_id", "paper_id", "filename", "title", "section_heading", "page_start",
                 "page_end", "chunk_index", "content_hash", "text", "source_sha256"]


# BM25 tokens per (chunk_id, content_hash). Shared by every VectorStore in this process:
# the key changes whenever a chunk's text changes, so entries never go stale.
_TOKEN_CACHE = {}


class IncompatibleIndexError(Exception):
    pass


class StoreError(Exception):
    pass


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class VectorStore:
    def __init__(self, path, embedder_config):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.dim = int(embedder_config["dim"])
        self.fingerprint = embedder_config["fingerprint"]
        self.db = sqlite3.connect(str(self.path))
        try:
            self.db.execute("PRAGMA foreign_keys = ON")
            self._init_schema(embedder_config)
        except Exception:
            self.db.close()  # never leave the file locked after a refused open
            raise

    # -- schema --------------------------------------------------------------
    def _init_schema(self, cfg):
        with self.db:
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS papers (
                    paper_id TEXT PRIMARY KEY, filename TEXT, title TEXT, source_sha256 TEXT,
                    chunk_count INTEGER, info_json TEXT, indexed_at TEXT);
                CREATE TABLE IF NOT EXISTS chunks (
                    chunk_id TEXT PRIMARY KEY,
                    paper_id TEXT NOT NULL REFERENCES papers(paper_id) ON DELETE CASCADE,
                    filename TEXT, title TEXT, section_heading TEXT,
                    page_start INTEGER, page_end INTEGER, chunk_index INTEGER,
                    content_hash TEXT NOT NULL, text TEXT NOT NULL, source_sha256 TEXT,
                    metadata_json TEXT, embedding BLOB NOT NULL, updated_at TEXT);
                CREATE INDEX IF NOT EXISTS idx_chunks_paper ON chunks(paper_id);
            """)
            meta = dict(self.db.execute("SELECT key, value FROM meta"))
            if not meta:
                rows = {"schema_version": SCHEMA_VERSION, "created_at": _now(),
                        "embedder_fingerprint": cfg["fingerprint"], "embedder_config": json.dumps(cfg),
                        "dim": str(self.dim)}
                self.db.executemany("INSERT INTO meta VALUES (?, ?)", rows.items())
                return
        if meta.get("schema_version") != SCHEMA_VERSION:
            raise IncompatibleIndexError(f"index schema {meta.get('schema_version')} != {SCHEMA_VERSION}")
        if meta.get("embedder_fingerprint") != cfg["fingerprint"]:
            raise IncompatibleIndexError(
                f"index was built with {meta.get('embedder_fingerprint')!r}, "
                f"not {cfg['fingerprint']!r}; rebuild the index for the new embedder")

    def close(self):
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # -- writes ----------------------------------------------------------------
    def _blob(self, vec):
        vec = np.asarray(vec, dtype="<f4")
        if vec.shape != (self.dim,) or not np.isfinite(vec).all():
            raise StoreError(f"invalid vector shape {vec.shape} or non-finite values")
        return vec.tobytes()

    def replace_paper(self, paper, chunks, vectors):
        """Atomically make `chunks` the complete chunk set for paper['paper_id']."""
        pid = paper["paper_id"]
        if len(chunks) != len(vectors):
            raise StoreError("chunks and vectors differ in length")
        ids = [c["chunk_id"] for c in chunks]
        if len(set(ids)) != len(ids):
            raise StoreError(f"{pid}: duplicate chunk_id in input")
        if any(c["paper_id"] != pid for c in chunks):
            raise StoreError(f"{pid}: chunk from another paper")
        blobs = [self._blob(v) for v in vectors]
        now = _now()
        with self.db:  # one transaction
            self.db.execute(
                "INSERT INTO papers VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(paper_id) DO UPDATE SET "
                "filename=excluded.filename, title=excluded.title, source_sha256=excluded.source_sha256, "
                "chunk_count=excluded.chunk_count, info_json=excluded.info_json, indexed_at=excluded.indexed_at",
                (pid, paper.get("filename"), paper.get("title"), paper.get("source_sha256"), len(chunks),
                 json.dumps(paper.get("info", {}), ensure_ascii=False), now))
            placeholders = ",".join("?" * len(ids)) or "''"
            self.db.execute(f"DELETE FROM chunks WHERE paper_id = ? AND chunk_id NOT IN ({placeholders})", [pid, *ids])
            self.db.executemany(
                "INSERT INTO chunks VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(chunk_id) DO UPDATE SET "
                "paper_id=excluded.paper_id, filename=excluded.filename, title=excluded.title, "
                "section_heading=excluded.section_heading, page_start=excluded.page_start, "
                "page_end=excluded.page_end, chunk_index=excluded.chunk_index, "
                "content_hash=excluded.content_hash, text=excluded.text, source_sha256=excluded.source_sha256, "
                "metadata_json=excluded.metadata_json, embedding=excluded.embedding, updated_at=excluded.updated_at",
                [(*[c.get(k) for k in CHUNK_COLUMNS],
                  json.dumps({k: v for k, v in c.items() if k not in CHUNK_COLUMNS}, ensure_ascii=False),
                  b, now) for c, b in zip(chunks, blobs)])

    def delete_paper(self, paper_id):
        with self.db:
            self.db.execute("DELETE FROM papers WHERE paper_id = ?", (paper_id,))

    # -- reads -----------------------------------------------------------------
    def paper_ids(self):
        return [r[0] for r in self.db.execute("SELECT paper_id FROM papers ORDER BY paper_id")]

    def paper(self, paper_id):
        row = self.db.execute("SELECT paper_id, filename, title, source_sha256, chunk_count FROM papers "
                              "WHERE paper_id = ?", (paper_id,)).fetchone()
        return None if row is None else dict(zip(["paper_id", "filename", "title", "source_sha256", "chunk_count"], row))

    def existing_vectors(self, paper_id):
        """{chunk_id: (content_hash, vector)} for reuse of unchanged chunks."""
        out = {}
        for cid, h, blob in self.db.execute(
                "SELECT chunk_id, content_hash, embedding FROM chunks WHERE paper_id = ?", (paper_id,)):
            out[cid] = (h, np.frombuffer(blob, dtype="<f4").copy())
        return out

    def stats(self):
        meta = dict(self.db.execute("SELECT key, value FROM meta"))
        cfg = json.loads(meta["embedder_config"])
        return {
            "path": str(self.path),
            "papers": self.db.execute("SELECT COUNT(*) FROM papers").fetchone()[0],
            "chunks": self.db.execute("SELECT COUNT(*) FROM chunks").fetchone()[0],
            "embedding_model": cfg["name"],
            "model_revision": cfg["revision"],
            "vector_dim": int(meta["dim"]),
            "fingerprint": meta["embedder_fingerprint"],
            "schema_version": meta["schema_version"],
            "created_at": meta["created_at"],
        }

    def front_matter(self, vector, paper_id, limit=3):
        """The paper's opening section (title, authors, abstract): its first `limit`
        chunks in reading order, each with its cosine score against `vector`."""
        q = np.asarray(vector, dtype=np.float32)
        if q.shape != (self.dim,) or not np.isfinite(q).all():
            raise StoreError(f"query vector must have shape ({self.dim},) and finite values")
        q = q / (np.linalg.norm(q) or 1.0)
        rows = self.db.execute(
            "SELECT chunk_id, paper_id, filename, title, section_heading, page_start, page_end, chunk_index, "
            "content_hash, text, embedding FROM chunks WHERE paper_id = ? AND section_heading = "
            "(SELECT section_heading FROM chunks WHERE paper_id = ? ORDER BY chunk_index LIMIT 1) "
            "ORDER BY chunk_index LIMIT ?", (paper_id, paper_id, limit)).fetchall()
        keys = ["chunk_id", "paper_id", "filename", "title", "section_heading", "page_start",
                "page_end", "chunk_index", "content_hash", "text"]
        return [{**dict(zip(keys, r[:-1])), "score": float(np.frombuffer(r[-1], dtype="<f4") @ q)} for r in rows]

    def query(self, vector, top_k=5, paper_ids=None, sections_like=None, page=None, lexical_query=None):
        """Exact cosine search with optional metadata filters. Returns list of dicts.

        With `lexical_query`, candidates are ordered by Reciprocal Rank Fusion of the
        cosine ranking and a BM25 keyword ranking over the same filtered chunks
        (hybrid retrieval). "score" stays the cosine similarity in both modes;
        hybrid rows also carry "lexical_score" and "fused_score".
        """
        q = np.asarray(vector, dtype=np.float32)
        if q.shape != (self.dim,) or not np.isfinite(q).all():
            raise StoreError(f"query vector must have shape ({self.dim},) and finite values")
        q = q / (np.linalg.norm(q) or 1.0)
        where, args = [], []
        if paper_ids:
            where.append(f"paper_id IN ({','.join('?' * len(paper_ids))})")
            args += list(paper_ids)
        if sections_like:
            where.append("section_heading LIKE ?")
            args.append(f"%{sections_like}%")
        if page is not None:
            where.append("page_start <= ? AND page_end >= ?")
            args += [page, page]
        sql = ("SELECT chunk_id, paper_id, filename, title, section_heading, page_start, page_end, "
               "chunk_index, content_hash, text, embedding FROM chunks")
        if where:
            sql += " WHERE " + " AND ".join(where)
        rows = self.db.execute(sql, args).fetchall()
        if not rows:
            return []
        mat = np.vstack([np.frombuffer(r[-1], dtype="<f4") for r in rows])
        if mat.shape[1] != self.dim:
            raise StoreError("stored vector dimension does not match the index")
        scores = mat @ q
        keys = ["chunk_id", "paper_id", "filename", "title", "section_heading", "page_start",
                "page_end", "chunk_index", "content_hash", "text"]
        if lexical_query:
            from . import rag_lexical
            cache = _TOKEN_CACHE
            toks = []
            for r in rows:
                key = (r[0], r[8])          # chunk_id, content_hash
                if key not in cache:
                    cache[key] = rag_lexical.tokenize(r[9])
                toks.append(cache[key])
            lex = rag_lexical.BM25(toks).scores(rag_lexical.tokenize(lexical_query))
            order, fused = rag_lexical.rrf_order([float(x) for x in scores], lex)
            return [{**dict(zip(keys, rows[i][:-1])), "score": float(scores[i]),
                     "lexical_score": round(lex[i], 6), "fused_score": round(fused[i], 8)}
                    for i in order[:top_k]]
        order = np.argsort(-scores, kind="stable")[:top_k]
        return [{**dict(zip(keys, rows[i][:-1])), "score": float(scores[i])} for i in order]
