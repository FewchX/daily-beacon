"""PDF documents for the RAG: every *.pdf in weekly/pdf (config.DOCUMENTS_DIR).

Each PDF is read with PyMuPDF and cut into passages ("chunks") at its headings:
a heading is a line whose font is clearly larger than the body text. So a
passage is usually one short news story, with its byline and paragraphs. Page
headers and footers (the top and bottom 5% of a page) are left out. Nothing in
here knows about The Beacon Weekly, so any PDF dropped into the folder becomes
searchable too.

A passage is cited by its document id and page, e.g. [weekly_03 p.2].
"""
import logging
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

HEADING_RATIO = 1.25     # a heading's font is at least this much larger than the body text
MIN_HEADING_WORDS = 2    # a single large word or number (an issue number, a figure) is body text
MAX_HEADING_WORDS = 25   # a long text in a large font is a lead paragraph, not a heading
MIN_CHUNK_WORDS = 25     # smaller passages are joined to the one before
MAX_CHUNK_WORDS = 350    # longer passages are split, with an overlap
OVERLAP_WORDS = 50
MARGIN_BAND = 0.05       # running headers and footers live in the top and bottom 5% of a page

CITATION = re.compile(r"\b([a-z0-9][a-z0-9_-]*),?\s+p(?:age|\.)?\s?(\d+)\b", re.IGNORECASE)


@dataclass
class Chunk:
    id: str           # "weekly_03#4"
    document: str     # "weekly_03"
    page: int         # 1-based page of the heading
    heading: str
    text: str         # heading + body

    @property
    def words(self) -> int:
        return len(self.text.split())


@dataclass
class Document:
    id: str
    file: Path
    title: str
    subject: str
    pages: int
    chunks: list[Chunk] = field(default_factory=list)

    def summary(self) -> dict:
        return {"id": self.id, "title": self.title, "subject": self.subject, "pages": self.pages,
                "file": self.file.name, "url": f"/api/documents/{self.id}/pdf",
                "passages": len(self.chunks), "headings": [c.heading for c in self.chunks]}


@dataclass
class _Line:
    page: int
    block: int        # lines of one PyMuPDF text block share this number
    text: str
    size: float       # average font size, weighted by characters


def document_id(path: Path) -> str:
    return re.sub(r"[^a-z0-9_-]+", "_", path.stem.lower()).strip("_") or "document"


def _lines(pdf) -> list[_Line]:
    lines, block_no = [], 0
    for number, page in enumerate(pdf, 1):
        height = page.rect.height
        for b in page.get_text("dict")["blocks"]:
            block_no += 1
            if b.get("type") != 0:
                continue
            for line in b["lines"]:
                _, y0, _, y1 = line["bbox"]
                if y1 < height * MARGIN_BAND or y0 > height * (1 - MARGIN_BAND):
                    continue
                spans = [s for s in line["spans"] if s["text"].strip()]
                text = " ".join("".join(s["text"] for s in line["spans"]).split())
                if not spans or not text:
                    continue
                chars = sum(len(s["text"]) for s in spans)
                size = sum(s["size"] * len(s["text"]) for s in spans) / chars
                lines.append(_Line(number, block_no, text, size))
    return lines


def _join(a: str, b: str) -> str:
    """Join two lines of a paragraph; a line that ends in a hyphen ("double-") continues the word."""
    return a + b if re.search(r"\w-$", a) else f"{a} {b}"


def _body_size(lines: list[_Line]) -> float:
    weights = Counter()
    for line in lines:
        weights[round(line.size, 1)] += len(line.text)
    return weights.most_common(1)[0][0] if weights else 10.0


def split_into_chunks(doc_id: str, lines: list[_Line]) -> list[Chunk]:
    body = _body_size(lines)

    def is_heading(p: _Line) -> bool:
        return p.size >= body * HEADING_RATIO and MIN_HEADING_WORDS <= len(p.text.split()) <= MAX_HEADING_WORDS

    def word_count(*texts: str) -> int:
        return len(" ".join(texts).split())

    # 1. paragraphs: neighbouring lines of one text block in the same font (a headline can take two lines)
    paragraphs: list[_Line] = []
    for line in lines:
        last = paragraphs[-1] if paragraphs else None
        if last and last.block == line.block and abs(last.size - line.size) < 0.5:
            last.text = _join(last.text, line.text)
        else:
            paragraphs.append(_Line(line.page, line.block, line.text, line.size))

    # 2. every heading starts a section: [page, heading, text]
    sections: list[list] = []
    for p in paragraphs:
        if is_heading(p):
            sections.append([p.page, p.text, ""])
        elif sections:
            sections[-1][2] = f"{sections[-1][2]} {p.text}".strip()
        else:
            sections.append([p.page, "", p.text])  # text above the first heading

    # 3. a section under MIN_CHUNK_WORDS is too small to stand alone: a heading without text takes
    #    the next section in (a title above a subtitle), a small text joins the previous one (a box of figures)
    merged: list[list] = []
    for page, heading, text in sections:
        if merged and (word_count(*merged[-1][1:]) < MIN_CHUNK_WORDS
                       or (text and word_count(heading, text) < MIN_CHUNK_WORDS)):
            last = merged[-1]
            if not last[1]:  # text above the first heading gets that heading
                last[1], heading = heading, ""
            last[2] = " ".join(x for x in (last[2], heading, text) if x)
        else:
            merged.append([page, heading, text])

    # 4. a very long section is split into windows of MAX_CHUNK_WORDS that overlap by OVERLAP_WORDS
    chunks: list[Chunk] = []
    for page, heading, text in merged:
        words = text.split()
        heading = heading or " ".join(words[:12]) + ("…" if len(words) > 12 else "")
        for start in range(0, max(len(words) - OVERLAP_WORDS, 1), MAX_CHUNK_WORDS - OVERLAP_WORDS):
            piece = " ".join(words[start:start + MAX_CHUNK_WORDS])
            chunks.append(Chunk(f"{doc_id}#{len(chunks) + 1}", doc_id, page, heading, f"{heading}\n{piece}"))
    return chunks


def load_document(path: Path) -> Document:
    import pymupdf

    with pymupdf.open(path) as pdf:
        meta = pdf.metadata or {}
        doc_id = document_id(path)
        doc = Document(doc_id, path, (meta.get("title") or "").strip() or path.stem,
                       (meta.get("subject") or "").strip(), pdf.page_count)
        doc.chunks = split_into_chunks(doc_id, _lines(pdf))
    return doc


def load_documents(folder: Path) -> list[Document]:
    docs = []
    if not folder.is_dir():
        log.warning("no PDF folder at %s", folder)
        return docs
    for path in sorted(folder.glob("*.pdf")):
        try:
            doc = load_document(path)
        except Exception as exc:  # a broken PDF must not stop the backend
            log.error("cannot read %s: %s", path.name, exc)
            continue
        if any(d.id == doc.id for d in docs):
            log.error("skipping %s: another PDF already has the id %s", path.name, doc.id)
            continue
        docs.append(doc)
    log.info("PDF documents: %d files, %d passages", len(docs), sum(len(d.chunks) for d in docs))
    return docs


class DocumentStore:
    """The loaded PDFs, with lookups for the API and the RAG."""

    def __init__(self, documents: list[Document]):
        self.documents = documents
        self.by_id = {d.id: d for d in documents}
        self.chunks = {c.id: c for d in documents for c in d.chunks}

    @classmethod
    def from_folder(cls, folder: Path) -> "DocumentStore":
        return cls(load_documents(folder))

    def __len__(self) -> int:
        return len(self.documents)

    def search(self, q: str, limit: int = 20) -> list[dict]:
        """Plain text search: passages that contain every word of the query."""
        words = [w for w in re.findall(r"\w+", q.lower()) if len(w) > 1]
        if not words:
            return []
        hits = []
        for c in self.chunks.values():
            low = c.text.lower()
            if all(w in low for w in words):
                hits.append((sum(low.count(w) for w in words), c))
        hits.sort(key=lambda h: (-h[0], h[1].id))
        return [self.hit(c, words) for _, c in hits[:limit]]

    def hit(self, c: Chunk, words: list[str] | None = None) -> dict:
        doc = self.by_id[c.document]
        return {"id": c.id, "document": doc.id, "title": doc.title, "page": c.page, "heading": c.heading,
                "snippet": _snippet(c.text, c.heading, words or []),
                "url": f"/api/documents/{doc.id}/pdf#page={c.page}"}

    def cited(self, answer: str, retrieved: list[str]) -> list[dict]:
        """[weekly_03 p.2] citations in an answer, matched to the passages the answer was written from."""
        found, seen = [], set()
        for doc_id, page in CITATION.findall(answer):
            doc_id, page = doc_id.lower(), int(page)
            if doc_id not in self.by_id or (doc_id, page) in seen:
                continue
            seen.add((doc_id, page))
            on_page = [self.chunks[i] for i in retrieved if i in self.chunks
                       and self.chunks[i].document == doc_id and self.chunks[i].page == page]
            if not on_page:
                on_page = [c for c in self.by_id[doc_id].chunks if c.page == page][:1]
            if not on_page:
                continue
            found.append({**self.hit(on_page[0]), "headings": [c.heading for c in on_page]})
        return found


def _snippet(text: str, heading: str, words: list[str], size: int = 220) -> str:
    body = text[len(heading):].strip() if text.startswith(heading) else text
    low = body.lower()
    at = min((low.find(w) for w in words if low.find(w) >= 0), default=0)
    start = 0 if at < 120 else at - 60  # show the beginning when the match is near it
    piece = body[start:start + size]
    return ("…" if start else "") + piece.strip() + ("…" if start + size < len(body) else "")
