import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.indexer import NO_TEXT
from app.main import create_app
from app.rag_engine import RagEngine, user_index_path
from rag import rag_chunking, rag_embeddings, rag_retrieval, rag_store

PAPER = """# HeartGuard: A Hard Voting Ensemble

**[Page 1]**

## Abstract

HeartGuard predicts cardiovascular disease with a hard voting ensemble of seven classifiers.

**[Page 3]**

## III. Methodology

The ensemble combines Logistic Regression, SVM, Random Forest, KNN, Gradient Boosting,
Extra Trees and XGBoost. Hard voting picks the class most classifiers agree on.
"""

NOTES = """Quarterly maintenance notes for the turbine plant.

The coolant pump in hall B must be replaced every eighteen months. The last replacement of the
coolant pump happened in March, so the next coolant pump replacement is due in September.
"""


def text_pdf(lines):
    """A small valid PDF whose single page shows `lines` as real text."""
    ops = ["BT", "/F1 12 Tf", "72 720 Td", "14 TL"]
    for line in lines:
        ops.append("(" + line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ") Tj T*")
    ops.append("ET")
    stream = "\n".join(ops).encode("latin-1") if lines else b""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


class MockRag(RagEngine):
    """The real engine, with the pipeline's deterministic mock embedder instead of Ollama."""

    def __init__(self, settings, broken=False):
        super().__init__(settings)
        self.broken = broken

    def _make_embedder(self):
        if self.broken:
            raise rag_embeddings.EmbeddingError("connection refused")
        return rag_embeddings.MockEmbedder(dim=64)


class NoOllama:
    async def installed_models(self):
        return set()


def build_paper_index(path):
    embedder = rag_embeddings.MockEmbedder(dim=64)
    chunks, _ = rag_chunking.chunk_document("heartguard", "heartguard.md", PAPER, "sha-paper")
    vectors = embedder.embed_documents([c["text"] for c in chunks])
    with rag_store.VectorStore(path, embedder.config()) as store:
        store.replace_paper({"paper_id": "heartguard", "filename": "heartguard.md",
                             "title": "HeartGuard: A Hard Voting Ensemble", "source_sha256": "sha-paper"},
                            chunks, vectors)


@pytest.fixture
def settings(tmp_path):
    s = Settings(db_path=tmp_path / "t.db", allowed_hosts=["testserver"], index_inline=True,
                 rag_index_path=tmp_path / "papers.sqlite", uploads_dir=tmp_path / "uploads",
                 user_index_dir=tmp_path / "user_indexes", max_upload_mb=1)
    build_paper_index(s.rag_index_path)
    return s


def login(app, email):
    client = TestClient(app)
    r = client.post("/auth/signup", json={"email": email, "password": "secret123"})
    client.headers["Authorization"] = f"Bearer {r.json()['token']}"
    return client


@pytest.fixture
def env(settings):
    rag = MockRag(settings)
    app = create_app(settings, ollama=NoOllama(), rag=rag)
    return {"app": app, "rag": rag, "settings": settings, "client": login(app, "ana@example.com")}


def upload(client, name, data, content_type="application/octet-stream"):
    return client.post("/documents", files={"file": (name, data, content_type)})


def user_id(settings, email):
    db = sqlite3.connect(settings.db_path)
    return db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()[0]


# ---------------------------------------------------------------- upload and indexing

def test_text_file_is_indexed(env):
    r = upload(env["client"], "notes.txt", NOTES.encode())
    assert r.status_code == 201
    doc = r.json()["document"]
    assert doc["name"] == "notes.txt" and doc["sizeBytes"] == len(NOTES.encode())
    listed = env["client"].get("/documents").json()["documents"]
    assert len(listed) == 1
    assert listed[0]["status"] == "ready" and listed[0]["chunks"] >= 1 and listed[0]["error"] is None


def test_pdf_is_indexed_with_pages(env):
    pdf = text_pdf(["Turbine maintenance manual.", "The coolant pump in hall B is replaced every eighteen months."])
    doc = upload(env["client"], "manual.pdf", pdf, "application/pdf").json()["document"]
    stored = env["client"].get("/documents").json()["documents"][0]
    assert stored["id"] == doc["id"]
    assert stored["status"] == "ready", stored["error"]
    assert stored["pages"] == 1
    hits = rag_store.VectorStore(user_index_path(env["settings"], user_id(env["settings"], "ana@example.com")),
                                 rag_embeddings.MockEmbedder(dim=64).config())
    try:
        assert hits.paper_ids() == [doc["id"]]
    finally:
        hits.close()


def test_pdf_without_text_fails_with_a_clear_reason(env):
    upload(env["client"], "scan.pdf", text_pdf([]), "application/pdf")
    doc = env["client"].get("/documents").json()["documents"][0]
    assert doc["status"] == "failed" and doc["error"] == NO_TEXT


def test_indexing_fails_cleanly_when_the_search_model_is_missing(settings):
    app = create_app(settings, ollama=NoOllama(), rag=MockRag(settings, broken=True))
    client = login(app, "ana@example.com")
    upload(client, "notes.txt", NOTES.encode())
    doc = client.get("/documents").json()["documents"][0]
    assert doc["status"] == "failed" and "search model" in doc["error"]


@pytest.mark.parametrize("name,data,status,error", [
    ("slides.pptx", b"PK\x03\x04", 415, "Only PDF, .txt and .md files can be added."),
    ("fake.pdf", b"hello, not a pdf", 415, "That file isn't a valid PDF."),
    ("empty.txt", b"", 400, "That file is empty."),
    ("latin.txt", "café".encode("latin-1"), 415, "Text files must be saved as UTF-8."),
    ("big.txt", b"a" * (1024 * 1024 + 1), 413, "Files can be at most 1 MB."),
])
def test_upload_is_validated_on_the_server(env, name, data, status, error):
    r = upload(env["client"], name, data)
    assert r.status_code == status and r.json() == {"error": error}
    assert env["client"].get("/documents").json() == {"documents": []}


def test_same_file_twice_is_rejected(env):
    assert upload(env["client"], "notes.txt", NOTES.encode()).status_code == 201
    r = upload(env["client"], "copy.txt", NOTES.encode())
    assert r.status_code == 409 and r.json() == {"error": "This file is already in your documents."}
    # Another user may upload the same file.
    assert upload(login(env["app"], "ben@example.com"), "notes.txt", NOTES.encode()).status_code == 201


def test_file_name_cannot_escape_the_uploads_folder(env):
    doc = upload(env["client"], "..\\..\\evil.txt", NOTES.encode()).json()["document"]
    assert doc["name"] == "evil.txt"
    files = list(env["settings"].uploads_dir.rglob("*"))
    assert all(env["settings"].uploads_dir in f.parents for f in files)


# ---------------------------------------------------------------- delete and privacy

def test_delete_removes_file_row_and_chunks(env):
    doc = upload(env["client"], "notes.txt", NOTES.encode()).json()["document"]
    uid = user_id(env["settings"], "ana@example.com")
    assert len(list((env["settings"].uploads_dir / str(uid)).iterdir())) == 1
    assert env["client"].delete(f"/documents/{doc['id']}").json() == {"ok": True}
    assert env["client"].get("/documents").json() == {"documents": []}
    assert list((env["settings"].uploads_dir / str(uid)).iterdir()) == []
    db = sqlite3.connect(user_index_path(env["settings"], uid))
    assert db.execute("SELECT COUNT(*) FROM chunks").fetchone()[0] == 0


def test_documents_are_private(env):
    doc = upload(env["client"], "notes.txt", NOTES.encode()).json()["document"]
    ben = login(env["app"], "ben@example.com")
    assert ben.get("/documents").json() == {"documents": []}
    assert ben.delete(f"/documents/{doc['id']}").status_code == 404
    assert len(env["client"].get("/documents").json()["documents"]) == 1


# ---------------------------------------------------------------- retrieval

def test_answers_search_the_users_documents_too(env):
    upload(env["client"], "notes.txt", NOTES.encode())
    uid = user_id(env["settings"], "ana@example.com")
    ev = env["rag"].evidence("When is the coolant pump replacement due?", uid)
    assert ev and ev[0].title == "notes"          # the user's file is the best match
    login(env["app"], "ben@example.com")   # a second user with no documents
    ben_id = user_id(env["settings"], "ben@example.com")
    ben_ev = env["rag"].evidence("When is the coolant pump replacement due?", ben_id)
    assert all(e.title != "notes" for e in ben_ev)   # never another user's files


def test_without_documents_retrieval_is_unchanged(env):
    uid = user_id(env["settings"], "ana@example.com")
    question = "Which classifiers does the ensemble combine?"
    ours = env["rag"].evidence(question, uid)
    embedder = rag_embeddings.MockEmbedder(dim=64)
    with rag_store.VectorStore(env["settings"].rag_index_path, embedder.config()) as store:
        hits = rag_retrieval.retrieve_balanced(store, embedder, question, top_k=6, hybrid=True,
                                               max_per_paper=3, with_abstracts=True)
    assert [e.chunk_id for e in ours] == [h.chunk_id for h in hits]


def test_paper_abstracts_are_still_added_when_documents_exist(env):
    upload(env["client"], "notes.txt", NOTES.encode())
    uid = user_id(env["settings"], "ana@example.com")
    ev = env["rag"].evidence("Which classifiers does the HeartGuard ensemble combine?", uid)
    assert any(e.paper_id == "heartguard" for e in ev)


# ---------------------------------------------------------------- stats and restarts

def test_index_stats(env):
    before = env["client"].get("/index/stats").json()
    assert before["papers"] == 1 and before["paperChunks"] >= 1
    assert before["embeddingModel"] == "mock-hash-bow" and before["dimensions"] == 64
    assert before["documents"] == 0 and before["documentChunks"] == 0
    upload(env["client"], "notes.txt", NOTES.encode())
    after = env["client"].get("/index/stats").json()
    assert after["documents"] == 1 and after["documentChunks"] >= 1


def test_documents_left_indexing_are_resumed_at_startup(env):
    upload(env["client"], "notes.txt", NOTES.encode())
    db = sqlite3.connect(env["settings"].db_path)
    db.execute("UPDATE documents SET status = 'indexing', chunks = NULL")
    db.commit()
    create_app(env["settings"], ollama=NoOllama(), rag=MockRag(env["settings"]))   # next start
    status, chunks = db.execute("SELECT status, chunks FROM documents").fetchone()
    assert status == "ready" and chunks >= 1
