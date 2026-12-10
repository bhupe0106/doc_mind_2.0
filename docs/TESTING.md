# Testing

DocMind is verified at four levels: deterministic backend tests, frontend unit tests, a
live end-to-end smoke suite against a running API with real PDFs, and an offline
retrieval benchmark. No test uses a fake vector store or a fabricated citation path.

## Summary

| Suite | Command | Result in this checkout |
| --- | --- | --- |
| Backend unit + integration | `cd apps/api && pytest` | **41 passed** |
| Frontend unit | `cd apps/web && npm test` | **16 passed** |
| Frontend types | `cd apps/web && npm run typecheck` | clean |
| Frontend lint | `cd apps/web && npm run lint` | clean (one informational React Hook Form `watch` warning) |
| Production build | `cd apps/web && npm run build` | success |
| Migrations | `cd apps/api && alembic upgrade head && alembic check` | clean |
| End-to-end smoke | run API, then `python scripts/smoke_test.py` | **39/39 checks** |
| Retrieval benchmark | `python evaluation/benchmark.py` | see [EVALUATION](EVALUATION.md) |

## Backend tests

```bash
cd apps/api
D:\doc_mind_2.0\.venv\Scripts\python.exe -m pytest
# or, with the venv active:
pytest
```

The suite runs against a dedicated SQLite file at `data/tests/suite.db` and a local
vector store. `conftest.py` sets a deterministic profile before importing the app:

```
APP_ENV=development      DEBUG=false
EMBEDDING_BACKEND=hash   EMBEDDING_DIM=384
RERANKER_BACKEND=lexical LLM_PROVIDER=extractive
INGEST_MODE=inline       CACHE_ENABLED=false
RATE_LIMIT_PER_MINUTE=100000
```

Hash embeddings and the lexical reranker are **real deterministic implementations**, not
mocks; they make the suite offline and reproducible. The extractive provider composes
answers from source sentences, so grounding and citation validation are exercised
without an LLM key. Every test starts from a fresh schema; background ingestion tasks are
cancelled and awaited between tests.

### What each file covers

| File | Focus |
| --- | --- |
| `test_auth.py` | Registration + personal workspace, duplicate email, weak password, login, protected routes, refresh rotation, logout revocation, email verification, password reset, account-enumeration behaviour. |
| `test_documents.py` | TXT ingestion and retrieval, duplicate detection by checksum, invalid uploads (extension, magic bytes, size), filename sanitisation, deletion cleanup of chunks/vectors, cross-user isolation. |
| `test_chat.py` | SSE streaming, grounded answer, page citations, follow-up query rewriting, honest refusal on empty retrieval, conversation privacy. |
| `test_retrieval.py` | Page/section-preserving chunking, reciprocal rank fusion, lexical reranker bounds/order, citation marker validation and rewriting, hybrid retrieval + workspace isolation. |
| `test_studio.py` | Summary, comparison, quiz, flashcards and extraction, plus document-access enforcement. |
| `test_workspaces_rbac.py` | Workspace creation and membership, folders and activity, owner-only deletion, personal-workspace protection. |
| `test_analytics_admin.py` | Dashboard/workspace analytics reflect real usage; admin routes reject non-admins. |
| `test_security.py` | Argon2 round-trip, JWT round-trip/expiry, opaque-token hashing, SQLite naive-datetime normalisation, traversal-safe filenames, magic-byte enforcement, injection detection and answer cleaning. |

## Frontend tests

```bash
cd apps/web
npm test
```

Vitest runs in `jsdom` with Testing Library. The suite covers pure logic and the
components most likely to regress:

| File | Focus |
| --- | --- |
| `lib/api-stream.test.ts` | SSE frames split across transport chunks, named events, JSON and non-JSON `data`, readable errors on non-OK responses. |
| `lib/utils.test.ts` | Byte formatting, relative time (including naive-UTC timestamps), date formatting, initials, truncation. |
| `components/markdown-text.test.tsx` | Headings, bold, lists, tables, italics, and that raw table separators never leak. |

`npm run typecheck` runs `tsc --noEmit` in strict mode; `npm run lint` uses the Next 16
flat ESLint config. `npm run build` verifies the production App Router build.

## End-to-end smoke suite

`scripts/smoke_test.py` drives the real running API over HTTP. It uses the bundled sample
PDFs and a fresh account, so it exercises the actual database, parser, embeddings, vector
store, streaming endpoint, studio algorithms, analytics and cleanup.

```bash
# terminal 1 — API
.venv/Scripts/python.exe -m uvicorn app.main:app --app-dir apps/api --host 127.0.0.1 --port 8010

# terminal 2
.venv/Scripts/python.exe scripts/smoke_test.py
```

The 39 checks cover:

1. Health and readiness.
2. Registration, profile, personal workspace provisioning.
3. Unsupported-extension rejection.
4. PDF upload and queued processing.
5. Indexed status, chunk count and ≥3 detected pages.
6. A second PDF for comparison.
7. Conversation creation and SSE token streaming.
8. Grounded answer with citations, persisted message ID.
9. Follow-up rewriting and a second grounded answer.
10. Citation page numbers and citation → source-chunk lookup.
11. Executive summary, comparison, quiz, flashcards, structured extraction.
12. Dashboard and analytics with real usage.
13. Cross-user document/conversation/workspace isolation (`404`).
14. Refresh-token rotation.
15. Document deletion, chunks gone, document gone.
16. Logout and refresh rejection after logout.

Environment overrides: `SMOKE_BASE_URL` (default `http://127.0.0.1:8010`) and
`SMOKE_EMAIL` (a unique address is generated when omitted). The script exits non-zero on
any failure.

> On Windows PowerShell, warnings written to stderr can surface as a
> `NativeCommandError` even when the script succeeds. Check the script's own summary line
> and exit code rather than treating every red block as a failure.

## CI

`.github/workflows/ci.yml` runs two jobs on push to `main` and on pull requests:

**Backend** (`apps/api`)
1. Install `requirements-dev.txt`.
2. `alembic upgrade head` against a throwaway SQLite database.
3. `alembic check` to detect model/migration drift.
4. `pytest -q`.

**Frontend** (`apps/web`)
1. `npm ci`.
2. `npm run lint`.
3. `npm run typecheck`.
4. `npm run test`.
5. `npm run build` with `NEXT_PUBLIC_API_URL` set.

CI uses `SECRET_KEY=ci-secret-key-…`, hash embeddings and the extractive provider
implicitly through the test configuration, so it needs no network services or model
downloads. The smoke suite and retrieval benchmark are not part of CI because they
require a running server and, for the default benchmark, the bge-small model.

## Verification strategy

- **No mocks in the retrieval path.** Chunking, fusion, reranking and citation
  validation run as real code in tests.
- **Deterministic boundaries.** The only substituted pieces are the embedding/reranker
  backend selection and the LLM provider; both are real implementations with stable
  output.
- **Database truth.** Analytics tests create real usage rows and assert the aggregates.
- **Isolation as a test, not a convention.** Multiple tests assert `404` across users and
  workspaces.

## Adding tests

- Backend: add a `test_*.py` under `apps/api/tests`. Use the `client` and `second_client`
  fixtures for API tests; use `db_session` when asserting persistence. Register new
  models in `app/models/__init__.py` so the schema is created.
- Frontend: add `*.test.ts(x)` next to the unit under test. The Vitest config picks up any
  `**/*.test.{ts,tsx}` outside `node_modules`, `.next` and `e2e`.
- If you change a retrieval heuristic, update the benchmark questions only when the
  labelled evidence genuinely changes; do not tune ground truth to improve the numbers.
