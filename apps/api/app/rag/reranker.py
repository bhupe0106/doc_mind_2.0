"""Reranking: cross-encoder when available, deterministic lexical fallback."""

from __future__ import annotations

import logging
import math
import threading
from dataclasses import dataclass

from app.core.config import settings
from app.rag.embeddings import stemmed_content_tokens

logger = logging.getLogger("docmind.reranker")


@dataclass
class RerankResult:
    index: int
    score: float


class Reranker:
    name = "none"
    #: Whether scores are calibrated 0..1 values where an absolute relevance
    #: threshold is meaningful. Cross-encoders emit unnormalised logits, so they
    #: are ranked relatively instead of being cut by an absolute probability.
    calibrated = False

    def score(self, query: str, passages: list[str]) -> list[float]:
        return [0.0] * len(passages)

    def rerank(self, query: str, passages: list[str], top_k: int) -> list[RerankResult]:
        scores = self.score(query, passages)
        ranked = sorted(enumerate(scores), key=lambda item: item[1], reverse=True)[:top_k]
        return [RerankResult(index=index, score=score) for index, score in ranked]


class LexicalReranker(Reranker):
    """Dependency-free relevance scorer.

    Combines query-term coverage, BM25-like saturation, and exact phrase matching.
    Scores are bounded to 0..1 so a relevance threshold is meaningful.
    """

    name = "lexical"
    calibrated = True

    def score(self, query: str, passages: list[str]) -> list[float]:
        query_terms = stemmed_content_tokens(query)
        if not query_terms:
            return [0.0] * len(passages)
        unique_query = set(query_terms)
        query_phrase = " ".join(query_terms)
        scores: list[float] = []
        for passage in passages:
            terms = stemmed_content_tokens(passage)
            if not terms:
                scores.append(0.0)
                continue
            passage_set = set(terms)
            covered = unique_query.intersection(passage_set)
            coverage = len(covered) / len(unique_query)
            frequency = sum(terms.count(term) for term in unique_query)
            saturation = frequency / (frequency + 2.0 * math.sqrt(len(terms) + 1))
            phrase_bonus = 0.25 if query_phrase and query_phrase in " ".join(terms) else 0.0
            score = min(1.0, 0.6 * coverage + 0.35 * saturation + phrase_bonus)
            scores.append(round(score, 4))
        return scores


class CrossEncoderReranker(Reranker):
    name = "cross-encoder"

    def __init__(self) -> None:
        from sentence_transformers import CrossEncoder

        self._model = CrossEncoder(settings.reranker_model, device="cpu")
        self.name = settings.reranker_model
        logger.info("Loaded cross-encoder reranker %s", self.name)

    def score(self, query: str, passages: list[str]) -> list[float]:
        import numpy as np

        if not passages:
            return []
        raw = self._model.predict([(query, passage) for passage in passages])
        # ms-marco logits -> sigmoid for a 0..1 relevance scale
        values = 1.0 / (1.0 + np.exp(-np.asarray(raw, dtype=np.float32)))
        return [float(v) for v in values]


_reranker: Reranker | None = None
_lock = threading.Lock()


def get_reranker() -> Reranker:
    global _reranker
    if _reranker is not None:
        return _reranker
    with _lock:
        if _reranker is not None:
            return _reranker
        if not settings.enable_reranker:
            _reranker = LexicalReranker()
            _reranker.name = "disabled-lexical"
            return _reranker
        backend = settings.reranker_backend
        if backend in ("auto", "cross-encoder"):
            try:
                _reranker = CrossEncoderReranker()
            except Exception as exc:
                logger.warning("Cross-encoder unavailable (%s); using lexical reranker", exc)
                _reranker = LexicalReranker()
        else:
            _reranker = LexicalReranker()
        return _reranker


def reset_reranker() -> None:
    global _reranker
    _reranker = None
