"""Finds the evidence for a question, using the IEEE RAG pipeline's own retrieval settings."""

import threading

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


class RagEngine:
    def __init__(self, settings):
        self.settings = settings
        self._embedder = None
        self._lock = threading.Lock()

    def _get_embedder(self):
        with self._lock:
            if self._embedder is None:
                try:
                    self._embedder = rag_embeddings.OllamaEmbedder(
                        model=self.settings.embed_model, host=self.settings.ollama_host
                    )
                except rag_embeddings.EmbeddingError as exc:
                    raise RagUnavailable(
                        f"The search model ({self.settings.embed_model}) isn't available. "
                        "Make sure Ollama is running and the model is downloaded."
                    ) from exc
            return self._embedder

    def evidence(self, question):
        """Returns the evidence list (rag_answer.Evidence) for a question; may be empty."""
        if not self.settings.rag_index_path.is_file():
            raise RagUnavailable("The paper index is missing. Reinstall OmniFront or rebuild the index.")
        embedder = self._get_embedder()
        try:
            with rag_store.VectorStore(self.settings.rag_index_path, embedder.config()) as store:
                hits = rag_retrieval.retrieve_balanced(
                    store, embedder, question, top_k=TOP_K, hybrid=True,
                    max_per_paper=MAX_PER_PAPER, with_abstracts=True,
                )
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
        insufficient, _cited, sources, warnings = rag_answer.check_answer(answer, evidence)
        if insufficient:
            return "insufficient_evidence", rag_answer.INSUFFICIENT_MESSAGE, [], []
        titles = {e.id: e.title for e in evidence}
        for s in sources:
            s["title"] = titles.get(s["id"])
        return ("answered_with_warnings" if warnings else "answered"), answer, sources, warnings
