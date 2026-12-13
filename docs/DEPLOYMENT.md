# Deployment

DocMind has two supported profiles:

1. **Local zero-service profile** — SQLite + local filesystem + SQL vector store +
   inline ingestion. No Docker, database server, Redis, Qdrant or API key required.
2. **Production-style stack** — PostgreSQL + Redis + Qdrant + Celery + object storage,
   provided as Dockerfiles and `docker-compose.yml`.

The production adapters are implemented. Docker was not available in the build
environment, so the images and compose stack are authored and CI-checked at the source
level but were not executed locally; validate them in staging before relying on them.

## Local profile

### Prerequisites

- Python 3.12+ (this checkout was developed on 3.15)
- Node.js 20+ and npm

### Backend

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
source .venv/bin/activate
pip install -r apps/api/requirements-dev.txt

cp .env.example .env
# Edit SECRET_KEY. Everything else has a working local default.
```

Apply the schema and start the API:

```bash
cd apps/api
alembic upgrade head
cd ../..

.venv/Scripts/python.exe -m uvicorn app.main:app \
  --app-dir apps/api --host 127.0.0.1 --port 8010
```

Health: `http://127.0.0.1:8010/api/health`
Readiness: `http://127.0.0.1:8010/api/ready`
API docs: `http://127.0.0.1:8010/api/docs`

The local database defaults to `sqlite+aiosqlite:///./data/docmind.db`; uploads go to
`./storage`. Both directories are created on startup and are git-ignored.

### Frontend

```bash
cd apps/web
npm install
echo "NEXT_PUBLIC_API_URL=http://localhost:8010" > .env.local
npm run dev
```

Open `http://localhost:3000`. If port 3000 is occupied, use `npx next dev -p 3010` and add
`http://localhost:3010` to `CORS_ORIGINS` and `FRONTEND_URL` in the backend `.env`.

> `NEXT_PUBLIC_API_URL` is inlined at build time. For the production build, set it before
> `npm run build` and rebuild when it changes.

### First run

1. Register — a personal workspace is provisioned.
2. Upload `docs/sample_documents/Q3_Financial_Report.pdf`.
3. Wait for the status to become `indexed`.
4. Ask a question and open a citation.

## Environment configuration

Copy `.env.example` and set at minimum:

| Variable | Local | Production |
| --- | --- | --- |
| `APP_ENV` | `development` | `production` |
| `DEBUG` | `true` | `false` |
| `SECRET_KEY` | generate one | required; no default in production |
| `DATABASE_URL` | SQLite default | `postgresql+asyncpg://…` |
| `VECTOR_STORE` | `local` | `qdrant` |
| `INGEST_MODE` | `inline` | `celery` |
| `REDIS_URL` | optional | required |
| `CELERY_BROKER_URL` | optional | Redis DB |
| `STORAGE_PROVIDER` | `local` | `s3` (or a mounted volume) |
| `COOKIE_SECURE` | `false` | `true` (HTTPS) |
| `CORS_ORIGINS` | frontend origin | exact production origin |
| `FRONTEND_URL` | frontend origin | exact production origin |
| `LLM_PROVIDER` | `extractive` | `groq`/`openai`/`ollama` with a key |
| `EMBEDDING_BACKEND` | `auto` | `sentence-transformers` |
| `RERANKER_BACKEND` | `auto` | `cross-encoder` |

Do not put backend secrets in `NEXT_PUBLIC_*` variables; those are shipped to the browser.

## Database migrations

Alembic reads `DATABASE_URL` from the environment, so the same command works for SQLite
and PostgreSQL:

```bash
cd apps/api
alembic upgrade head
alembic check          # fails if models and migration drift
alembic downgrade -1   # one step back, if needed
```

The initial migration creates 24 tables. `render_as_batch` is enabled for SQLite so
schema changes work without native `ALTER` limitations. The API container runs
`alembic upgrade head` before starting Uvicorn. For multiple API replicas, run migrations
as a separate one-shot job to avoid concurrent DDL.

## Docker Compose stack

`docker-compose.yml` defines:

| Service | Image / build | Port | Notes |
| --- | --- | --- | --- |
| `postgres` | `postgres:16-alpine` | internal | Health-checked; named volume. |
| `redis` | `redis:7-alpine` | internal | Cache, rate limit, Celery broker/result. |
| `qdrant` | `qdrant/qdrant:v1.12.4` | internal | Dense + sparse collection. |
| `api` | `apps/api/Dockerfile` | `8000:8000` | Runs migrations then Uvicorn; non-root. |
| `worker` | `apps/api/Dockerfile` | — | Celery worker on the same code and volumes. |
| `web` | `apps/web/Dockerfile` | `3000:3000` | Next.js standalone output; non-root. |

Start it:

```bash
export SECRET_KEY="$(openssl rand -hex 32)"
# optional: export LLM_PROVIDER=groq GROQ_API_KEY=...
docker compose up --build
```

The stack defaults to `LLM_PROVIDER=extractive`, so it runs without an LLM key. The web
image is built with `NEXT_PUBLIC_API_URL=http://localhost:8000`; change the build arg in
`docker-compose.yml` to your public API origin and rebuild for any non-local deployment.

`apps/api/Dockerfile` installs system libraries needed by PyMuPDF, Pillow and torch,
creates a non-root user, exposes a `/api/health` health check, and starts with
`alembic upgrade head && uvicorn …`. `apps/web/Dockerfile` builds with `output:
"standalone"` and runs `node server.js` as a non-root user.

## Separate hosting (Render / Vercel / similar)

- **API + worker** — deploy the API image or a Python service. Set `DATABASE_URL`,
  `REDIS_URL`, `VECTOR_STORE=qdrant`, `QDRANT_URL`, `INGEST_MODE=celery`, `SECRET_KEY`,
  `COOKIE_SECURE=true`, `CORS_ORIGINS` and `FRONTEND_URL`. Run the Celery worker with
  `celery -A app.workers.celery_app worker --loglevel=info`.
- **Web** — deploy `apps/web` with `NEXT_PUBLIC_API_URL` pointing at the public API.
  Use the same registrable site as the API so the `SameSite=Lax` refresh cookie works
  (for example `app.example.com` and `api.example.com` are the same site).
- **Storage** — for multi-instance API or worker deployments, set `STORAGE_PROVIDER=s3`
  with a private bucket. A local volume only works when all API/worker instances share
  the same filesystem.
- **Migrations** — run `alembic upgrade head` as a release/pre-deploy step, not from
  every replica.

## Reverse proxy and TLS

Put the API behind a proxy that:

- terminates TLS and forwards `X-Forwarded-For` (the app uses it for rate-limit keys and
  client IPs);
- disables response buffering for `/api/v1/conversations/*/messages` so SSE streams
  immediately (the app also sends `X-Accel-Buffering: no`);
- sets a request-body limit compatible with `MAX_UPLOAD_SIZE_MB`;
- allows long-lived streaming connections (raise read timeouts for chat).

Serve the web app on HTTPS as well. With `COOKIE_SECURE=true`, the refresh cookie is only
sent over HTTPS.

## Health and operations

| Check | Endpoint | Expected |
| --- | --- | --- |
| Liveness | `GET /api/health` | `200`, status `ok` |
| Readiness | `GET /api/ready` | `200` when the database responds; `503` otherwise |
| Provider status | `GET /api/v1/providers/status` | Configured provider/model and `generative` flag |
| Admin health | `GET /api/v1/admin/provider-health` | Admin-only provider view |

Readiness reports the database, vector store, LLM provider, storage and ingestion mode.
A missing LLM key is reported as `not_configured`, not as an unhealthy database.

## Scaling notes

- API is stateless apart from the local vector store and local storage; use Qdrant + S3
  for horizontal scaling.
- Use Redis so rate limits and cache are shared. The in-memory fallback is per process.
- Celery concurrency is controlled by `WORKER_CONCURRENCY`. Ingestion is idempotent, so
  retries are safe.
- Embedding and reranking are CPU/GPU heavy. Size worker and API instances accordingly;
  `sentence-transformers` loads models per process.
- Keep the API and worker on the same model/embedding configuration; mixing embedding
  dimensions makes existing vectors unusable.

## Backups and retention

- Back up PostgreSQL with your provider's managed backups and test a restore.
- Back up the object-storage bucket or the `storage_data` volume.
- Qdrant data can be rebuilt from source documents and chunks, but a snapshot reduces
  re-indexing time.
- `USAGE_RETENTION_DAYS` (default 365) controls usage-telemetry retention. Apply your own
  policy to audit logs and uploaded files.

## Deployment checklist

- [ ] `SECRET_KEY` set and stored as a secret.
- [ ] `APP_ENV=production`, `DEBUG=false`, `COOKIE_SECURE=true`.
- [ ] HTTPS on the API and web origins, same site.
- [ ] `CORS_ORIGINS` and `FRONTEND_URL` set to the real origin.
- [ ] PostgreSQL reachable with TLS; migrations applied.
- [ ] Redis reachable for cache, rate limiting and Celery.
- [ ] Qdrant reachable and the collection created/configured.
- [ ] S3 bucket private and credentials scoped.
- [ ] LLM provider key set if generative answers are required; otherwise the extractive
      baseline is intentional and labelled.
- [ ] Worker running and consuming ingestion tasks.
- [ ] `/api/health` and `/api/ready` monitored.
- [ ] Backups and log retention configured.
- [ ] Smoke test run against staging.


## Storage budget safeguards

Defaults (also set these explicitly in existing local and production environments):

```dotenv
MAX_UPLOAD_SIZE_MB=10
MAX_DOCUMENTS_PER_USER=5
MAX_STORAGE_PER_USER_MB=25
MAX_TOTAL_STORAGE_BYTES=8000000000
```

The first and third limits use binary MiB, and the last uses decimal bytes to
leave headroom below a 10 GB storage allowance. The limit applies to original
document bytes tracked by SQL, including upload reservations. It is not a cloud
provider billing cap: object versions, manually added or pre-existing orphan
objects, operation counts, other buckets, database storage and model requests
are not included. Use a dedicated private bucket and monitor provider usage
and billing independently. Existing over-quota documents are retained, and new
unique uploads are rejected until usage falls below the limits.

A process crash during an upload leaves its reservation in status `uploading`
to avoid unaccounted objects. If this state is stale, an operator must first stop
or confirm the original uploader is no longer running and then mark the document
failed before retrying deletion through the API. Never clear a reservation without
confirming storage cleanup. The SQLite profile is intended for one API process;
use PostgreSQL for multiple API processes.
