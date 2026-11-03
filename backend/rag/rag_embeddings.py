"""
Embedding backends for the RAG index.

Every embedder exposes the same interface:

  name, revision, dim, normalization
  fingerprint                       -> identity stored in the index; vectors made
                                       with a different fingerprint are never mixed
  embed_documents(list[str])        -> float32 array (n, dim), L2-normalised
  embed_query(str)                  -> float32 array (dim,), L2-normalised

Input text is prepared identically for indexing and querying
(`prepare_text`: Unicode NFC + whitespace collapse), and every vector is
validated (shape, finite values, non-zero norm) before use.

Backends
  MockEmbedder   Deterministic feature-hashing bag-of-words. No model, no
                 network. Used for tests and for exercising the pipeline
                 before a real model is approved. Similarity is lexical
                 only; it is NOT a semantic model.
  OllamaEmbedder Calls a local Ollama server (default http://127.0.0.1:11434)
                 over HTTP. Requires the model to be pulled first, e.g.
                 `ollama pull nomic-embed-text`. Refuses non-local hosts
                 unless allow_remote=True, so documents are never sent to
                 an external service by accident. Not yet verified live:
                 no embedding model is installed on this machine.
"""

import hashlib
import json
import re
import time
import unicodedata
import urllib.error
import urllib.request
from urllib.parse import urlparse

import numpy as np

PREP_VERSION = "nfc-ws1"
_WORD = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")


class EmbeddingError(Exception):
    pass


def prepare_text(text):
    text = unicodedata.normalize("NFC", text)
    return re.sub(r"\s+", " ", text).strip()


def validate_vectors(vectors, dim, expected_rows=None):
    arr = np.asarray(vectors, dtype=np.float32)
    if arr.ndim != 2 or arr.shape[1] != dim:
        raise EmbeddingError(f"expected vectors of shape (n, {dim}), got {arr.shape}")
    if expected_rows is not None and arr.shape[0] != expected_rows:
        raise EmbeddingError(f"expected {expected_rows} vectors, got {arr.shape[0]}")
    if not np.isfinite(arr).all():
        raise EmbeddingError("embedding contains NaN or infinite values")
    norms = np.linalg.norm(arr, axis=1)
    if (norms == 0).any():
        raise EmbeddingError("embedding has zero norm")
    return arr / norms[:, None]


class _Base:
    normalization = "l2"
    name = revision = ""
    dim = 0

    @property
    def fingerprint(self):
        return f"{self.name}@{self.revision}|dim={self.dim}|norm={self.normalization}|prep={PREP_VERSION}"

    def config(self):
        return {"name": self.name, "revision": self.revision, "dim": self.dim,
                "normalization": self.normalization, "prep_version": PREP_VERSION,
                "fingerprint": self.fingerprint}

    def embed_documents(self, texts):
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        raw = self._embed([prepare_text(t) for t in texts], kind="document")
        return validate_vectors(raw, self.dim, expected_rows=len(texts))

    def embed_query(self, text):
        text = prepare_text(text)
        if not text:
            raise EmbeddingError("empty query")
        return validate_vectors(self._embed([text], kind="query"), self.dim, expected_rows=1)[0]


class MockEmbedder(_Base):
    """Deterministic signed feature hashing of lowercase word unigrams + bigrams."""

    name = "mock-hash-bow"
    revision = "1"

    def __init__(self, dim=256):
        if dim < 8:
            raise ValueError("dim must be >= 8")
        self.dim = dim

    def _embed(self, texts, kind):
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row, text in enumerate(texts):
            words = _WORD.findall(text.lower())
            feats = words + [f"{a} {b}" for a, b in zip(words, words[1:])]
            for f in feats:
                h = hashlib.sha256(f.encode("utf-8")).digest()
                idx = int.from_bytes(h[:4], "little") % self.dim
                out[row, idx] += 1.0 if h[4] & 1 else -1.0
            if not feats:
                out[row, 0] = 1.0  # defined vector for text without words
        return out


class OllamaEmbedder(_Base):
    """Local Ollama embeddings via POST /api/embed (batched)."""

    PREFIXES = {"nomic-embed-text": {"document": "search_document: ", "query": "search_query: "}}

    def __init__(self, model="nomic-embed-text", host="http://127.0.0.1:11434",
                 timeout=120, allow_remote=False, transport=None):
        parsed = urlparse(host)
        if parsed.hostname not in ("127.0.0.1", "localhost", "::1") and not allow_remote:
            raise EmbeddingError(f"refusing non-local embedding host {host!r} (set allow_remote=True explicitly)")
        self.model, self.host, self.timeout = model, host.rstrip("/"), timeout
        self._transport = transport or self._http
        self.name = f"ollama/{model}"
        self.revision = self._model_digest()
        probe = self._embed(["dimension probe"], kind="query")
        self.dim = len(probe[0]) if probe and probe[0] else 0
        if self.dim == 0:
            raise EmbeddingError("Ollama returned an empty embedding")
        validate_vectors(probe, self.dim, expected_rows=1)

    def _http(self, path, payload=None):
        req = urllib.request.Request(
            self.host + path,
            data=None if payload is None else json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="GET" if payload is None else "POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise EmbeddingError(f"Ollama request {path} failed: {exc}") from exc

    def _model_digest(self):
        tags = self._transport("/api/tags")
        for m in tags.get("models", []):
            if m.get("name", "").split(":")[0] == self.model.split(":")[0]:
                return m.get("digest", "unknown")
        raise EmbeddingError(f"model {self.model!r} is not installed in Ollama; run: ollama pull {self.model}")

    def _embed(self, texts, kind):
        prefix = self.PREFIXES.get(self.model.split(":")[0], {}).get(kind, "")
        resp = self._transport("/api/embed", {"model": self.model, "input": [prefix + t for t in texts]})
        vecs = resp.get("embeddings")
        if not isinstance(vecs, list) or len(vecs) != len(texts):
            raise EmbeddingError("Ollama returned an unexpected embeddings payload")
        return vecs


def embed_in_batches(embedder, texts, batch_size=32, retries=2, backoff=1.0):
    """Embed texts batch by batch; retry a failing batch, then raise."""
    out = []
    for start in range(0, len(texts), batch_size):
        batch = texts[start:start + batch_size]
        for attempt in range(retries + 1):
            try:
                out.append(embedder.embed_documents(batch))
                break
            except EmbeddingError:
                if attempt == retries:
                    raise
                time.sleep(backoff * (attempt + 1))
    return np.vstack(out) if out else np.zeros((0, embedder.dim), dtype=np.float32)


def make_embedder(kind, **kwargs):
    if kind == "mock":
        return MockEmbedder(dim=kwargs.get("dim", 256))
    if kind == "ollama":
        return OllamaEmbedder(model=kwargs.get("model", "nomic-embed-text"),
                              host=kwargs.get("host", "http://127.0.0.1:11434"))
    raise ValueError(f"unknown embedder {kind!r}")
