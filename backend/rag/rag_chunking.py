"""
Deterministic, section-aware Markdown chunking for the RAG index.

Pipeline: Markdown text -> blocks -> sections -> chunks.

Blocks
  heading, page marker (`**[Page N]**` or `[Page N of M · printed p. X]`),
  fenced code, display math ($$ ... $$ or \\[ ... \\]), table (consecutive
  `|` lines, or an HTML <table> ... </table> block as written by olmOCR),
  reference entry (`[n] ...` / `- [n] ...` / `［n］ ...`), list item,
  placeholder (`<!-- image -->`, `<!-- formula-not-decoded -->`), paragraph.

Rules
  * A heading starts a new section; every chunk of a section starts with
    that section's heading lines, so headings stay attached to their text.
  * Tables, equations, code blocks, reference entries and list items are
    atomic: never split. One that alone exceeds max_tokens becomes its own
    chunk flagged "oversized" and is reported for review.
  * Paragraphs larger than max_tokens are split at sentence boundaries;
    a single sentence larger than max_tokens is split by words and flagged
    "hard_split". No text is dropped.
  * Overlap repeats trailing *paragraph* sentences (never tables, equations,
    code or references) into the next chunk of the same section only.
  * A final chunk smaller than min_tokens is merged into the previous chunk
    of the same section when the result stays within max_tokens + min_tokens.
  * Page markers set page_start/page_end; a marker that falls inside a
    chunk is kept inline so evidence stays traceable to the PDF page.
  * Placeholders carry no text; they are excluded from chunk text and
    reported. Headings with no content are reported, not silently dropped.

Token counting
  No tokenizer for the target embedding model is installed, so token counts
  use the documented fallback "approx_chars_div_4": ceil(len(text) / 4).
  It is a heuristic (roughly 1 token per 4 characters of English); the
  counter is recorded in every chunk so a later change is detectable.

The input Markdown is only read, never modified.
"""

import hashlib
import json
import math
import re
from dataclasses import asdict, dataclass, field

CHUNKER_VERSION = "1.1.0"
TOKEN_COUNTER = "approx_chars_div_4"

PAGE_RE = re.compile(r"^\s*\*{0,2}\[Page\s+(\d+)(?:\s+of\s+\d+[^\]]*)?\]\*{0,2}\s*$")
HEADING_RE = re.compile(r"^(#{1,6})\s+(\S.*?)\s*#*\s*$")
FENCE_RE = re.compile(r"^\s*(```|~~~)")
REF_RE = re.compile(r"^\s*(?:[-*]\s+)?(?:\[\d+\]|［\d+］)\s*\S")
LIST_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\S")
HTML_TABLE_START = re.compile(r"^\s*<table\b", re.I)
PLACEHOLDER_RE = re.compile(r"^\s*<!--\s*(image|formula-not-decoded)\s*-->\s*$")
SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\[(\"'])")
ATOMIC = {"table", "math", "code", "reference", "list"}


def approx_tokens(text):
    text = text.strip()
    return math.ceil(len(text) / 4) if text else 0


@dataclass(frozen=True)
class ChunkConfig:
    max_tokens: int = 400
    overlap_tokens: int = 50
    min_tokens: int = 40

    def __post_init__(self):
        if self.max_tokens < 50:
            raise ValueError("max_tokens must be >= 50")
        if not 0 <= self.overlap_tokens <= self.max_tokens // 2:
            raise ValueError("overlap_tokens must be between 0 and max_tokens // 2")
        if not 0 <= self.min_tokens < self.max_tokens:
            raise ValueError("min_tokens must be between 0 and max_tokens - 1")

    def as_dict(self):
        return {**asdict(self), "token_counter": TOKEN_COUNTER, "chunker_version": CHUNKER_VERSION}

    def key(self):
        blob = json.dumps(self.as_dict(), sort_keys=True).encode("utf-8")
        return hashlib.sha256(blob).hexdigest()[:8]


@dataclass
class Block:
    kind: str
    text: str
    line_start: int
    line_end: int
    page: object = None
    level: int = 0
    flags: list = field(default_factory=list)


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

def _starts_block(line):
    return bool(
        not line.strip()
        or PAGE_RE.match(line) or HEADING_RE.match(line) or FENCE_RE.match(line)
        or line.strip().startswith("$$") or line.strip().startswith("\\[")
        or line.lstrip().startswith("|") or HTML_TABLE_START.match(line)
        or REF_RE.match(line) or LIST_RE.match(line) or PLACEHOLDER_RE.match(line)
    )


def parse_blocks(markdown):
    lines = markdown.splitlines()
    blocks, page, i, n = [], None, 0, len(lines)
    while i < n:
        line = lines[i]
        stripped = line.strip()
        start = i + 1  # 1-based line numbers
        if not stripped:
            i += 1
            continue
        m = PAGE_RE.match(line)
        if m:
            page = int(m.group(1))
            blocks.append(Block("page", stripped, start, start, page))
            i += 1
            continue
        if FENCE_RE.match(line):
            fence = FENCE_RE.match(line).group(1)
            j = i + 1
            while j < n and not lines[j].strip().startswith(fence):
                j += 1
            flags = [] if j < n else ["unterminated_fence"]
            end = min(j, n - 1)
            blocks.append(Block("code", "\n".join(lines[i:end + 1]), start, end + 1, page, flags=flags))
            i = end + 1
            continue
        if stripped.startswith("$$"):
            if stripped.count("$$") >= 2 and len(stripped) > 2:
                blocks.append(Block("math", line, start, start, page))
                i += 1
                continue
            j = i + 1
            while j < n and "$$" not in lines[j]:
                j += 1
            flags = [] if j < n else ["unterminated_math"]
            end = min(j, n - 1)
            blocks.append(Block("math", "\n".join(lines[i:end + 1]), start, end + 1, page, flags=flags))
            i = end + 1
            continue
        if stripped.startswith("\\["):
            j = i
            while j < n and "\\]" not in lines[j]:
                j += 1
            flags = [] if j < n else ["unterminated_math"]
            end = min(j, n - 1)
            blocks.append(Block("math", "\n".join(lines[i:end + 1]), start, end + 1, page, flags=flags))
            i = end + 1
            continue
        if HTML_TABLE_START.match(line):
            j = i
            while j < n and "</table>" not in lines[j].lower():
                j += 1
            flags = [] if j < n else ["unterminated_table"]
            end = min(j, n - 1)
            blocks.append(Block("table", "\n".join(lines[i:end + 1]), start, end + 1, page, flags=flags))
            i = end + 1
            continue
        m = HEADING_RE.match(line)
        if m:
            blocks.append(Block("heading", line.rstrip(), start, start, page, level=len(m.group(1))))
            i += 1
            continue
        if line.lstrip().startswith("|"):
            j = i
            while j < n and lines[j].lstrip().startswith("|"):
                j += 1
            blocks.append(Block("table", "\n".join(lines[i:j]), start, j, page))
            i = j
            continue
        if PLACEHOLDER_RE.match(line):
            blocks.append(Block("placeholder", stripped, start, start, page))
            i += 1
            continue
        kind = "reference" if REF_RE.match(line) else "list" if LIST_RE.match(line) else "paragraph"
        j = i + 1
        while j < n and not _starts_block(lines[j]):
            j += 1
        blocks.append(Block(kind, "\n".join(lines[i:j]), start, j, page))
        i = j
    return blocks


# ---------------------------------------------------------------------------
# Chunking
# ---------------------------------------------------------------------------

@dataclass
class _Piece:
    kind: str
    text: str
    line_start: int
    line_end: int
    page: object
    flags: list


def _split_oversized(block, config, review):
    """Split a block into pieces no larger than max_tokens where allowed."""
    tokens = approx_tokens(block.text)
    if tokens <= config.max_tokens or block.kind not in ("paragraph",):
        flags = list(block.flags)
        if tokens > config.max_tokens:
            flags.append("oversized")
            review.append({"type": "oversized_atomic_block", "kind": block.kind,
                           "line_start": block.line_start, "line_end": block.line_end,
                           "tokens": tokens})
        return [_Piece(block.kind, block.text, block.line_start, block.line_end, block.page, flags)]

    pieces = []
    for sentence in SENTENCE_SPLIT.split(block.text):
        if approx_tokens(sentence) <= config.max_tokens:
            pieces.append(_Piece("sentence", sentence, block.line_start, block.line_end, block.page, []))
            continue
        words, buf = sentence.split(), []
        for w in words:
            if buf and approx_tokens(" ".join(buf + [w])) > config.max_tokens:
                pieces.append(_Piece("sentence", " ".join(buf), block.line_start, block.line_end, block.page, ["hard_split"]))
                buf = []
            buf.append(w)
        if buf:
            pieces.append(_Piece("sentence", " ".join(buf), block.line_start, block.line_end, block.page, ["hard_split"]))
        review.append({"type": "hard_split_sentence", "line_start": block.line_start,
                       "line_end": block.line_end, "tokens": approx_tokens(sentence)})
    return pieces


def _overlap_tail(pieces, budget):
    """Trailing paragraph/sentence text up to `budget` tokens (never atomic blocks)."""
    if budget <= 0:
        return []
    tail = []
    for p in reversed(pieces):
        if p.kind not in ("paragraph", "sentence"):
            break
        sentences = SENTENCE_SPLIT.split(p.text)
        taken = []
        for s in reversed(sentences):
            if approx_tokens(" ".join([s] + taken)) > budget:
                break
            taken.insert(0, s)
        if taken:
            tail.insert(0, _Piece("overlap", " ".join(taken), p.line_start, p.line_end, p.page, ["overlap"]))
        if len(taken) < len(sentences):
            break
        budget -= approx_tokens(" ".join(taken))
    return tail


def _section_label(stack, title):
    path = [text for level, text, _ in stack if not (level == 1 and text == title)]
    if path:
        return " > ".join(path)
    return title or "(no heading)"


def _header_text(stack, title):
    lines = [raw for level, text, raw in stack if not (level == 1 and text == title)]
    if not lines and title:
        lines = [raw for level, text, raw in stack if level == 1]
    return "\n".join(lines)


def chunk_document(paper_id, filename, markdown, source_sha256, config=ChunkConfig()):
    """Return (chunks, review_items). Pure function; `markdown` is not modified."""
    blocks = parse_blocks(markdown)
    review = []
    title = next((HEADING_RE.match(b.text).group(2).strip() for b in blocks
                  if b.kind == "heading" and b.level == 1), None)

    sections, stack, current = [], [], None
    for b in blocks:
        if b.kind == "heading":
            text = HEADING_RE.match(b.text).group(2).strip()
            if current and current["body"]:
                sections.append(current)
            elif current and current["heading_line"] and stack and stack[-1][0] >= b.level:
                # A heading with no body that is not a parent of this heading
                # would vanish from every section path: report it.
                review.append({"type": "heading_without_content", "section": current["label"],
                               "line_start": current["heading_line"]})
            while stack and stack[-1][0] >= b.level:
                stack.pop()
            stack.append((b.level, text, b.text))
            current = {"label": _section_label(stack, title), "header": _header_text(stack, title),
                       "heading_line": b.line_start, "body": []}
            continue
        if current is None:
            current = {"label": _section_label(stack, title), "header": "", "heading_line": None, "body": []}
        if b.kind == "placeholder":
            review.append({"type": "placeholder_skipped", "text": b.text, "line_start": b.line_start, "page": b.page})
            continue
        current["body"].append(b)
    if current and current["body"]:
        sections.append(current)
    elif current and current["heading_line"]:
        review.append({"type": "heading_without_content", "section": current["label"],
                       "line_start": current["heading_line"]})

    if not any(b.kind not in ("page",) for s in sections for b in s["body"]):
        review.append({"type": "empty_document"})
        return [], review

    chunks, seen = [], {}
    for sec in sections:
        header = sec["header"]
        header_tokens = approx_tokens(header)
        pieces = []
        for b in sec["body"]:
            if b.kind == "page":
                pieces.append(_Piece("page", b.text, b.line_start, b.line_end, b.page, []))
            else:
                pieces.extend(_split_oversized(b, config, review))

        groups, cur, cur_tokens = [], [], header_tokens
        for p in pieces:
            t = 0 if p.kind == "page" else approx_tokens(p.text)
            has_content = any(q.kind not in ("page", "overlap") for q in cur)
            if p.kind != "page" and has_content and cur_tokens + t > config.max_tokens:
                groups.append(cur)
                cur = _overlap_tail(cur, config.overlap_tokens)
                cur_tokens = header_tokens + sum(approx_tokens(q.text) for q in cur)
            if "oversized" in p.flags:
                # An oversized atomic block stands alone; nothing is appended to it.
                if any(q.kind not in ("page", "overlap") for q in cur):
                    groups.append(cur)
                groups.append([p])
                cur, cur_tokens = [], header_tokens
                continue
            cur.append(p)
            cur_tokens += t
        if any(q.kind not in ("page", "overlap") for q in cur):
            groups.append(cur)

        # Merge a tiny trailing group into the previous one when it stays small.
        if len(groups) >= 2:
            last_tokens = sum(approx_tokens(q.text) for q in groups[-1] if q.kind not in ("page", "overlap"))
            prev_tokens = header_tokens + sum(approx_tokens(q.text) for q in groups[-2] if q.kind != "page")
            if last_tokens < config.min_tokens and prev_tokens + last_tokens <= config.max_tokens + config.min_tokens:
                tail = [q for q in groups.pop() if q.kind != "overlap"]
                groups[-1].extend(tail)

        for g in groups:
            chunks.append(_make_chunk(paper_id, filename, title, sec["label"], header, g, source_sha256, config, seen))

    for idx, c in enumerate(chunks):
        c["chunk_index"] = idx
    return chunks, review


def _make_chunk(paper_id, filename, title, label, header, group, source_sha256, config, seen):
    content = [q for q in group if q.kind not in ("page", "overlap")]
    # Drop page markers that precede all content (they only set page_start).
    first_content = next(i for i, q in enumerate(group) if q.kind not in ("page",))
    body_pieces = group[first_content:]
    while body_pieces and body_pieces[-1].kind == "page":
        body_pieces = body_pieces[:-1]
    body = "\n\n".join(q.text for q in body_pieces)
    text = f"{header}\n\n{body}" if header else body

    content_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
    occurrence = seen.get((label, content_hash), 0)
    seen[(label, content_hash)] = occurrence + 1
    chunk_id = hashlib.sha256(
        f"{paper_id}\x1f{label}\x1f{content_hash}\x1f{occurrence}".encode("utf-8")).hexdigest()[:32]

    pages = [q.page for q in content if q.page is not None]
    flags = sorted({f for q in group for f in q.flags} | {
        f"contains_{k}" for k in ("table", "math", "code", "reference") if any(q.kind == k for q in content)})
    overlap = sum(approx_tokens(q.text) for q in group if q.kind == "overlap")
    return {
        "chunk_id": chunk_id,
        "paper_id": paper_id,
        "filename": filename,
        "title": title,
        "section_heading": label,
        "page_start": min(pages) if pages else None,
        "page_end": max(pages) if pages else None,
        "chunk_index": None,
        "content_hash": content_hash,
        "text": text,
        "line_start": min(q.line_start for q in content),
        "line_end": max(q.line_end for q in content),
        "token_estimate": approx_tokens(text),
        "overlap_tokens": overlap,
        "flags": flags,
        "token_counter": TOKEN_COUNTER,
        "chunker_version": CHUNKER_VERSION,
        "config_key": config.key(),
        "source_sha256": source_sha256,
    }
