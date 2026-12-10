# Resume description

Copy-ready material for the DocMind AI 2.0 project. Every number below was measured in
this checkout; see [Testing](TESTING.md) and [Evaluation](EVALUATION.md) for the evidence.

## One-line summary

Built a production-oriented document-intelligence SaaS with hybrid retrieval, validated
citations and streamed grounded answers, using FastAPI, Next.js, PostgreSQL/Qdrant
adapters and a zero-service local profile.

## Short resume bullet

> **DocMind AI 2.0 — Full-stack document intelligence (FastAPI, Next.js, RAG)**
> Designed and built a multi-tenant SaaS that ingests PDF/DOCX/XLSX/CSV/images, indexes
> them with dense + BM25 hybrid retrieval and reranking, and streams cited answers.
> Implemented rotating refresh-token auth, RBAC/workspace isolation, AI Studio tools,
> analytics, admin console, Docker/CI, and a 56-question retrieval benchmark.

## Detailed bullets

- **Hybrid RAG pipeline.** Built page-aware parsing, token-aware chunking, dense
  embeddings (`BAAI/bge-small-en-v1.5`, 384-d), BM25 sparse search, Reciprocal Rank
  Fusion, near-duplicate removal and reranking, with a deterministic offline fallback for
  every model.
- **Grounded answers you can inspect.** Streamed SSE answers over POST + `fetch`, validated
  every `[n]` citation against retrieved chunks, rewrote valid markers into links to the
  stored passage, and dropped unsupported ones. Refuses when evidence is insufficient.
- **Authentication and tenancy.** Argon2id passwords, short-lived HS256 access tokens,
  rotating refresh tokens in HttpOnly cookies with reuse detection, email verification,
  password reset, optional Google OAuth, RBAC (`owner`/`editor`/`viewer`) and
  workspace-scoped queries that return `404` across tenants.
- **Document engine.** PDF/DOCX/TXT/CSV/XLSX/PNG/JPG ingestion with magic-byte and
  filename validation, SHA-256 duplicate detection, storage quotas, OCR path, idempotent
  re-indexing, retryable jobs and cascade cleanup on delete.
- **AI Studio.** Summaries, cross-document comparison, quizzes, flashcards and structured
  extraction, each with a provider-backed path and a deterministic offline algorithm so
  the product works without an LLM key.
- **Operations.** Usage/latency/token telemetry, analytics and admin dashboards backed by
  real aggregates, audit logs, rate limiting (Redis or in-process), security headers,
  health/readiness probes, Alembic migrations, Dockerfiles, Compose and GitHub Actions CI.
- **Verified quality.** 41 backend tests across auth, ingestion, retrieval, citations,
  studio, RBAC and analytics; 16 frontend tests; a 39-check live smoke suite against real
  PDFs; and a 56-question benchmark where hybrid + rerank reached **MRR@5 0.973** and
  **top-1 page accuracy 0.946**.
- **Frontend.** Next.js App Router (React 19, TypeScript strict), TanStack Query,
  React Hook Form + Zod, Tailwind, Recharts, PDF.js viewer, in-memory access token,
  deduplicated session bootstrap, responsive app shell and accessible components.

## Full project paragraph

DocMind AI 2.0 is a production-oriented document-intelligence SaaS. Users upload real
documents and ask questions; the system retrieves evidence with a hybrid dense + BM25
pipeline fused by Reciprocal Rank Fusion, reranks it, and streams an answer whose
citations are validated server-side and linked to the exact stored passage. The backend is
FastAPI with async SQLAlchemy 2.0, PostgreSQL/Qdrant/Redis/Celery production adapters, and
a zero-service SQLite/SQL-vector/inline-ingestion profile for local development. Auth uses
Argon2id, short-lived JWT access tokens and rotating refresh tokens in HttpOnly cookies
with reuse detection, plus RBAC and workspace isolation. AI Studio adds summaries,
comparisons, quizzes, flashcards and extraction; analytics and an admin console are backed
by persisted telemetry. The frontend is Next.js App Router with TypeScript strict, TanStack
Query, React Hook Form/Zod, Recharts and PDF.js. The project is verified by 41 backend
tests, 16 frontend tests, a 39-check end-to-end smoke suite, a clean production build and a
56-question retrieval benchmark.

## Skills demonstrated

| Area | Evidence |
| --- | --- |
| Backend | FastAPI, Pydantic v2, async SQLAlchemy 2.0, Alembic, Celery, Redis, PostgreSQL, SQLite |
| RAG / IR | Dense + BM25 hybrid retrieval, RRF, reranking, chunking, citation validation, query rewriting, guardrails |
| Frontend | Next.js App Router, React 19, TypeScript strict, TanStack Query, RHF + Zod, Tailwind, PDF.js, Recharts |
| Security | Argon2id, JWT, refresh rotation/reuse detection, HttpOnly cookies, RBAC, tenant isolation, upload hardening, rate limiting |
| Platforms | Docker, Docker Compose, GitHub Actions, S3-compatible storage, Qdrant |
| Quality | pytest, pytest-asyncio, Vitest, Testing Library, Playwright-style live smoke, offline retrieval benchmark |

## Interview talking points

1. **Why hybrid retrieval?** Dense similarity misses exact identifiers and rare terms;
   BM25 misses paraphrase. RRF rewards agreement without score calibration. The benchmark
   shows fusion raising MRR from `0.828` to `0.929`, and reranking raising top-1 page
   accuracy to `0.946`.
2. **How are citations trustworthy?** The model only emits numeric markers. The backend
   maps each marker to a retrieved chunk, rewrites it to a chunk-ID link, and deletes
   anything invalid. The UI fetches the stored chunk, so a citation cannot point at an
   arbitrary URL.
3. **Why an extractive provider?** It keeps the whole pipeline runnable and honest without
   an API key. It is explicitly labelled, never presented as an LLM. Real providers sit
   behind the same interface.
4. **Why rotating refresh tokens?** Short access-token lifetime limits exposure; rotation
   with family revocation detects replay. The access token stays in memory and the refresh
   cookie is HttpOnly and path-scoped.
5. **What was the hardest bug?** SQLite write contention during background ingestion. The
   fix was to finish request-owned writes before dispatching ingestion and keep chunks and
   vectors in one transaction; tests and the smoke suite now cover cleanup and isolation.
6. **How do you avoid fake metrics?** Analytics read persisted usage rows; the benchmark
   runs the real parser/embedder/vector store and writes a timestamped report. The README
   links to that report and calls out the small-corpus limitation.

## Honest scope notes

Use these if asked what was **not** exercised in the build environment:

- Docker was unavailable, so the Compose stack and images were authored but not run
  locally; CI validates tests, migrations and the frontend build.
- No LLM, SMTP or Google OAuth credentials were available. The corresponding adapters
  exist; the verified runtime used the deterministic extractive provider and development
  token affordances.
- The benchmark corpus is three short PDFs (9 chunks). Recall@5 saturates; MRR and top-1
  page accuracy are the meaningful signals.
- There is no built-in 2FA or enterprise SSO beyond optional Google OAuth.
