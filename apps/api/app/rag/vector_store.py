"""Vector store abstraction: Qdrant in production, SQL-backed local store in dev."""

from __future__ import annotations

import logging
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.document import DocumentChunk, EmbeddingPoint
from app.rag.embeddings import content_tokens

logger = logging.getLogger("docmind.vector_store")


@dataclass
class VectorRecord:
    id: uuid.UUID
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    workspace_id: uuid.UUID
    dense: list[float]
    sparse: dict[int, float] = field(default_factory=dict)
    text: str = ""


@dataclass
class SearchHit:
    chunk_id: uuid.UUID
    score: float
    rank: int = 0


class VectorStore(ABC):
    name: str = "unknown"

    @abstractmethod
    async def ensure_ready(self, dim: int) -> None: ...

    @abstractmethod
    async def upsert(
        self, records: list[VectorRecord], session: AsyncSession | None = None
    ) -> None: ...

    @abstractmethod
    async def delete_document(self, document_id: uuid.UUID, workspace_id: uuid.UUID) -> None: ...

    @abstractmethod
    async def delete_workspace(self, workspace_id: uuid.UUID) -> None: ...

    @abstractmethod
    async def search_dense(
        self,
        workspace_id: uuid.UUID,
        vector: list[float],
        limit: int,
        document_ids: list[uuid.UUID] | None = None,
    ) -> list[SearchHit]: ...

    @abstractmethod
    async def search_sparse(
        self,
        workspace_id: uuid.UUID,
        query_text: str,
        limit: int,
        document_ids: list[uuid.UUID] | None = None,
    ) -> list[SearchHit]: ...

    @abstractmethod
    async def count(self, workspace_id: uuid.UUID | None = None) -> int: ...


class LocalVectorStore(VectorStore):
    """Persists vectors in SQL and searches them with numpy + BM25.

    Suitable for development, CI and small deployments. Every query is scoped to
    a workspace, so cross-tenant retrieval is impossible at the query level.
    """

    name = "local"

    async def ensure_ready(self, dim: int) -> None:
        return None

    async def upsert(
        self, records: list[VectorRecord], session: AsyncSession | None = None
    ) -> None:
        if session is not None:
            # Share the caller's transaction so chunks and vectors commit atomically
            # and never compete for SQLite's single writer.
            for record in records:
                session.add(self._point(record))
            await session.flush()
            return
        async with SessionLocal() as own_session:
            for record in records:
                own_session.add(self._point(record))
            await own_session.commit()

    @staticmethod
    def _point(record: VectorRecord) -> EmbeddingPoint:
        return EmbeddingPoint(
            id=record.id,
            collection=settings.qdrant_collection,
            chunk_id=record.chunk_id,
            document_id=record.document_id,
            workspace_id=record.workspace_id,
            dense=record.dense,
            sparse_terms=list(record.sparse.keys()),
        )

    async def delete_document(self, document_id: uuid.UUID, workspace_id: uuid.UUID) -> None:
        async with SessionLocal() as session:
            await session.execute(
                delete(EmbeddingPoint).where(
                    EmbeddingPoint.document_id == document_id,
                    EmbeddingPoint.workspace_id == workspace_id,
                )
            )
            await session.commit()

    async def delete_workspace(self, workspace_id: uuid.UUID) -> None:
        async with SessionLocal() as session:
            await session.execute(delete(EmbeddingPoint).where(EmbeddingPoint.workspace_id == workspace_id))
            await session.commit()

    async def _load(
        self,
        workspace_id: uuid.UUID,
        document_ids: list[uuid.UUID] | None,
        with_text: bool = False,
    ) -> list[tuple[EmbeddingPoint, str | None]]:
        async with SessionLocal() as session:
            stmt = select(EmbeddingPoint).where(EmbeddingPoint.workspace_id == workspace_id)
            if document_ids:
                stmt = stmt.where(EmbeddingPoint.document_id.in_(document_ids))
            points = list((await session.execute(stmt)).scalars().all())
            texts: dict[uuid.UUID, str] = {}
            if with_text and points:
                chunk_ids = [p.chunk_id for p in points]
                rows = await session.execute(
                    select(DocumentChunk.id, DocumentChunk.content).where(DocumentChunk.id.in_(chunk_ids))
                )
                texts = {cid: content for cid, content in rows.all()}
            return [(p, texts.get(p.chunk_id)) for p in points]

    async def search_dense(
        self,
        workspace_id: uuid.UUID,
        vector: list[float],
        limit: int,
        document_ids: list[uuid.UUID] | None = None,
    ) -> list[SearchHit]:
        import numpy as np

        points = await self._load(workspace_id, document_ids)
        if not points:
            return []
        dims = {len(p.dense) for p, _ in points}
        if len(dims) != 1 or len(vector) not in dims:
            raise RuntimeError(
                f"Embedding dimension mismatch (index={sorted(dims)}, query={len(vector)}). "
                "Re-index documents after changing the embedding model."
            )
        matrix = np.asarray([p.dense for p, _ in points], dtype=np.float32)
        query = np.asarray(vector, dtype=np.float32)
        query_norm = float(np.linalg.norm(query)) or 1.0
        norms = np.linalg.norm(matrix, axis=1)
        norms[norms == 0] = 1.0
        scores = (matrix @ query) / (norms * query_norm)
        top = np.argsort(-scores)[:limit]
        return [
            SearchHit(chunk_id=points[int(i)][0].chunk_id, score=float(scores[int(i)]), rank=rank)
            for rank, i in enumerate(top)
            if float(scores[int(i)]) > 0
        ]

    async def search_sparse(
        self,
        workspace_id: uuid.UUID,
        query_text: str,
        limit: int,
        document_ids: list[uuid.UUID] | None = None,
    ) -> list[SearchHit]:
        import math

        from rank_bm25 import BM25Okapi

        points = await self._load(workspace_id, document_ids, with_text=True)
        points = [(p, t) for p, t in points if t]
        if not points:
            return []
        corpus = [content_tokens(text or "") for _, text in points]
        if not any(corpus):
            return []
        bm25 = BM25Okapi(corpus)
        # rank_bm25's default IDF is zero when a term appears in exactly half of a
        # two-document corpus, which silently disables lexical retrieval in small
        # workspaces. Use the standard smoothed IDF that is strictly positive.
        total_docs = len(corpus)
        document_freq: dict[str, int] = {}
        for tokens in corpus:
            for token in set(tokens):
                document_freq[token] = document_freq.get(token, 0) + 1
        bm25.idf = {
            term: math.log(1.0 + (total_docs - freq + 0.5) / (freq + 0.5))
            for term, freq in document_freq.items()
        }
        query_tokens = content_tokens(query_text)
        if not query_tokens:
            return []
        scores = bm25.get_scores(query_tokens)
        top = sorted(range(len(points)), key=lambda i: float(scores[i]), reverse=True)[:limit]
        return [
            SearchHit(chunk_id=points[i][0].chunk_id, score=float(scores[i]), rank=rank)
            for rank, i in enumerate(top)
            if float(scores[i]) > 0
        ]

    async def count(self, workspace_id: uuid.UUID | None = None) -> int:
        async with SessionLocal() as session:
            stmt = select(EmbeddingPoint.id)
            if workspace_id:
                stmt = stmt.where(EmbeddingPoint.workspace_id == workspace_id)
            return len(list((await session.execute(stmt)).scalars().all()))


class QdrantVectorStore(VectorStore):
    name = "qdrant"
    DENSE_VECTOR = "dense"
    SPARSE_VECTOR = "sparse"

    def __init__(self) -> None:
        from qdrant_client import AsyncQdrantClient

        self._client = AsyncQdrantClient(
            url=settings.qdrant_url,
            api_key=settings.qdrant_api_key or None,
            timeout=30,
        )
        self._collection = settings.qdrant_collection
        self._dim: int | None = None

    async def ensure_ready(self, dim: int) -> None:
        from qdrant_client import models

        if self._dim == dim:
            return
        exists = await self._client.collection_exists(self._collection)
        if exists:
            info = await self._client.get_collection(self._collection)
            vectors = info.config.params.vectors
            existing_dim = None
            if isinstance(vectors, dict) and self.DENSE_VECTOR in vectors:
                existing_dim = vectors[self.DENSE_VECTOR].size
            if existing_dim and existing_dim != dim:
                raise RuntimeError(
                    f"Qdrant collection '{self._collection}' has dim {existing_dim}, expected {dim}. "
                    "Use a new collection name or re-index."
                )
        else:
            await self._client.create_collection(
                collection_name=self._collection,
                vectors_config={
                    self.DENSE_VECTOR: models.VectorParams(size=dim, distance=models.Distance.COSINE)
                },
                sparse_vectors_config={
                    self.SPARSE_VECTOR: models.SparseVectorParams(index=models.SparseIndexParams(on_disk=False))
                },
            )
            for field_name in ("workspace_id", "document_id", "chunk_id"):
                await self._client.create_payload_index(
                    collection_name=self._collection,
                    field_name=field_name,
                    field_schema=models.PayloadSchemaType.KEYWORD,
                )
        self._dim = dim

    async def upsert(
        self, records: list[VectorRecord], session: AsyncSession | None = None
    ) -> None:
        from qdrant_client import models

        # Qdrant lives outside the relational transaction; the session is ignored.
        del session
        if not records:
            return
        await self.ensure_ready(len(records[0].dense))
        points = []
        for record in records:
            indices = sorted(record.sparse.keys())
            points.append(
                models.PointStruct(
                    id=str(record.chunk_id),
                    vector={
                        self.DENSE_VECTOR: record.dense,
                        self.SPARSE_VECTOR: models.SparseVector(
                            indices=indices, values=[record.sparse[i] for i in indices]
                        ),
                    },
                    payload={
                        "chunk_id": str(record.chunk_id),
                        "document_id": str(record.document_id),
                        "workspace_id": str(record.workspace_id),
                    },
                )
            )
        await self._client.upsert(collection_name=self._collection, points=points, wait=True)

    def _filter(self, workspace_id: uuid.UUID, document_ids: list[uuid.UUID] | None):  # type: ignore[no-untyped-def]
        from qdrant_client import models

        conditions = [
            models.FieldCondition(
                key="workspace_id", match=models.MatchValue(value=str(workspace_id))
            )
        ]
        if document_ids:
            conditions.append(
                models.FieldCondition(
                    key="document_id",
                    match=models.MatchAny(any=[str(d) for d in document_ids]),
                )
            )
        return models.Filter(must=conditions)

    async def delete_document(self, document_id: uuid.UUID, workspace_id: uuid.UUID) -> None:
        from qdrant_client import models

        await self._client.delete(
            collection_name=self._collection,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="document_id", match=models.MatchValue(value=str(document_id))
                        ),
                        models.FieldCondition(
                            key="workspace_id", match=models.MatchValue(value=str(workspace_id))
                        ),
                    ]
                )
            ),
            wait=True,
        )

    async def delete_workspace(self, workspace_id: uuid.UUID) -> None:
        from qdrant_client import models

        await self._client.delete(
            collection_name=self._collection,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="workspace_id", match=models.MatchValue(value=str(workspace_id))
                        )
                    ]
                )
            ),
            wait=True,
        )

    async def search_dense(
        self,
        workspace_id: uuid.UUID,
        vector: list[float],
        limit: int,
        document_ids: list[uuid.UUID] | None = None,
    ) -> list[SearchHit]:
        result = await self._client.query_points(
            collection_name=self._collection,
            query=vector,
            using=self.DENSE_VECTOR,
            query_filter=self._filter(workspace_id, document_ids),
            limit=limit,
            with_payload=True,
        )
        return [
            SearchHit(
                chunk_id=uuid.UUID(str(point.payload["chunk_id"])),
                score=float(point.score),
                rank=rank,
            )
            for rank, point in enumerate(result.points)
            if point.payload
        ]

    async def search_sparse(
        self,
        workspace_id: uuid.UUID,
        query_text: str,
        limit: int,
        document_ids: list[uuid.UUID] | None = None,
    ) -> list[SearchHit]:
        from qdrant_client import models

        from app.rag.embeddings import sparse_encode, sparse_to_lists

        indices, values = sparse_to_lists(sparse_encode(query_text))
        if not indices:
            return []
        result = await self._client.query_points(
            collection_name=self._collection,
            query=models.SparseVector(indices=indices, values=values),
            using=self.SPARSE_VECTOR,
            query_filter=self._filter(workspace_id, document_ids),
            limit=limit,
            with_payload=True,
        )
        return [
            SearchHit(
                chunk_id=uuid.UUID(str(point.payload["chunk_id"])),
                score=float(point.score),
                rank=rank,
            )
            for rank, point in enumerate(result.points)
            if point.payload
        ]

    async def count(self, workspace_id: uuid.UUID | None = None) -> int:
        from qdrant_client import models

        try:
            info = await self._client.get_collection(self._collection)
        except Exception:
            return 0
        if workspace_id is None:
            return int(info.points_count or 0)
        result = await self._client.count(
            collection_name=self._collection,
            count_filter=models.Filter(
                must=[
                    models.FieldCondition(
                        key="workspace_id", match=models.MatchValue(value=str(workspace_id))
                    )
                ]
            ),
            exact=True,
        )
        return int(result.count)


_store: VectorStore | None = None


def get_vector_store() -> VectorStore:
    global _store
    if _store is None:
        _store = QdrantVectorStore() if settings.vector_store == "qdrant" else LocalVectorStore()
    return _store


def reset_vector_store() -> None:
    global _store
    _store = None
