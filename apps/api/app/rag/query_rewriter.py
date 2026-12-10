"""Contextual query rewriting without an extra LLM round-trip."""

from __future__ import annotations

import re

FOLLOW_UP_MARKERS = {
    "it", "its", "they", "them", "their", "this", "that", "these", "those", "he", "she",
    "the document", "the paper", "the report", "the contract", "same", "above",
}
QUESTION_WORDS = {"what", "why", "how", "when", "where", "who", "which", "compare", "summarize", "list"}


def needs_rewrite(question: str) -> bool:
    tokens = re.findall(r"[a-z']+", question.lower())
    if len(tokens) <= 4:
        return True
    if tokens and tokens[0] in {"and", "but", "also", "then", "so", "plus"}:
        # A turn that opens with a conjunction is continuing the previous thought.
        return True
    lowered = f" {question.lower()} "
    if any(f" {marker} " in lowered for marker in FOLLOW_UP_MARKERS):
        return True
    if not QUESTION_WORDS.intersection(tokens):
        return True
    return False


def rewrite_query(
    question: str,
    history: list[tuple[str, str]],
    *,
    max_context_terms: int = 24,
) -> str:
    """Merge a follow-up question with salient terms from recent turns.

    Deterministic and local: no hallucinated rewrite, and it is recorded on the
    message so the UI can show exactly what was searched.
    """
    cleaned = " ".join(question.split())
    if not history or not needs_rewrite(cleaned):
        return cleaned

    context_terms: list[str] = []
    for role, content in reversed(history[-4:]):
        words = re.findall(r"[A-Za-z0-9][A-Za-z0-9_-]{2,}", content)
        for word in words:
            lowered = word.lower()
            if lowered in {"the", "and", "for", "with", "that", "this", "from", "have", "does", "what", "about"}:
                continue
            if lowered not in context_terms:
                context_terms.append(lowered)
        if len(context_terms) >= max_context_terms:
            break
    context_terms = context_terms[:max_context_terms]
    if not context_terms:
        return cleaned
    return f"{cleaned} (context: {' '.join(context_terms)})"
