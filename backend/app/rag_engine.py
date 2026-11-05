"""Finds the evidence for a question, using the IEEE RAG pipeline's own retrieval settings."""

import sqlite3
import threading
from pathlib import Path

from rag import rag_answer, rag_embeddings, rag_retrieval, rag_store

# Same values as ieee_project's rag_app.py / rag_cli.py, which scored 17/20 on its evaluation.
TOP_K = 6
MAX_PER_PAPER = 3
MAX_EVIDENCE_CHARS = 11000
LLM_OPTIONS = {"temperature": 0.0, "num_ctx": 8192, "seed": 42}


class RagUnavailable(Exception):
    """The paper index or the embedding model can't be used right now (user-safe message)."""


class InvalidQuestion(Exception):
    """The question was rejected by retrieval's own checks (user-safe message)."""


def user_index_path(settings, user_id) -> Path:
    """Each user's uploaded documents live in their own index file."""
    return Path(settings.user_index_dir) / f"{int(user_id)}.sqlite"


def _ends_with_refusal(answer) -> bool:
    """True when the reply's last line gives the refusal code, e.g. "Answer: INSUFFICIENT_EVIDENCE."

    The prompt asks for the code at the start, and rag_answer only checks there. Some small models
    (Ministral 3 3B, Llama 3.2 3B) explain first and put the code last; without this the user sees
    the raw code. Callers only use it for replies that cite nothing, so a cited partial answer that
    happens to end with the code is still shown.
    """
    lines = [line for line in answer.splitlines() if line.strip()]
    return bool(lines) and rag_answer.INSUFFICIENT in lines[-1].upper()


def _has_documents(path: Path) -> bool:
    if not path.is_file():
        return False
    conn = sqlite3.connect(path)
    try:
        return conn.execute("SELECT 1 FROM chunks LIMIT 1").fetchone() is not None
    except sqlite3.Error:
        return False
    finally:
        conn.close()


class RagEngine:
    def __init__(self, settings):
        self.settings = settings
        self._embedder = None
        self._lock = threading.Lock()

    def _make_embedder(self):
        return rag_embeddings.OllamaEmbedder(model=self.settings.embed_model, host=self.settings.ollama_host)

    def get_embedder(self):
        with self._lock:
            if self._embedder is None:
                try:
                    self._embedder = self._make_embedder()
                except rag_embeddings.EmbeddingError as exc:
                    raise RagUnavailable(
                        f"The search model ({self.settings.embed_model}) isn't available. "
                        "Make sure Ollama is running and the model is downloaded."
                    ) from exc
            return self._embedder

    def evidence(self, question, user_id=None, index_path=None):
        """Returns the evidence list (rag_answer.Evidence) for a question; may be empty.

        `index_path` is the chosen domain's search index (default: the IEEE paper index).
        Without uploaded documents this is exactly the IEEE pipeline's retrieval. With them,
        the best passages from the papers and from the user's documents compete on score.
        """
        index_path = Path(index_path or self.settings.rag_index_path)
        if not index_path.is_file():
            raise RagUnavailable("The paper index is missing. Reinstall OmniRAG or rebuild the index.")
        embedder = self.get_embedder()
        own = user_index_path(self.settings, user_id) if user_id is not None else None
        try:
            with rag_store.VectorStore(index_path, embedder.config()) as papers:
                if own is None or not _has_documents(own):
                    hits = rag_retrieval.retrieve_balanced(
                        papers, embedder, question, top_k=TOP_K, hybrid=True,
                        max_per_paper=MAX_PER_PAPER, with_abstracts=True,
                    )
                else:
                    paper_hits = rag_retrieval.retrieve_balanced(
                        papers, embedder, question, top_k=TOP_K, hybrid=True,
                        max_per_paper=MAX_PER_PAPER, with_abstracts=False,
                    )
                    with rag_store.VectorStore(own, embedder.config()) as docs:
                        doc_hits = rag_retrieval.retrieve(
                            docs, embedder, question, top_k=TOP_K, hybrid=True, max_per_paper=MAX_PER_PAPER,
                        )
                    merged = sorted(paper_hits + doc_hits, key=lambda h: (-h.score, h.chunk_id))[:TOP_K]
                    for rank, h in enumerate(merged, start=1):
                        h.rank = rank
                    # Abstracts exist only for the IEEE papers; add them for the papers that made the cut.
                    from_papers = {id(h) for h in paper_hits}
                    used = [h for h in merged if id(h) in from_papers]
                    extra = rag_retrieval.add_abstracts(papers, embedder, question, used)[len(used):]
                    hits = merged + extra
        except rag_retrieval.QueryError as exc:
            raise InvalidQuestion(f"That question can't be searched: {exc}") from exc
        except rag_store.IncompatibleIndexError as exc:
            raise RagUnavailable("The paper index was built with a different search model.") from exc
        except rag_embeddings.EmbeddingError as exc:
            raise RagUnavailable("The search model stopped responding. Check that Ollama is running.") from exc
        return rag_answer.build_evidence(hits, max_evidence_chars=MAX_EVIDENCE_CHARS)

    @staticmethod
    def messages(question, evidence):
        return [
            {"role": "system", "content": rag_answer.SYSTEM_PROMPT},
            {"role": "user", "content": rag_answer.build_prompt(question, evidence)},
        ]

    @staticmethod
    def check(answer, evidence):
        """Citation check. Returns (status, final_text, sources, warnings)."""
        insufficient, cited, sources, warnings = rag_answer.check_answer(answer, evidence)
        if not insufficient and not cited and _ends_with_refusal(answer):
            insufficient = True
        if insufficient:
            return "insufficient_evidence", rag_answer.INSUFFICIENT_MESSAGE, [], []
        titles = {e.id: e.title for e in evidence}
        for s in sources:
            s["title"] = titles.get(s["id"])
        return ("answered_with_warnings" if warnings else "answered"), answer, sources, warnings
