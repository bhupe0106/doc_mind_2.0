"""Citation validation and rendering.

The LLM is asked to emit numeric markers (``[1]``) referring to context blocks.
Before anything is returned to a client, every marker is validated against the
retrieved chunk list and rewritten to a human-readable, clickable reference:
``[Report.pdf — Page 12](cite:<chunk-uuid>)``. Out-of-range markers are removed,
never invented or re-numbered.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass

from app.rag.retriever import RetrievedChunk

MARKER_RE = re.compile(r"\[(\d+(?:\s*[,;]\s*\d+)*)\]")
UNSAFE_LINK_CHARS = re.compile(r"[\[\]()\n\r]")


@dataclass
class CitationPayload:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_name: str
    page_number: int | None
    section: str | None
    quote: str
    score: float
    rank: int


def _escape_name(name: str) -> str:
    return UNSAFE_LINK_CHARS.sub(" ", name).strip() or "Document"


def citation_label(chunk: RetrievedChunk) -> str:
    if chunk.page_number:
        return f"{_escape_name(chunk.document_name)} — Page {chunk.page_number}"
    return _escape_name(chunk.document_name)


def render_citation_links(text: str, chunks: list[RetrievedChunk]) -> tuple[str, list[int], list[int]]:
    """Replace numeric markers with clickable document references.

    Returns (rendered_text, used_indices, invalid_indices).
    """
    used: set[int] = set()
    invalid: set[int] = set()

    def _replace(match: re.Match[str]) -> str:
        raw = match.group(1)
        parts = [part.strip() for part in re.split(r"[,;]", raw) if part.strip()]
        rendered: list[str] = []
        for part in parts:
            try:
                index = int(part)
            except ValueError:
                invalid.add(-1)
                continue
            if 1 <= index <= len(chunks):
                used.add(index)
                rendered.append(f"[{citation_label(chunks[index - 1])}](cite:{chunks[index - 1].chunk_id})")
            else:
                invalid.add(index)
        return " ".join(rendered)

    rendered_text = MARKER_RE.sub(_replace, text)
    return rendered_text, sorted(used), sorted(invalid)


def build_citation_payloads(
    chunks: list[RetrievedChunk], used_indices: list[int]
) -> list[CitationPayload]:
    payloads: list[CitationPayload] = []
    for index in used_indices:
        if not (1 <= index <= len(chunks)):
            continue
        chunk = chunks[index - 1]
        payloads.append(
            CitationPayload(
                chunk_id=chunk.chunk_id,
                document_id=chunk.document_id,
                document_name=chunk.document_name,
                page_number=chunk.page_number,
                section=chunk.section,
                quote=chunk.content[:4000],
                score=chunk.rerank_score,
                rank=index,
            )
        )
    return payloads


def context_blocks(chunks: list[RetrievedChunk]) -> list[str]:
    blocks: list[str] = []
    for index, chunk in enumerate(chunks, start=1):
        location = f"page {chunk.page_number}" if chunk.page_number else "no page number"
        section = f", section '{chunk.section}'" if chunk.section else ""
        blocks.append(
            f"<<<EXCERPT {index} | {chunk.document_name} | {location}{section}>>>\n"
            f"{chunk.content}\n<<<END EXCERPT {index}>>>"
        )
    return blocks


def source_previews(chunks: list[RetrievedChunk]) -> list[dict]:
    return [
        {
            "index": index,
            "chunk_id": str(chunk.chunk_id),
            "document_id": str(chunk.document_id),
            "document_name": chunk.document_name,
            "page_number": chunk.page_number,
            "section": chunk.section,
            "quote": chunk.content[:1200],
            "score": chunk.rerank_score,
        }
        for index, chunk in enumerate(chunks, start=1)
    ]
