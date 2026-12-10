"""Deterministic extractive answerer.

This is **not** an LLM. It is used when no generative provider is configured so the
RAG pipeline remains fully functional and verifiable offline. Answers are composed
verbatim from retrieved sentences with citation markers, which makes fabrication
impossible; the provider name (``extractive``) is surfaced in the API and UI.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterator

from app.providers.base import LLMProvider
from app.rag.embeddings import split_sentences, stemmed_content_tokens

REFUSAL = "The uploaded documents do not contain sufficient information to answer this question."


class ExtractiveProvider(LLMProvider):
    name = "extractive"
    model = "extractive-tf"
    is_generative = False

    def _select(self, question: str, context: list[str], limit: int = 3) -> list[tuple[int, str, float]]:
        query_terms = set(stemmed_content_tokens(question))
        if not query_terms:
            return []
        query_bigrams = {
            (a, b) for a, b in zip(query_terms, list(query_terms)[1:])
        }
        scored: list[tuple[int, str, float]] = []
        for index, chunk in enumerate(context, start=1):
            for sentence in split_sentences(chunk):
                if len(sentence) < 30 or len(sentence) > 600:
                    continue
                terms = stemmed_content_tokens(sentence)
                if not terms:
                    continue
                overlap = len(query_terms.intersection(terms))
                if overlap == 0:
                    continue
                coverage = overlap / len(query_terms)
                density = overlap / (len(terms) ** 0.5)
                bigram_hits = sum(
                    1 for a, b in zip(terms, terms[1:]) if (a, b) in query_bigrams
                )
                score = coverage * 2.0 + density * 0.5 + bigram_hits * 0.3
                if score > 0.25:
                    scored.append((index, sentence, score))
        scored.sort(key=lambda item: item[2], reverse=True)

        chosen: list[tuple[int, str, float]] = []
        per_chunk: dict[int, int] = {}
        for item in scored:
            if per_chunk.get(item[0], 0) >= 1:
                continue
            chosen.append(item)
            per_chunk[item[0]] = 1
            if len(chosen) >= limit:
                break
        return chosen

    async def stream(
        self,
        messages: list[dict[str, str]],
        *,
        context: list[str] | None = None,
        question: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> AsyncIterator[str]:
        if not context:
            for word in REFUSAL.split(" "):
                yield word + " "
                await asyncio.sleep(0.01)
            return
        actual_question = question or next(
            (m["content"] for m in reversed(messages) if m.get("role") == "user"), ""
        )
        # The prompt may embed the question after a "Question:" label; prefer the raw question.
        match = re.search(r"Question:\s*(.+?)(?:\n|$)", actual_question, re.DOTALL)
        if match and question is None:
            actual_question = match.group(1)
        selected = self._select(actual_question, context)
        if not selected:
            for word in REFUSAL.split(" "):
                yield word + " "
                await asyncio.sleep(0.01)
            return

        intro = "Based on the retrieved passages:\n\n"
        for token in intro.split(" "):
            yield token + " "
        for index, sentence, _score in selected:
            await asyncio.sleep(0.02)
            for token in sentence.split(" "):
                yield token + " "
            yield f"[{index}] "

        note = "\n\n_Extractive answer composed from source sentences; no generative LLM is configured._"
        for token in note.split(" "):
            yield token + " "
