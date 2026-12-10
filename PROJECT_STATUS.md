# DocMind AI 2.0 — Project Status

Last updated: 2026-12-09 (UTC)

## Current phase: 6 — Verification & hardening (complete)

The core workflow has been built and verified end to end: register → upload a real PDF →
parse/chunk/embed/index → ask → streamed grounded answer → citations open the real source
→ persistence → summary → comparison → analytics → access control → deletion cleanup.
The frontend, tests, evaluation, Docker/CI assets and documentation are in place.

## Verified working today

### Backend

The FastAPI API runs on `http://127.0.0.1:8010` and passes the full end-to-end smoke
suite against a real database, real PDF files and real embeddings:

```
scripts/smoke_test.py  ->  39 passed, 0 failed
```

Covered by the passing suite:

- health/readiness, registration, login, authenticated profile
- personal workspace provisioning, unsupported-upload rejection
- PDF upload, background ingestion (parse → chunk → embed → index), duplicate detection
- chunk + page-count persistence
- conversation creation, SSE token streaming, grounded answer with citations
- follow-up query rewriting and follow-up answer with citations
- conversation history persistence, citation page numbers, citation → source chunk lookup
- executive summary, document comparison, quiz, flashcards, structured extraction
- analytics dashboard, usage and latency aggregation
- cross-user document/conversation/workspace isolation (404s)
- refresh-token rotation, deletion + vector/chunk cleanup, logout, refresh rejection
  after logout

Backend test suite:

```
cd apps/api && pytest  ->  41 passed
```

Alembic upgrade/check/downgrade verified; the initial migration creates 24 tables.

### Frontend

- `npx tsc --noEmit` — clean
- `npm run lint` — passes (one informational React Hook Form `watch` warning)
- `npm test` — **16 passed**
- `npm run build` — succeeds (Next.js 16 App Router, standalone output)

Runtime workflow verified in a real browser against the live API:

- register → dashboard; upload a real Q3 PDF (3 pages, 3 chunks, bge-small 384-d)
- document detail renders all 3 PDF pages with PDF.js
- streamed grounded chat answer with 3 validated citations (cross-encoder reranker active)
- citation viewer opened the real stored passage (relevance score 0.984)
- executive summary, comparison, quiz and extraction
- analytics populated from real telemetry
- admin console denied for a non-admin user
- document deletion returned 200 and cleaned up derived data

### Retrieval evaluation

`evaluation/benchmark.py` indexed the three sample PDFs with the real parser, chunker,
`BAAI/bge-small-en-v1.5` embedder and vector store, then scored 56 labelled questions:

| Strategy | Recall@5 | MRR@5 | Top-1 page accuracy | Avg latency |
| --- | --- | --- | --- | --- |
| dense | 1.000 | 0.828 | 0.696 | 27.4 ms |
| hybrid (RRF) | 1.000 | 0.929 | 0.857 | 32.0 ms |
| hybrid + rerank | 1.000 | 0.973 | 0.946 | 36.2 ms |

Report: `evaluation/reports/benchmark_20261209T154714Z.{md,json}`. The corpus is small
(3 documents, 9 chunks), so recall saturates; MRR and top-1 page accuracy are the
discriminating metrics.

## Completed

- [x] Monorepo layout (`apps/api`, `apps/web`, `docs`, `evaluation`, `scripts`)
- [x] Configuration, async SQLAlchemy 2.0 database layer, SQLite WAL + busy_timeout
- [x] Full domain model: users, refresh/verification/reset tokens, workspaces, members,
      folders, activity, documents, chunks, embedding points, jobs, conversations,
      messages, citations, summaries, comparisons, quizzes, flashcards, extractions,
      feedback, usage logs, audit logs
- [x] Alembic initial migration + upgrade/check/downgrade verification
- [x] Auth: Argon2id, short-lived JWT access tokens, rotating refresh tokens in HttpOnly
      cookies with reuse detection, email verification, password reset, optional Google
      OAuth, RBAC, workspace isolation
- [x] Document ingestion: PDF/DOCX/TXT/CSV/XLSX/PNG/JPG parsing, OCR path, chunking,
      dense + sparse embeddings, idempotent re-index, cleanup on delete
- [x] Hybrid retrieval: dense + BM25 sparse, RRF fusion, near-duplicate removal, reranking
- [x] Grounded chat: SSE streaming (POST + fetch stream), citations validated against
      retrieved chunks, citation links rewritten, message/citation/usage persistence
- [x] Pluggable providers: Groq/OpenAI/Ollama + deterministic `extractive` fallback
- [x] AI Studio: summary, comparison, quiz, flashcards, structured extraction
      (LLM path + deterministic offline algorithms)
- [x] Analytics, admin, audit/usage logging, rate limiting, security middleware
- [x] Next.js frontend: landing, auth, dashboard, documents, chat + citation viewer,
      studio, analytics, admin, settings
- [x] Frontend tests (Vitest + Testing Library), strict typecheck, lint, production build
- [x] Sample real PDFs in `docs/sample_documents/`
- [x] End-to-end smoke suite (`scripts/smoke_test.py`)
- [x] Backend pytest suite (41 tests) across auth, documents, chat, retrieval, studio,
      workspaces/RBAC, analytics/admin and security primitives
- [x] Evaluation dataset (56 labelled questions) + benchmark
      (dense vs hybrid vs hybrid + rerank)
- [x] Dockerfiles for API and web, `docker-compose.yml` production-style stack
- [x] GitHub Actions CI: backend tests + migration check, frontend lint/typecheck/test/build
- [x] Documentation set: README, ARCHITECTURE, DATA_MODEL, API, SECURITY, TESTING,
      EVALUATION, DEPLOYMENT, TROUBLESHOOTING, RESUME

## Fixes completed

### Backend

- SQLite "database is locked" during ingestion: request-scoped writes now finish before
  inline ingestion is dispatched; chunks and local vectors share one transaction.
- Citation foreign-key failure: the assistant message is flushed before citation rows.
- Cross-encoder reranker is not a calibrated probability model; the absolute relevance
  threshold now applies only to calibrated (lexical) scorers, otherwise candidates are
  ranked and truncated instead of being wrongly discarded.
- Follow-up questions starting with a conjunction ("And …") are now treated as
  context-dependent and rewritten.
- Logging noise (aiosqlite/SQLAlchemy/sentence-transformers debug) suppressed at INFO.

### Frontend / runtime

- Cross-site cookie failure (`localhost` vs `127.0.0.1`) fixed by standardising on
  `NEXT_PUBLIC_API_URL=http://localhost:8010`.
- `refreshAccessToken` could clobber a newer token; added a `tokenAtStart` guard.
- Refresh-token reuse from React StrictMode's double bootstrap; added a module-level
  `bootstrapPromise` dedupe.
- Documents page auto-refresh ignored `pending`/`uploading` and held stale status options;
  fixed polling and the `Document.status` type / `StatusBadge`.
- Naive UTC timestamps were parsed as local time ("6h ago"); `parseDate` now appends `Z`.
- Comparison evidence tables rendered raw pipes; added table and italic support to the
  markdown renderer.
- PDF.js render call updated to the current `{ canvas, canvasContext, viewport }` API.
- Removed an invalid `loading` prop on the verify-email button.
- Next 16 tooling: flat ESLint config (`eslint .`), `typedRoutes` moved out of
  `experimental`, `next dev -p <port>` for non-default ports.

## Verification matrix

| Check | Command | Result |
| --- | --- | --- |
| Backend tests | `cd apps/api && pytest` | 41 passed |
| Migrations | `cd apps/api && alembic upgrade head && alembic check` | clean |
| Frontend types | `cd apps/web && npm run typecheck` | clean |
| Frontend lint | `cd apps/web && npm run lint` | clean (1 informational warning) |
| Frontend tests | `cd apps/web && npm test` | 16 passed |
| Production build | `cd apps/web && npm run build` | success |
| Live smoke | run API, `python scripts/smoke_test.py` | 39/39 checks |
| Retrieval benchmark | `python evaluation/benchmark.py` | see table above |

## Environment notes

- Python 3.15.1 (`.venv`), FastAPI + SQLAlchemy 2.0 + aiosqlite
- Node 22.13.0 / npm 10.9.2
- Docker: not installed locally → local profile uses SQLite + SQL-backed vector store +
  inline ingestion. Production adapters for PostgreSQL, Qdrant, Redis, Celery and S3 are
  implemented but were not exercised locally. Compose/Dockerfiles are unverified locally.
- LLM keys: none available → `LLM_PROVIDER=extractive` (deterministic, non-LLM baseline,
  explicitly labelled in API responses and UI). Set `GROQ_API_KEY`/`OPENAI_API_KEY` to use
  a real model.
- SMTP and Google OAuth credentials: none available → adapters implemented, not exercised
  end to end. Development token affordances are gated on `APP_ENV=development`.
- Embeddings: `BAAI/bge-small-en-v1.5` (sentence-transformers) with hash fallback.
- Reranker: `cross-encoder/ms-marco-MiniLM-L-6-v2`; the benchmark quantifies the lexical
  and hybrid stages. The default benchmark run used the lexical reranker for
  determinism/offline reproducibility.
- Port 8000 is occupied by an unrelated process; the local API uses 8010 and the web app
  3010.
- No git repository has been initialised in this workspace; no commit or deployment was
  performed.

## Remaining limitations

- [ ] Docker Compose stack and images have not been run locally (Docker unavailable);
      validate in CI/staging before production use.
- [ ] Real Groq/OpenAI/Ollama generation, SMTP delivery and Google OAuth were not
      exercised end to end because credentials were unavailable.
- [ ] The benchmark corpus is small (3 PDFs / 9 chunks); recall@5 saturates. Re-run on a
      representative corpus before making large-scale claims.
- [ ] No Playwright suite is included; browser workflow verification was performed
      manually at runtime, alongside Vitest and the live HTTP smoke suite.
- [ ] No 2FA or enterprise SSO beyond optional Google OAuth.
