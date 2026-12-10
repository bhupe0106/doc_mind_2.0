"""Dense + sparse embedding generation with pluggable backends.

Dense backends:
  * ``sentence-transformers`` — BAAI/bge-small-en-v1.5 by default (production quality).
  * ``hash`` — deterministic hashed lexical n-gram vectors (no model download needed).

The hash backend is a lexical projection, not a semantic model; it is labelled
``hash-lexical`` everywhere it is reported so retrieval quality is never overstated.
Sparse vectors are hashed term-frequency vectors used for keyword retrieval.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
import threading
from abc import ABC, abstractmethod
from collections import Counter

from app.core.config import settings

logger = logging.getLogger("docmind.embeddings")

WORD_RE = re.compile(r"[A-Za-z0-9_]+")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
STOPWORDS = {
    "a", "about", "above", "after", "again", "against", "all", "also", "am", "an", "and",
    "any", "are", "as", "at", "be", "because", "been", "before", "being", "below", "between",
    "both", "but", "by", "can", "could", "did", "do", "does", "doing", "done", "during",
    "each", "few", "for", "from", "further", "has", "have", "he", "her", "here", "his", "how",
    "i", "in", "into", "is", "it", "its", "just", "may", "might", "more", "most", "must",
    "now", "of", "off", "on", "once", "only", "or", "other", "our", "out", "over", "own",
    "same", "shall", "she", "should", "so", "some", "such", "than", "that", "the", "their",
    "them", "then", "there", "these", "they", "this", "to", "too", "under", "until", "up",
    "very", "was", "we", "were", "what", "when", "where", "which", "while", "who", "why",
    "will", "with", "would", "you", "your",
}


def tokenize(text: str) -> list[str]:
    return [w.lower() for w in WORD_RE.findall(text)]


def content_tokens(text: str) -> list[str]:
    return [t for t in tokenize(text) if t not in STOPWORDS and len(t) > 1]


def stem_token(token: str) -> str:
    """Conservative suffix stripping for lexical matching.

    This is intentionally not a full Snowball stemmer: it only normalises the
    common inflections that otherwise prevent an obvious query term ("processing")
    from matching its indexed form ("processed"). Embeddings are unaffected.
    """
    t = token
    if len(t) > 5 and t.endswith("ing"):
        t = t[:-3]
    elif len(t) > 4 and t.endswith("ed"):
        t = t[:-2]
    elif len(t) > 4 and t.endswith(("ches", "shes", "sses", "xes", "zes")):
        t = t[:-2]
    elif len(t) > 4 and t.endswith("ies"):
        t = t[:-3] + "y"
    elif len(t) > 4 and t.endswith("es"):
        t = t[:-1]
    elif len(t) > 3 and t.endswith("s") and not t.endswith("ss"):
        t = t[:-1]
    if len(t) > 5 and t.endswith("able"):
        t = t[:-4]
    return t


def stemmed_content_tokens(text: str) -> list[str]:
    return [stem_token(token) for token in content_tokens(text)]


def _stable_hash(token: str) -> int:
    return int.from_bytes(hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest(), "big")


class DenseEmbedder(ABC):
    name: str = "unknown"
    dim: int = 384
    is_semantic: bool = False

    @abstractmethod
    def encode(self, texts: list[str], *, query: bool = False) -> list[list[float]]: ...

    def encode_query(self, text: str) -> list[float]:
        return self.encode([text], query=True)[0]


class HashEmbedder(DenseEmbedder):
    """Deterministic signed feature hashing over word unigrams and bigrams."""

    name = "hash-lexical"
    is_semantic = False

    def __init__(self, dim: int | None = None) -> None:
        self.dim = dim or settings.embedding_dim

    def _features(self, text: str) -> Counter[str]:
        tokens = tokenize(text)
        features: Counter[str] = Counter(tokens)
        for first, second in zip(tokens, tokens[1:]):
            features[f"{first}::{second}"] += 1
        for token in tokens:
            for i in range(0, max(1, len(token) - 2)):
                features[f"#{token[i:i + 3]}"] += 1
        return features

    def encode(self, texts: list[str], *, query: bool = False) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            vec = [0.0] * self.dim
            for feature, count in self._features(text).items():
                h = _stable_hash(feature)
                idx = h % self.dim
                sign = 1.0 if (h >> 63) & 1 else -1.0
                vec[idx] += sign * (1.0 + math.log(count))
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            vectors.append([v / norm for v in vec])
        return vectors


class SentenceTransformerEmbedder(DenseEmbedder):
    name = "bge-small-en-v1.5"
    is_semantic = True

    def __init__(self) -> None:
        from sentence_transformers import SentenceTransformer  # heavy optional import

        self._model = SentenceTransformer(settings.embedding_model, device="cpu")
        self.dim = int(self._model.get_sentence_embedding_dimension())
        self.name = settings.embedding_model
        logger.info("Loaded embedding model %s (dim=%s)", self.name, self.dim)

    def encode(self, texts: list[str], *, query: bool = False) -> list[list[float]]:
        prefix = "Represent this sentence for searching relevant passages: " if query else ""
        payload = [prefix + text if prefix else text for text in texts]
        vectors = self._model.encode(
            payload,
            batch_size=32,
            normalize_embeddings=True,
            show_progress_bar=False,
            convert_to_numpy=True,
        )
        return [vec.tolist() for vec in vectors]


_embedder: DenseEmbedder | None = None
_embedder_lock = threading.Lock()


def get_embedder() -> DenseEmbedder:
    global _embedder
    if _embedder is not None:
        return _embedder
    with _embedder_lock:
        if _embedder is not None:
            return _embedder
        backend = settings.embedding_backend
        if backend in ("auto", "sentence-transformers"):
            try:
                _embedder = SentenceTransformerEmbedder()
            except Exception as exc:  # model download blocked, torch missing, ...
                logger.warning("Sentence-transformers unavailable (%s); using hash embedder", exc)
                _embedder = HashEmbedder()
        else:
            _embedder = HashEmbedder()
        return _embedder


def reset_embedder() -> None:
    global _embedder
    _embedder = None


def embed_documents(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    return get_embedder().encode(texts)


def embed_query(text: str) -> list[float]:
    return get_embedder().encode_query(text)


SPARSE_BUCKETS = 2**31 - 1


def sparse_encode(text: str) -> dict[int, float]:
    """Hashed TF vector for Qdrant sparse retrieval. Deterministic across processes."""
    counts = Counter(content_tokens(text))
    vector: dict[int, float] = {}
    for token, count in counts.items():
        idx = _stable_hash(token) % SPARSE_BUCKETS
        vector[idx] = vector.get(idx, 0.0) + 1.0 + math.log(count)
    # L2-normalise so dot-product scores are comparable
    norm = math.sqrt(sum(v * v for v in vector.values())) or 1.0
    return {idx: value / norm for idx, value in vector.items()}


def sparse_to_lists(vector: dict[int, float]) -> tuple[list[int], list[float]]:
    indices = sorted(vector.keys())
    return indices, [vector[i] for i in indices]


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in SENTENCE_SPLIT_RE.split(text) if s.strip()]
