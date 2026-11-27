import csv
import hashlib
import re
from pathlib import Path
from typing import Any

from .util import bm25_score, norm, safe_name, tokens, truncate

TEXT_SUFFIXES = {".txt", ".md", ".markdown"}
STOPWORDS = {
    "a", "about", "according", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does",
    "document", "documentation", "documents", "for", "from", "how", "i", "in", "is", "it", "me",
    "of", "on", "or", "our", "please", "say", "says", "should", "state", "states", "supplied",
    "tell", "that", "the", "their", "what", "when", "where", "which", "who", "with", "you", "your",
}


def _doc_id(path: Path) -> str:
    digest = hashlib.sha256(path.name.encode("utf-8") + path.read_bytes()).hexdigest()[:6]
    return f"{safe_name(path.stem)}-{digest}"


def _read_text_sections(path: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8", errors="replace")
    parts = re.split(r"\n\s*\n", text)
    sections = []
    for index, part in enumerate(parts):
        cleaned = part.strip()
        if cleaned:
            sections.append({"text": cleaned, "page_or_row": f"section {index + 1}"})
    return sections or [{"text": text.strip(), "page_or_row": "section 1"}]


def _read_csv_sections(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8", errors="replace", newline="") as handle:
        reader = csv.DictReader(handle)
        headers = reader.fieldnames or []
        sections = []
        for row_number, row in enumerate(reader, start=2):
            pieces = [f"{header}: {row.get(header, '')}".strip() for header in headers if row.get(header, "")]
            if pieces:
                sections.append({"text": " | ".join(pieces), "page_or_row": f"row {row_number}"})
        return sections


def _read_pdf_sections(path: Path) -> list[dict[str, Any]]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError("pypdf is required to read PDF files") from exc
    reader = PdfReader(str(path))
    sections = []
    for page_number, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if text:
            sections.append({"text": text, "page_or_row": f"page {page_number}"})
    return sections


def load_documents(docs_dir: Path | str) -> list[dict[str, Any]]:
    directory = Path(docs_dir)
    if not directory.is_dir():
        raise FileNotFoundError(f"Document folder not found: {directory}")
    documents: list[dict[str, Any]] = []
    for path in sorted(directory.rglob("*")):
        if not path.is_file() or path.name.startswith("."):
            continue
        suffix = path.suffix.lower()
        if suffix in TEXT_SUFFIXES:
            sections = _read_text_sections(path)
            doc_type = "text"
        elif suffix == ".csv":
            sections = _read_csv_sections(path)
            doc_type = "csv"
        elif suffix == ".pdf":
            sections = _read_pdf_sections(path)
            doc_type = "pdf"
        else:
            continue
        if not sections:
            continue
        documents.append(
            {
                "doc_id": _doc_id(path),
                "source_path": str(path),
                "filename": path.name,
                "doc_type": doc_type,
                "sections": sections,
            }
        )
    return documents


def chunk_text(text: str, size: int, overlap: int) -> list[str]:
    flat = re.sub(r"\s+", " ", text).strip()
    if not flat:
        return []
    if len(flat) <= size:
        return [flat]
    chunks: list[str] = []
    start = 0
    while start < len(flat):
        end = min(start + size, len(flat))
        if end < len(flat):
            boundary = flat.rfind(" ", start + size // 2, end)
            if boundary > start:
                end = boundary
        chunk = flat[start:end].strip()
        if len(chunk) >= 30:
            chunks.append(chunk)
        if end >= len(flat):
            break
        start = max(end - overlap, start + 1)
    return chunks


def build_chunks(documents: list[dict[str, Any]], chunk_size: int, overlap: int) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    for document in documents:
        for section_index, section in enumerate(document["sections"]):
            if document["doc_type"] == "csv":
                texts = [section["text"]]
            else:
                texts = chunk_text(section["text"], chunk_size, overlap)
            for chunk_index, text in enumerate(texts):
                chunks.append(
                    {
                        "chunk_id": f"{document['doc_id']}-{section_index + 1}-{chunk_index + 1}",
                        "doc_id": document["doc_id"],
                        "filename": document["filename"],
                        "doc_type": document["doc_type"],
                        "page_or_row": section["page_or_row"],
                        "text": text,
                    }
                )
    return chunks


class DocumentIndex:
    def __init__(self, documents: list[dict[str, Any]], chunk_size: int = 900, overlap: int = 120):
        self.documents = documents
        self.chunks = build_chunks(documents, chunk_size, overlap)
        self.paths = {document["doc_id"]: document["source_path"] for document in documents}
        self.document_text = {
            document["doc_id"]: "\n".join(section["text"] for section in document["sections"])
            for document in documents
        }
        self.tokenized = [tokens(chunk["text"]) for chunk in self.chunks]
        self.doc_freq: dict[str, int] = {}
        for piece in self.tokenized:
            for token in set(piece):
                self.doc_freq[token] = self.doc_freq.get(token, 0) + 1
        self.avg_len = sum(len(piece) for piece in self.tokenized) / max(len(self.tokenized), 1)

    def retrieve(self, query: str, top_k: int = 5, score_threshold: float = 0.0) -> list[dict[str, Any]]:
        raw_tokens = tokens(query)
        query_tokens = [token for token in raw_tokens if token not in STOPWORDS] or raw_tokens
        if not query_tokens or not self.chunks:
            return []
        bigrams = [f"{left} {right}" for left, right in zip(query_tokens, query_tokens[1:])]
        scored = []
        for chunk, chunk_tokens in zip(self.chunks, self.tokenized):
            chunk_norm = norm(chunk["text"])
            phrase_bonus = sum(0.35 * min(chunk_norm.count(bigram), 3) for bigram in bigrams)
            score = bm25_score(query_tokens, chunk_tokens, self.avg_len) + phrase_bonus
            if score > 0:
                scored.append({**chunk, "score": round(score, 4)})
        scored.sort(key=lambda item: (-item["score"], item["chunk_id"]))
        substantive = [item for item in scored if len(norm(item["text"])) >= 80 and not item["text"].lstrip().startswith("#")]
        pool = substantive or scored
        filtered = [item for item in pool if item["score"] >= score_threshold]
        return (filtered or pool)[:top_k]

    def has_snippet(self, snippet: str, doc_id: str | None = None) -> bool:
        target = norm(snippet)
        if not target:
            return False
        candidates = []
        if doc_id and doc_id in self.document_text:
            candidates.append(self.document_text[doc_id])
        else:
            candidates = list(self.document_text.values())
        return any(target in norm(text) for text in candidates)

    def summary(self) -> list[dict[str, Any]]:
        summary = []
        for document in self.documents:
            first_text = document["sections"][0]["text"]
            summary.append(
                {
                    "doc_id": document["doc_id"],
                    "filename": document["filename"],
                    "doc_type": document["doc_type"],
                    "section_count": len(document["sections"]),
                    "sample": truncate(first_text, 260),
                }
            )
        return summary
