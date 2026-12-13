# Troubleshooting

Symptons observed while building and running DocMind, with the fix that was actually
applied. Commands assume Windows PowerShell and the repository root `D:\doc_mind_2.0`;
use the POSIX equivalents on macOS/Linux.

## Ports and startup

### Port 8000 or 3000 is already in use

Another process may own the default port. This checkout runs the API on **8010** and the
web app on **3010**:

```powershell
# API
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir apps/api --host 127.0.0.1 --port 8010

# Web
cd apps\web
npx next dev -p 3010
```

Then set `apps/web/.env.local` to `NEXT_PUBLIC_API_URL=http://localhost:8010` and add
`http://localhost:3010` to `CORS_ORIGINS` and `FRONTEND_URL` in the backend `.env`.
Restart both after changing environment variables.

> Do not run `next dev 3010`. The bare argument is treated as the project directory; use
> the `-p` flag. The `dev` script is plain `next dev`, so pass the port explicitly.

### The API starts but the frontend cannot reach it

- Confirm `http://127.0.0.1:8010/api/health` responds.
- Confirm `NEXT_PUBLIC_API_URL` matches the exact scheme/host/port. It is inlined at
  build time, so changing `.env.local` requires a dev-server restart (and a rebuild for
  production).
- Check the browser devtools Network tab for a CORS error. The origin must be listed
  exactly in `CORS_ORIGINS` (no trailing slash).

## Sessions and cookies

### Session disappears after a reload

The refresh cookie is `SameSite=Lax`. The browser only sends it when the frontend and API
are on the **same site**. Mixing `localhost` and `127.0.0.1` makes them different sites.

Fix: use one hostname everywhere.

```text
Frontend: http://localhost:3010
API:      http://localhost:8010
.env.local: NEXT_PUBLIC_API_URL=http://localhost:8010
```

Do not open the frontend at `127.0.0.1:3010` while the API URL is `localhost:8010`.

### `refresh_reuse` / "Refresh token was already used"

Rotating refresh tokens treat a second use as theft and revoke the whole family. This can
happen if two bootstraps race (for example React StrictMode mounting twice) or if an old
tab refreshes after a new login. The frontend deduplicates bootstrap with a module-level
promise, but if a stale cookie remains:

1. Clear the `docmind_refresh` cookie for the site (it is scoped to `/api/v1/auth`).
2. Sign in again.

### Login succeeds but `/auth/me` returns 401

The access token is held in memory only. A full page reload legitimately loses it and the
app must call `POST /api/v1/auth/refresh` first. If refresh also fails, the cookie was not
sent: re-check the same-site rule, `COOKIE_SECURE` (must be `false` on plain HTTP), and
`CORS_ORIGINS`.

## Database and ingestion

### `sqlite3.OperationalError: database is locked`

SQLite allows one writer. The app enables WAL mode and a 30-second busy timeout, and
ingestion is dispatched only after the request-owned writes commit. If you still see
locks:

- Do not point a second writer (an external script, a second API process) at the same
  SQLite file.
- Use PostgreSQL for concurrent ingestion, or run the production profile.
- Restart the dev API to clear a stuck transaction.

### A document stays `pending` or `processing`

- In `INGEST_MODE=inline`, ingestion runs in the API process. Check the API console for a
  parser/embedding traceback.
- In `INGEST_MODE=celery`, confirm Redis and the worker are running:
  `celery -A app.workers.celery_app worker --loglevel=info`.
- Open `GET /api/v1/documents/{id}/jobs` (or the admin jobs view) for the job log and
  `error_message`.
- Use `POST /api/v1/documents/{id}/retry` after fixing the cause. Ingestion is idempotent.

### Upload returns `415`

The extension or the file's magic bytes did not match the allow-list. A PDF must start
with `%PDF`; DOCX/XLSX must be ZIP containers (`PK\x03\x04`); PNG/JPEG must have their
signatures. Renaming a file is not enough. Check `ALLOWED_EXTENSIONS`.

### Upload returns `413`

The file exceeds `MAX_UPLOAD_SIZE_MB` (default 10 MiB), the account's document
or storage limit (default 5 documents / 25 MiB), or the application-wide storage
cap (default 8 GB). Check the Documents page quota meter or
`GET /api/v1/documents/quota`. Delete existing documents to free space; raising
limits can increase cloud costs. HTTP 409 on deletion means cleanup did not
complete and the quota remains reserved; retry deletion.

### Scanned PDF has no text

Text extraction requires an OCR path and a Tesseract binary. Set `TESSERACT_CMD` if
Tesseract is not on `PATH`, and keep `ENABLE_OCR=true`. A scanned document without OCR is
detected and reported in the job log rather than silently indexed as empty.

## Retrieval and answers

### Every question is refused

- Confirm the document status is `indexed` and `chunk_count > 0`.
- The guardrail refuses when no evidence passes the relevance threshold. With
  `MIN_RELEVANCE_SCORE=0.15`, a calibrated lexical reranker is required for the absolute
  threshold to make sense.
- Cross-encoder scores are unnormalised logits; the app ranks and truncates them instead
  of applying the absolute threshold. Do not "fix" a cross-encoder by lowering the
  threshold globally.
- Try a question whose wording appears in the document; the default extractive provider
  composes answers from source sentences and is intentionally conservative.

### Answers are extractive, not fluent

This is expected when `LLM_PROVIDER=extractive` (the no-key default). It is labelled
`local-extractive` in the API/UI and is not a generative model. Set `GROQ_API_KEY` or
`OPENAI_API_KEY` and `LLM_PROVIDER=groq`/`openai`, then restart the API.

### Citations are missing or dropped

The backend removes `[n]` markers that do not map to retrieved chunks. This is deliberate
grounding behaviour. If a legitimate answer loses citations, inspect
`retrieval_meta.invalid_citation_markers` on the stored message and check that the prompt
still asks for numeric markers.

## Models and performance

### First request is very slow or fails offline

`EMBEDDING_BACKEND=auto` loads `BAAI/bge-small-en-v1.5` with
`sentence-transformers`. The first run downloads the model unless it is already cached.
For a fully offline or low-resource run:

```powershell
$env:EMBEDDING_BACKEND="hash"
$env:RERANKER_BACKEND="lexical"
```

The hash embedder is a real deterministic feature-hashing vectoriser and is labelled
`hash-lexical`; retrieval quality is lower than bge-small, so do not compare benchmark
numbers across backends without saying which one ran.

### Cross-encoder reranker does not load

The cross-encoder also needs `sentence-transformers`/torch. If it is unavailable,
`RERANKER_BACKEND=auto` falls back to the lexical reranker. The fallback is a real
scorer, not a mock. Check the API log for `Cross-encoder unavailable`.

### PDF preview is blank

`npm install` runs `scripts/copy-pdf-worker.mjs`, which copies
`pdf.worker.min.mjs` into `public/`. If that file is missing:

```powershell
cd apps\web
npm run postinstall
```

The viewer sets `GlobalWorkerOptions.workerSrc = "/pdf.worker.min.mjs"`. If the document
route itself returns 403/404, the problem is authorization, not PDF.js.

## Frontend build and tooling

### `next lint` is not a command

Next 16 removed `next lint`. Use the flat ESLint config:

```powershell
cd apps\web
npm run lint
```

### Type errors around PDF.js rendering

The installed PDF.js expects the render arguments used in
`components/pdf-viewer.tsx`:

```ts
await page.render({ canvas, canvasContext: context, viewport }).promise;
```

Older examples pass only `canvasContext` and `viewport`; that no longer type-checks.

### `npm run build` cannot reach the API

The build does not call the API, but `NEXT_PUBLIC_API_URL` is required at build time for
inlined client code. Set it in `.env.local` or the build environment. A stale `.next`
directory is rarely the cause; delete it only if you have confirmed a corrupted build.

## Email, OAuth and external services

### No verification or reset email arrives

Without `SMTP_HOST`, the app logs that the email was not sent. In development it also
returns `dev_token` (and `X-Dev-Verification-Token` on registration) so the flow is
testable. Configure SMTP for real delivery. Production never returns these tokens.

### Google login returns `google_not_configured`

Set `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` and `GOOGLE_REDIRECT_URI`, and register the
same redirect URI in the Google console. The redirect URI must point at the API callback,
not the frontend.

### Redis or Qdrant is unavailable

The cache and rate limiter fall back to in-process implementations; retrieval with
`VECTOR_STORE=local` does not need Qdrant. In production, a missing Redis means rate
limits are per process, and `VECTOR_STORE=qdrant` without a reachable Qdrant will fail
retrieval. Check `/api/ready` and the service logs.

## Migrations

### `alembic check` reports new upgrade operations

The models and migration have drifted. Generate a migration and review it:

```powershell
cd apps\api
alembic revision --autogenerate -m "describe change"
alembic upgrade head
alembic check
```

Do not hand-edit an applied migration in a shared environment; add a new one.

## Windows-specific noise

### PowerShell reports `NativeCommandError` after a successful script

PowerShell can treat stderr warnings (from Python, torch or `npm`) as errors even when the
process exits 0. Check the script's own summary and `$LASTEXITCODE`:

```powershell
.\.venv\Scripts\python.exe evaluation/benchmark.py
"exit=$LASTEXITCODE"
```

The benchmark writes its reports before returning; confirm the file under
`evaluation/reports/` rather than relying on the red stderr block.

### Paths with spaces

Quote executable and file paths. The repository path used here has no spaces, but the
commands above quote `apps/api` and `.venv` paths where needed.

## Still stuck

1. Check `/api/health` and `/api/ready`.
2. Check the API console for a traceback; errors include a `request_id` that matches the
   `X-Request-ID` response header.
3. Check the browser devtools Network tab for the failing request and status code.
4. Re-run the focused suite:
   - backend: `cd apps/api && pytest -q`
   - frontend: `cd apps/web && npm test`
   - live: `python scripts/smoke_test.py`
