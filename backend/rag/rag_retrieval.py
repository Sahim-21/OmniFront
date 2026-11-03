"""
Semantic retrieval with deduplication and source attribution.

  retrieve(store, embedder, query, top_k=5, ...)

Flow
  1. validate the query (type, length, must contain a word or number);
  2. embed it with the same embedder the index was built with (the store
     refuses to open with a different embedder fingerprint, and the query
     vector is checked against the index dimension);
  3. fetch top_k * candidate_multiplier candidates, optionally filtered by
     paper_id, section text or page;
  4. drop candidates whose text is largely contained in a higher-ranked
     result (word-trigram containment >= dedup_threshold; identical content
     hashes always count as duplicates), keeping the first top_k survivors;
  5. return each hit with its score and source metadata, plus a citation
     string built only from metadata that is actually present.

A similarity score measures closeness in embedding space. It is not
evidence that a chunk answers the question or that its content is true.
"""

import re
import unicodedata
from dataclasses import asdict, dataclass, field

from . import rag_embeddings

MAX_QUERY_CHARS = 2000
MAX_TOP_K = 50
SCORE_NOTE = ("Similarity scores rank closeness in embedding space; they do not establish "
              "that a passage answers the question or is factually correct.")


class QueryError(ValueError):
    pass


def validate_query(query):
    if not isinstance(query, str):
        raise QueryError("query must be a string")
    cleaned = "".join(ch if unicodedata.category(ch)[0] != "C" or ch in "\t\n" else " " for ch in query)
    cleaned = rag_embeddings.prepare_text(cleaned)
    if not cleaned:
        raise QueryError("query is empty")
    if len(cleaned) > MAX_QUERY_CHARS:
        raise QueryError(f"query is longer than {MAX_QUERY_CHARS} characters")
    if not re.search(r"\w", cleaned):
        raise QueryError("query must contain at least one word or number")
    return cleaned


def _shingles(text, n=3):
    words = re.findall(r"\w+", text.lower())
    if len(words) < n:
        return {" ".join(words)} if words else set()
    return {" ".join(words[i:i + n]) for i in range(len(words) - n + 1)}


def _body(text):
    """Chunk text without its leading heading lines (shared by every chunk of a section)."""
    lines = text.split("\n\n", 1)
    return lines[1] if len(lines) == 2 and lines[0].lstrip().startswith("#") else text


def containment(a, b):
    sa, sb = _shingles(_body(a)), _shingles(_body(b))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / min(len(sa), len(sb))


def _pages(start, end):
    if start is None and end is None:
        return None
    if start == end or end is None:
        return f"p. {start}"
    if start is None:
        return f"p. {end}"
    return f"pp. {start}–{end}"


@dataclass
class Hit:
    rank: int
    score: float
    chunk_id: str
    paper_id: str
    title: object
    filename: object
    section_heading: object
    page_start: object
    page_end: object
    text: str
    citation: str
    citation_complete: bool
    missing_metadata: list = field(default_factory=list)

    def as_dict(self):
        return asdict(self)


def make_citation(row):
    """Citation from available metadata only. Missing fields are named, never invented."""
    missing = [k for k in ("title", "section_heading", "page_start") if row.get(k) in (None, "")]
    title = row.get("title") or f"[untitled: {row['paper_id']}]"
    parts = [title]
    if row.get("filename"):
        parts.append(f"({row['filename']})")
    if row.get("section_heading"):
        parts.append(f"— {row['section_heading']}")
    pages = _pages(row.get("page_start"), row.get("page_end"))
    parts.append(f", {pages}" if pages else ", page unknown")
    return " ".join(parts).replace(" ,", ","), not missing, missing


def retrieve(store, embedder, query, top_k=5, paper_ids=None, sections_like=None, page=None,
             min_score=None, dedup=True, dedup_threshold=0.8, candidate_multiplier=3,
             hybrid=False, max_per_paper=None):
    """Top-k passages for a query.

    hybrid         rank by fusion of embedding similarity and BM25 keywords
    max_per_paper  at most this many passages from one paper (diversity when
                   searching all papers; None = no limit)
    """
    if not isinstance(top_k, int) or not 1 <= top_k <= MAX_TOP_K:
        raise QueryError(f"top_k must be an integer between 1 and {MAX_TOP_K}")
    if embedder.fingerprint != store.fingerprint:
        raise QueryError("query embedder does not match the index embedder")
    cleaned = validate_query(query)
    qv = embedder.embed_query(cleaned)
    if qv.shape != (store.dim,):
        raise QueryError(f"query vector has dimension {qv.shape}, index expects {store.dim}")

    if max_per_paper is not None and (not isinstance(max_per_paper, int) or max_per_paper < 1):
        raise QueryError("max_per_paper must be a positive integer")
    pool = top_k * (candidate_multiplier if dedup else 1)
    if max_per_paper is not None:
        pool = max(pool, top_k * 8)
    candidates = store.query(qv, top_k=pool, paper_ids=paper_ids, sections_like=sections_like, page=page,
                             **({"lexical_query": cleaned} if hybrid else {}))
    kept, per_paper = [], {}
    for row in candidates:
        if min_score is not None and row["score"] < min_score:
            continue
        if max_per_paper is not None and per_paper.get(row["paper_id"], 0) >= max_per_paper:
            continue
        if dedup and any(row["content_hash"] == k["content_hash"]
                         or containment(row["text"], k["text"]) >= dedup_threshold for k in kept):
            continue
        kept.append(row)
        per_paper[row["paper_id"]] = per_paper.get(row["paper_id"], 0) + 1
        if len(kept) == top_k:
            break

    hits = []
    for rank, row in enumerate(kept, start=1):
        citation, complete, missing = make_citation(row)
        hits.append(Hit(rank=rank, score=round(row["score"], 6), chunk_id=row["chunk_id"],
                        paper_id=row["paper_id"], title=row["title"], filename=row["filename"],
                        section_heading=row["section_heading"], page_start=row["page_start"],
                        page_end=row["page_end"], text=row["text"], citation=citation,
                        citation_complete=complete, missing_metadata=missing))
    return hits


ABSTRACT_RE = re.compile(r"\babstract\b", re.I)


def abstract_rows(store, qv, paper_id):
    """Front-matter chunks that hold the abstract: from the first chunk mentioning
    "Abstract" (else the last front-matter chunk) up to two chunks."""
    rows = store.front_matter(qv, paper_id, limit=3)
    if not rows:
        return []
    start = next((i for i, r in enumerate(rows) if ABSTRACT_RE.search(r["text"])), len(rows) - 1)
    return rows[start:start + 2]


def add_abstracts(store, embedder, query, hits, max_papers=3):
    """Append the abstract of each of the first `max_papers` papers in `hits`.

    Abstracts state a paper's headline results (accuracy, dataset, model) that the
    question's best-matching passages often leave out. Added passages come after
    the retrieved ones, are never duplicates of them, and keep their real cosine score.
    """
    if not hits:
        return hits
    qv = embedder.embed_query(validate_query(query))
    papers = list(dict.fromkeys(h.paper_id for h in hits))[:max_papers]
    have = {h.chunk_id for h in hits}
    out = list(hits)
    for pid in papers:
        for row in abstract_rows(store, qv, pid):
            if row["chunk_id"] in have or any(containment(row["text"], h.text) >= 0.8 for h in out):
                continue
            have.add(row["chunk_id"])
            citation, complete, missing = make_citation(row)
            out.append(Hit(rank=len(out) + 1, score=round(row["score"], 6), chunk_id=row["chunk_id"],
                           paper_id=row["paper_id"], title=row["title"], filename=row["filename"],
                           section_heading=row["section_heading"], page_start=row["page_start"],
                           page_end=row["page_end"], text=row["text"], citation=citation,
                           citation_complete=complete, missing_metadata=missing))
    return out


def retrieve_balanced(store, embedder, query, top_k=5, paper_ids=None, with_abstracts=False, **kwargs):
    """Like retrieve(), but when several papers are selected every one of them gets evidence.

    `max_per_paper` (in kwargs) applies only when no paper is selected.
    `with_abstracts` appends each used paper's abstract (see add_abstracts).

    With 0 or 1 selected paper this is exactly retrieve(). With n >= 2 papers,
    each paper contributes its best max(1, ceil(top_k / n)) hits; the merged
    list is ordered by score and re-ranked. A single global top_k would often
    return only the paper most similar to the query and starve the others,
    which breaks comparison questions.
    """
    ids = list(dict.fromkeys(paper_ids or []))
    if ids:
        kwargs.pop("max_per_paper", None)   # the cap is for searching all papers only
    if len(ids) < 2:
        hits = retrieve(store, embedder, query, top_k=top_k, paper_ids=ids or None, **kwargs)
        return add_abstracts(store, embedder, query, hits) if with_abstracts else hits
    per_paper = max(1, -(-top_k // len(ids)))
    merged = []
    for pid in ids:
        merged.extend(retrieve(store, embedder, query, top_k=per_paper, paper_ids=[pid], **kwargs))
    merged.sort(key=lambda h: (-h.score, h.paper_id, h.chunk_id))
    for rank, h in enumerate(merged, start=1):
        h.rank = rank
    return add_abstracts(store, embedder, query, merged, max_papers=len(ids)) if with_abstracts else merged
