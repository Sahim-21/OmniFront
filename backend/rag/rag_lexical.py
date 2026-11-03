"""
Keyword (BM25) scoring and rank fusion for hybrid retrieval. Standard library only.

Embedding search finds passages with similar meaning but is weak on exact
names and numbers ("Visionary Code", "femtocell", "98.15"). BM25 is strong
exactly there. Hybrid retrieval ranks candidates by Reciprocal Rank Fusion
(RRF) of the two rankings:  fused = 1/(k + dense_rank) + 1/(k + bm25_rank),
with k = 60 (Cormack et al., 2009). A passage the keyword ranking does not
match at all gets only its dense term.

Tokens: lowercase words and numbers ("98.15", "zk-snark" -> "zk", "snark",
"zk-snark"), minus a small English stopword list.
"""

import math
import re
from collections import Counter

TOKEN_RE = re.compile(r"[a-z0-9]+(?:[.\-][a-z0-9]+)*")
STOPWORDS = frozenset("""a an and are as at be been but by can could did do does for from had has have how
i if in into is it its may might more most no not of on or our over should so such than that the their
them then there these they this those through to under up was we were what when where which while who
whom why will with would you your about after also between both each during other per same some via
paper study proposed reported report reports use used uses using""".split())
RRF_K = 60


def tokenize(text):
    out = []
    for tok in TOKEN_RE.findall(text.lower()):
        if "-" in tok:
            parts = [p for p in tok.split("-") if p]
            out.extend(p for p in parts if p not in STOPWORDS)
        if tok not in STOPWORDS:
            out.append(tok)
    return out


class BM25:
    """BM25 over a fixed list of documents (k1=1.5, b=0.75)."""

    def __init__(self, docs_tokens, k1=1.5, b=0.75):
        self.k1, self.b = k1, b
        self.tf = [Counter(t) for t in docs_tokens]
        self.len = [len(t) for t in docs_tokens]
        self.avg = (sum(self.len) / len(self.len)) if self.len else 0.0
        df = Counter()
        for tf in self.tf:
            df.update(tf.keys())
        n = len(self.tf)
        self.idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}

    def scores(self, query_tokens):
        terms = [t for t in dict.fromkeys(query_tokens) if t in self.idf]
        out = []
        for tf, dl in zip(self.tf, self.len):
            s = 0.0
            norm = self.k1 * (1 - self.b + self.b * (dl / self.avg if self.avg else 0))
            for t in terms:
                f = tf.get(t)
                if f:
                    s += self.idf[t] * f * (self.k1 + 1) / (f + norm)
            out.append(s)
        return out


def rrf_order(dense_scores, lexical_scores, k=RRF_K):
    """Indices ordered by fused RRF score; ties broken by dense score, then index."""
    n = len(dense_scores)
    dense_rank = {i: r for r, i in enumerate(sorted(range(n), key=lambda i: (-dense_scores[i], i)), start=1)}
    matched = [i for i in range(n) if lexical_scores[i] > 0]
    lex_rank = {i: r for r, i in enumerate(sorted(matched, key=lambda i: (-lexical_scores[i], i)), start=1)}
    fused = [1.0 / (k + dense_rank[i]) + (1.0 / (k + lex_rank[i]) if i in lex_rank else 0.0) for i in range(n)]
    return sorted(range(n), key=lambda i: (-fused[i], -dense_scores[i], i)), fused
