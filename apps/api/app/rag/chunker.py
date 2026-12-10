"""Token-aware chunking that preserves page and section boundaries."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.rag.embeddings import tokenize
from app.rag.parser import ParsedDocument

SECTION_RE = re.compile(r"^#{1,6}\s+(.+?)\s*#*$", re.MULTILINE)
HEADING_RE = re.compile(r"^#{1,6}\s+")
MAX_SECTION_NAME = 120


@dataclass
class Chunk:
    index: int
    content: str
    token_count: int
    page_number: int | None
    section: str | None
    char_start: int
    char_end: int


def estimate_tokens(text: str) -> int:
    # Lexical token count is a stable, dependency-free approximation of LLM tokens.
    return max(1, len(tokenize(text)))


def _split_units(text: str) -> list[str]:
    """Split into paragraph/sentence units small enough to pack into chunks."""
    units: list[str] = []
    for paragraph in re.split(r"\n\s*\n", text):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if paragraph.startswith("#"):
            units.append(paragraph)
            continue
        sentences = re.split(r"(?<=[.!?])\s+", paragraph)
        buffer = ""
        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue
            if estimate_tokens(sentence) > 250:
                # Hard-wrap extremely long sentences by words.
                words = sentence.split()
                current: list[str] = []
                for word in words:
                    current.append(word)
                    if estimate_tokens(" ".join(current)) >= 200:
                        units.append(" ".join(current))
                        current = []
                if current:
                    units.append(" ".join(current))
                continue
            if buffer and estimate_tokens(buffer + " " + sentence) > 220:
                units.append(buffer)
                buffer = sentence
            else:
                buffer = f"{buffer} {sentence}".strip()
        if buffer:
            units.append(buffer)
    return units


def chunk_document(
    parsed: ParsedDocument,
    *,
    chunk_size: int = 500,
    overlap: int = 80,
    max_chunks: int = 4000,
) -> list[Chunk]:
    chunks: list[Chunk] = []
    chunk_size = max(80, chunk_size)
    overlap = max(0, min(overlap, chunk_size // 2))
    cursor = 0

    for page in parsed.pages:
        text = page.text.strip()
        if not text:
            continue
        units = _split_units(text)
        current_units: list[str] = []
        current_tokens = 0
        current_section: str | None = None
        overlap_only = False
        page_offset = 0

        def flush(*, keep_overlap: bool = True) -> None:
            nonlocal current_units, current_tokens, page_offset, overlap_only
            if not current_units:
                return
            content = "\n\n".join(current_units).strip()
            if not content:
                current_units, current_tokens, overlap_only = [], 0, False
                return
            start = text.find(current_units[0][:60], page_offset)
            if start < 0:
                start = page_offset
            end = start + len(content)
            chunks.append(
                Chunk(
                    index=len(chunks),
                    content=content,
                    token_count=estimate_tokens(content),
                    page_number=page.page_number,
                    section=current_section,
                    char_start=cursor + start,
                    char_end=cursor + end,
                )
            )
            page_offset = max(page_offset, end)
            if not keep_overlap:
                current_units, current_tokens, overlap_only = [], 0, False
                return
            # Build overlap from the tail of the flushed chunk.
            tail: list[str] = []
            tail_tokens = 0
            for unit in reversed(current_units):
                unit_tokens = estimate_tokens(unit)
                if tail_tokens + unit_tokens > overlap:
                    break
                tail.insert(0, unit)
                tail_tokens += unit_tokens
            current_units = tail
            current_tokens = tail_tokens
            overlap_only = bool(tail)

        for unit in units:
            section_match = SECTION_RE.match(unit)
            if section_match:
                # Headings are hard boundaries: never merge two sections into one
                # chunk, and never reopen a chunk with a previous section's overlap.
                if current_units:
                    if overlap_only:
                        current_units, current_tokens, overlap_only = [], 0, False
                    else:
                        flush(keep_overlap=False)
                current_section = section_match.group(1).strip()[:MAX_SECTION_NAME]
            unit_tokens = estimate_tokens(unit)
            if current_units and current_tokens + unit_tokens > chunk_size:
                flush()
            current_units.append(unit)
            current_tokens += unit_tokens
            overlap_only = False
            if len(chunks) >= max_chunks:
                break
        flush()
        # Overlap never crosses a page boundary; page numbers must stay exact.
        current_units, current_tokens, overlap_only = [], 0, False
        cursor += len(text) + 2
        if len(chunks) >= max_chunks:
            break

    # De-duplicate identical overlapping content while keeping sequential indexes.
    unique: list[Chunk] = []
    seen: set[str] = set()
    for chunk in chunks:
        fingerprint = chunk.content.strip()
        if not fingerprint or fingerprint in seen:
            continue
        seen.add(fingerprint)
        chunk.index = len(unique)
        unique.append(chunk)
    return unique[:max_chunks]
