# DocMind AI 2.0

Document intelligence with grounded, inspectable answers. Upload real documents, ask
questions, and follow every claim back to the exact passage it came from.

DocMind AI 2.0 is a production-oriented SaaS reference implementation: a **FastAPI**
backend with a hybrid RAG pipeline and a **Next.js** frontend, built to run either as a
zero-service local profile (SQLite + in-process vectors + inline ingestion) or as a
full stack (PostgreSQL + Qdrant + Redis + Celery).

---

## What it does

- **Grounded chat** — streamed answers over your documents. The model emits `[n]` markers,
  the backend validates them against retrieved chunks, rewrites them into links to the
  real source chunk, and drops anything it cannot verify.
- **Citation viewer** — every citation opens the exact stored passage with document name,
  page number and retrieval score.
- **Hybrid retrieval** — dense embeddings + BM25 sparse search, Reciprocal Rank Fusion,
  near-duplicate removal, then reranking.
- **AI Studio** — summaries, cross-document comparison, quizzes, flashcards and structured
  extraction, each with a deterministic offline path so the app is usable without an LLM
  key.
- **Full auth** — Argon2 passwords, short-lived JWT access tokens, rotating refresh tokens
  in HttpOnly cookies, email verification, password reset, optional Google OAuth, RBAC and
  workspace isolation.
- **Multi-workspace** — personal workspace on registration, membership roles, per-workspace
  documents, conversations and analytics.
- **Analytics & admin** — persisted usage, latency and token telemetry, admin console,
  audit logs, provider health.
- **Formats** — PDF, DOCX, TXT, CSV, XLSX, PNG, JPG (with an OCR path for scanned pages).

Nothing in this repository reports invented metrics. The evaluation numbers below come from
an actual run against the three bundled sample PDFs.

---

## Architecture at a glance

```
Browser (Next.js App Router, React 19, TanStack Query)
   │  fetch + SSE (POST stream)
   ▼
FastAPI (/api/v1)
   ├─ auth        Argon2 · JWT access · rotating refresh cookie · RBAC
   ├─ ingestion   parse → chunk → embed → index (inline or Celery)
   ├─ retrieval   dense + sparse + RRF + rerank + citation validation
   ├─ studio      summary / compare / quiz / flashcards / extraction
   ├─ analytics   usage, latency, tokens, feedback
   └─ admin       users, jobs, audit, storage, provider health
        │
        ├─ SQLAlchemy 2.0 ── SQLite (local) | PostgreSQL (prod)
        ├─ Vector store  ─── SQL + numpy/BM25 (local) | Qdrant (prod)
        ├─ Providers  ────── Groq | OpenAI | Ollama | extractive fallback
        └─ Storage  ──────── local disk | S3-compatible
```

The full component map is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

---

## Quickstart — local zero-service profile

Requirements: Python 3.12+, Node 20+ and npm. No Docker, database server or API keys needed.

### Backend

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
source .venv/bin/activate
pip install -r apps/api/requirements-dev.txt

cp .env.example .env            # then edit SECRET_KEY and any optional keys

# Apply migrations (SQLite file is created under ./data)
cd apps/api
alembic upgrade head
cd ../..

# Run the API
.venv/Scripts/python.exe -m uvicorn app.main:app --app-dir apps/api --host 127.0.0.1 --port 8010
```

Health check: `http://127.0.0.1:8010/api/health` · API docs: `http://127.0.0.1:8010/api/docs`.

> Port 8000 is a common default but may be occupied; the examples use **8010**. Use whatever
> port you expose and keep the frontend URL in sync.

### Frontend

```bash
cd apps/web
npm install
echo "NEXT_PUBLIC_API_URL=http://localhost:8010" > .env.local
npm run dev
```

Open `http://localhost:3000`. If that port is busy, run `npx next dev -p 3010` and add
`http://localhost:3010` to `CORS_ORIGINS` in the backend `.env`.

> Frontend and API must share the **same site** (`localhost` for both, or `127.0.0.1` for
> both). The refresh cookie is `SameSite=Lax`; mixing `localhost` and `127.0.0.1` makes the
> browser treat them as different sites and the session will not survive a reload.

### First run

1. Create an account (a personal workspace is provisioned automatically).
2. Upload `docs/sample_documents/Q3_Financial_Report.pdf`.
3. Wait for status to become **indexed**.
4. Ask “What was total revenue in the third quarter?” and open a citation.

---

## Testing

| Suite | Command | Result (this checkout) |
| --- | --- | --- |
| Backend unit + integration | `cd apps/api && pytest` | **41 passed** |
| Frontend unit | `cd apps/web && npm test` | **16 passed** |
| End-to-end smoke (real DB/PDFs) | run API, then `python scripts/smoke_test.py` | **39/39 checks** |
| Frontend types | `cd apps/web && npm run typecheck` | clean |
| Frontend lint | `cd apps/web && npm run lint` | clean (1 informational RHF warning) |
| Production build | `cd apps/web && npm run build` | success |

The backend tests use deterministic hash embeddings, the lexical reranker and the extractive
provider, so they need no network. See [docs/TESTING.md](docs/TESTING.md) for what each suite
covers.

---

## Retrieval evaluation

`evaluation/benchmark.py` indexes the three sample PDFs with the real parser, chunker,
embedder (`BAAI/bge-small-en-v1.5`, 384-d) and vector store, then scores 56 labelled
questions across three strategies.

Latest run (`evaluation/reports/benchmark_20261209T154714Z.md`):

| Strategy | Recall@5 | MRR@5 | Top-1 page accuracy | Avg latency |
| --- | --- | --- | --- | --- |
| dense | 1.000 | 0.828 | 0.696 | 27.4 ms |
| hybrid (RRF) | 1.000 | 0.929 | 0.857 | 32.0 ms |
| hybrid + rerank | 1.000 | 0.973 | 0.946 | 36.2 ms |

Recall saturates because the corpus is small; MRR and top-1 page accuracy show the value of
fusion and reranking. Details and how to reproduce: [docs/EVALUATION.md](docs/EVALUATION.md).

---

## Production stack

```bash
export SECRET_KEY="$(openssl rand -hex 32)"
docker compose up --build
```

This starts PostgreSQL, Redis, Qdrant, a Celery worker, the API (running migrations on boot)
and the web app. See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

---

## Project layout

```
apps/api/        FastAPI app, SQLAlchemy models, RAG pipeline, workers, tests
apps/web/        Next.js App Router frontend, components, API client, tests
docs/            Architecture, data model, API, security, testing, evaluation, ops
evaluation/      Labelled questions, benchmark harness, generated reports
scripts/         End-to-end smoke test
```

---

## Configuration

All backend settings are environment variables (see `.env.example`). The most important:

| Variable | Default | Notes |
| --- | --- | --- |
| `DATABASE_URL` | SQLite file | `postgresql+asyncpg://…` in production |
| `VECTOR_STORE` | `local` | `qdrant` for production |
| `INGEST_MODE` | `inline` | `celery` for production |
| `EMBEDDING_BACKEND` | `auto` | sentence-transformers, falls back to hash |
| `RERANKER_BACKEND` | `auto` | cross-encoder, falls back to lexical |
| `LLM_PROVIDER` | `extractive` | set `groq`/`openai`/`ollama` with a key for generation |
| `MIN_RELEVANCE_SCORE` | `0.15` | applied only to calibrated (lexical) rerankers |
| `CORS_ORIGINS` | `http://localhost:3000` | comma-separated |

## Honest limitations

- With no LLM key the default provider is **`extractive`**: it composes answers from source
  sentences and is explicitly labelled as such in the API and UI. It is not a generative
  model. Add `GROQ_API_KEY` or `OPENAI_API_KEY` to switch.
- Docker, a real SMTP server and Google OAuth credentials were not available in the build
  environment, so those adapters are implemented but not exercised end to end here. The core
  workflow (register → upload → index → ask → streamed grounded answer → citations → studio →
  analytics → deletion) was verified against the live app.
- The bundled corpus is three short PDFs, which makes recall easy; the benchmark reports MRR
  and page accuracy alongside recall for that reason.

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Data model](docs/DATA_MODEL.md)
- [API reference](docs/API.md)
- [Security](docs/SECURITY.md)
- [Testing](docs/TESTING.md)
- [Evaluation](docs/EVALUATION.md)
- [Deployment](docs/DEPLOYMENT.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md)
- [Resume description](docs/RESUME.md)
