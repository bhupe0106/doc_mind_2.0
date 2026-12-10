# DocMind AI 2.0 — Implementation Plan

## 1. Repository assessment

- Starting state: empty directory (no git repository, no source).
- Available tooling: Python 3.15, Node.js 22, npm 10, git. **Docker is not installed on this machine.**
- Therefore the primary reproducible runtime for verification is a *native local profile*:
  SQLite (async) + filesystem storage + in-process vector index, with zero external services.
- The production profile is PostgreSQL + Redis + Qdrant + S3-compatible storage + Celery, provided via
  `docker-compose.yml` and adapter implementations that are selected through environment variables.

## 2. Architectural decisions (ADR summary)

| # | Decision | Reason |
|---|----------|--------|
| ADR-1 | Modular monorepo `apps/api` (FastAPI) + `apps/web` (Next.js) | Matches requested layout; independent deploy targets (Render/Vercel). |
| ADR-2 | Async SQLAlchemy 2.0 with `asyncpg` in prod and `aiosqlite` for the local profile | One ORM layer, portable, enables verification on a laptop without Docker. UUIDs stored as native `Uuid` type. |
| ADR-3 | Pluggable infrastructure adapters (vector store, cache, storage, queue, LLM, embeddings, reranker) | Requirement to run a lightweight dev profile and to avoid hard dependencies on Docker/Qdrant in CI and tests. |
| ADR-4 | Qdrant vector store is the production default; `local` vector store persists dense + sparse vectors in SQL (numpy cosine + BM25) | Real hybrid retrieval must work in every profile; no mock search. |
| ADR-5 | Provider interface with Groq (default), OpenAI, Ollama, and a deterministic **extractive** provider used only when no LLM credential is configured. It is labelled `local-extractive` in API responses and UI. | The product must be honest: no fabricated LLM output, but the pipeline remains verifiable without keys. |
| ADR-6 | Refresh tokens in HttpOnly cookies, access token held in memory only | No tokens in localStorage (requirement §4). Next.js and API share `localhost` in dev so `SameSite=Lax` cookies work cross-port. |
| ADR-7 | Celery for production ingestion + an in-process background runner (`INGEST_MODE=inline`) for dev/CI | Workers need Redis/RabbitMQ; the core workflow must still be executable locally. Both call the same idempotent ingestion service. |
| ADR-8 | SSE over `fetch` streams (POST) rather than `EventSource` | Streaming endpoint requires an Authorization header and a JSON body; POST + `text/event-stream` is supported by the browser Fetch API. |
| ADR-9 | Optional heavy ML extras (`sentence-transformers`, cross-encoder) and optional Tesseract | Hardware-limited machines can disable them; hash-embedding fallback is deterministic and clearly labelled. |
| ADR-10 | Rate limiting with Redis when available, in-memory token bucket otherwise | Fail-safe local development, real distributed limiting in production. |
| ADR-11 | Testing DB/vector isolation: per-test SQLite file + local vector store with unique collection namespace | Integration tests exercise real SQL and real retrieval logic, no mocks for storage/vector layers. |

## 3. Phases

1. **Foundation** — monorepo, config, DB models, Alembic, auth (Argon2, JWT access, rotating refresh, email
   verification, password reset, RBAC), health/ready endpoints.
2. **Document engine** — upload validation, SHA-256 dedupe, local/S3 storage, PyMuPDF/DOCX/XLSX/CSV/TXT/image
   parsing, OCR detection, table extraction, token-aware chunking, dense+sparse embeddings, vector indexing,
   background jobs, retry, cascade cleanup.
3. **Advanced RAG** — query rewriting, hybrid retrieval, RRF, cross-encoder/lexical reranking, grounding
   guardrails, citation validation, SSE streaming, provider adapters, usage logging.
4. **Frontend** — landing, auth, dashboard, documents, chat with citation viewer, workspace UI, theme.
5. **Advanced features** — summaries, comparison, quizzes, flashcards, structured extraction, workspaces,
   members/permissions, activity log.
6. **Production features** — analytics (real aggregates), admin panel, caching, rate limiting, security headers,
   audit logs.
7. **Verification** — migrations, pytest suite, vitest, Playwright, real PDF ingestion, real retrieval,
   evaluation benchmark (dense vs hybrid vs hybrid+rerank).
8. **Delivery** — Dockerfiles, compose, CI, deploy docs, final report.

## 4. Verification strategy

- Backend: pytest (unit + integration on real SQLite + local vector store), mocked LLM boundaries.
- Frontend: vitest (pure logic + component smoke), Playwright end-to-end against running stack.
- RAG eval: labelled dataset (50 questions), executed offline through the real retriever, report generated from
  measured numbers only.
- Every metric displayed in the UI is queried from the database; no seeded/fabricated analytics.

## 5. Explicit non-goals / limitations to document

- OCR requires a system Tesseract binary; the pipeline degrades to "scanned page detected, OCR unavailable" and
  records why in the job log.
- Cross-encoder reranking requires `sentence-transformers`; otherwise a deterministic lexical+semantic reranker is
  used and the response reports which reranker ran.
- Prompt-injection defences are heuristic (document fencing, instruction-pattern redaction, no tool execution from
  document text); they reduce but cannot eliminate risk.
- Email delivery is SMTP-based; without SMTP the development profile exposes verification/reset tokens to the
  client *only* when `APP_ENV=development`.
