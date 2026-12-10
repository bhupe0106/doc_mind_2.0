# Architecture

DocMind AI 2.0 is split into a stateless FastAPI API and a Next.js App Router frontend. Every
external dependency is behind an interface with a zero-service default, so the same code runs
locally without infrastructure and in production with managed services.

## Runtime topology

```
┌─────────────────────────────┐        ┌──────────────────────────────┐
│ Next.js (apps/web)          │  HTTPS │ FastAPI (apps/api)           │
│  · App Router + RSC         │ ─────► │  · /api/v1 routers           │
│  · TanStack Query           │  SSE   │  · auth, RBAC, rate limiting │
│  · in-memory access token   │ ◄───── │  · RAG pipeline              │
│  · HttpOnly refresh cookie  │        │  · studio + analytics        │
└─────────────────────────────┘        └───────────────┬──────────────┘
                                                       │
              ┌────────────────┬───────────────────────┼────────────────────┐
              ▼                ▼                       ▼                    ▼
        SQLAlchemy       Vector store            Providers           Object storage
     SQLite | Postgres   SQL+numpy | Qdrant   Groq/OpenAI/Ollama    local | S3
                              │               | extractive
                              ▼
                       Redis (cache, rate limit)  ·  Celery (ingestion) — production only
```

## Backend layers (`apps/api/app`)

| Package | Responsibility |
| --- | --- |
| `api/v1` | Thin HTTP routers per domain: auth, users, workspaces, documents, conversations/chat, studio, analytics, admin, providers. |
| `services` | Business logic: `auth_service`, `documents`, `ingestion`, `studio`, `analytics`, `usage`, `storage`, `email`. |
| `core` | Settings, async engine/session, security primitives, cookies, errors, logging, rate limiting. |
| `models` | SQLAlchemy 2.0 declarative models and enums. |
| `schemas` | Pydantic request/response models. |
| `rag` | `parser`, `chunker`, `embeddings`, `vector_store`, `retriever`, `reranker`, `citations`, `guardrails`, `generator`, `pipeline`, `query_rewriter`, `ocr`. |
| `providers` | LLM adapters behind a common interface, including the deterministic `extractive` provider. |
| `middleware` | Request context, security headers, rate limiting. |
| `workers` | Celery app and ingestion/cleanup tasks (production profile). |

### Request lifecycle (chat)

1. `POST /api/v1/conversations/{id}/messages` authenticates, resolves the workspace and
   checks membership.
2. The user message is persisted before generation starts.
3. Optional query rewriting turns context-dependent follow-ups into standalone queries.
4. `retriever.retrieve` runs dense and sparse search, fuses with RRF, dedupes near-identical
   chunks, reranks and applies the calibrated relevance threshold when appropriate.
5. `guardrails` decides whether the evidence is sufficient; if not, a refusal is streamed.
6. The generator produces an answer with `[n]` markers. `citations` validates each marker
   against the retrieved set and rewrites valid ones to `[Document — Page N](cite:<chunk-id>)`.
7. The assistant message is flushed, citation rows are written, usage/latency are recorded,
   and the stream emits `token`, `citation`, `meta` and `done` events.

### Ingestion lifecycle

`POST /api/v1/documents/upload` validates size/extension, computes a checksum for duplicate
detection, stores the file, creates a `Document` + `DocumentJob`, and dispatches ingestion
after the request-owned writes commit.

Ingestion is idempotent: parse → chunk (page-aware, heading-aware) → embed dense + sparse →
upsert vectors → persist chunks and vectors in one transaction → mark indexed. Deleting a
document removes its chunks, vectors, jobs and storage object.

## Frontend structure (`apps/web`)

| Path | Purpose |
| --- | --- |
| `app/(marketing)` | Public landing page. |
| `app/(auth)` | Login, register, forgot/reset password, email verification. |
| `app/(app)` | Protected shell: sidebar, workspace switcher, dashboard, documents, chat, AI Studio, analytics, admin, settings. |
| `components/ui` | Design-system primitives: button, input, card, dialog, badge, feedback, toast. |
| `components` | Domain components: PDF viewer, markdown renderer, page header, provider contexts. |
| `lib/api.ts` | Fetch wrapper, refresh-token rotation, SSE parser, upload/download helpers. |
| `lib/types.ts` | Shared API types. |

### Session model

- The access token lives **in memory only** (`lib/api.ts`), never in `localStorage`.
- A rotating refresh token lives in an HttpOnly, `SameSite=Lax` cookie scoped to
  `/api/v1/auth`.
- On load, one shared bootstrap promise calls `refresh` then `me`. Deduplicating this across
  React StrictMode's double-mount avoids sending the same rotating cookie twice, which the
  server treats as token reuse and would otherwise revoke.

## Retrieval

| Stage | Implementation |
| --- | --- |
| Dense | `sentence-transformers` `BAAI/bge-small-en-v1.5` (384-d) or a deterministic hash embedder. |
| Sparse | BM25 over expanded, lightly stemmed content tokens with smoothed positive IDF. |
| Fusion | Reciprocal Rank Fusion (`k=60`). |
| Dedupe | Jaccard ≥ 0.85 on token sets. |
| Rerank | Cross-encoder when available, deterministic lexical scorer otherwise. |
| Threshold | `MIN_RELEVANCE_SCORE` applies only to calibrated scorers; cross-encoder logits are ranked relatively. |

## Design principles

- **No mocks in the happy path.** Local defaults are real, deterministic implementations, not
  fakes: the hash embedder is a real feature-hash vectoriser, the lexical reranker is a real
  scorer, and the extractive provider really composes answers from retrieved sentences.
- **Isolation by construction.** Repository/query helpers are workspace-scoped; cross-tenant
  reads return 404 rather than leaking existence.
- **Evidence over fluency.** Invalid citations are removed, and refusals are preferred to
  unsupported claims.
