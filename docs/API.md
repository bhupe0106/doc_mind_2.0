# API reference

Base URL: `http://127.0.0.1:8010` in the local profile. All versioned endpoints live
under `/api/v1`. Interactive docs are served at `/api/docs` (Swagger UI) and
`/api/redoc`; the OpenAPI document is `/api/openapi.json`.

The API is stateless: every protected request carries a short-lived bearer access
token. Refresh tokens are transported only in an HttpOnly cookie.

## Authentication

```http
Authorization: Bearer <access_token>
```

| Flow | Endpoint | Notes |
| --- | --- | --- |
| Register | `POST /api/v1/auth/register` | Creates the user and a personal workspace. Sets the refresh cookie. `201`. |
| Login | `POST /api/v1/auth/login` | Sets the refresh cookie, returns an access token. |
| Refresh | `POST /api/v1/auth/refresh` | Reads the cookie, rotates it, returns a new access token. |
| Logout | `POST /api/v1/auth/logout` | Revokes the presented refresh token and clears the cookie. |
| Current user | `GET /api/v1/auth/me` | Bearer token required. |

Registration body:

```json
{
  "email": "analyst@example.com",
  "password": "CorrectHorse9",
  "full_name": "Ada Analyst"
}
```

Password policy: at least 10 characters, mixed upper/lower case and at least one digit.
The response contains `access_token`, `token_type`, `expires_in` and `user`. The refresh
cookie is named `docmind_refresh`, is `HttpOnly`, `SameSite=Lax`, scoped to
`/api/v1/auth`, and is `Secure` when `COOKIE_SECURE=true`.

### Email verification, password reset and OAuth

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/v1/auth/verify-email` | Consume `{ "token": "…" }`. |
| `POST` | `/api/v1/auth/resend-verification` | Re-send the verification link. |
| `POST` | `/api/v1/auth/forgot-password` | Always returns the same message, even for unknown accounts. |
| `POST` | `/api/v1/auth/reset-password` | Consume `{ "token": "…", "new_password": "…" }`. |
| `GET` | `/api/v1/auth/google/login` | Start optional Google OAuth when configured. |
| `GET` | `/api/v1/auth/google/callback` | OAuth callback; redirects to the frontend. |

In development without SMTP, verification/reset tokens are returned in `dev_token`
and the registration response also exposes `X-Dev-Verification-Token`. They are never
returned in production.

## Errors

All application errors use one envelope:

```json
{
  "error": {
    "code": "not_found",
    "message": "Document not found.",
    "details": null,
    "request_id": "0b5c6f0e-…"
  }
}
```

| Status | Code | Meaning |
| --- | --- | --- |
| `400` | `bad_request` | Invalid state transition or payload. |
| `401` | `unauthorized`, `missing_token`, `invalid_token` | Missing, malformed, expired or revoked credential. |
| `403` | `forbidden`, `admin_required`, `account_disabled` | Authenticated but not allowed. |
| `404` | `not_found` | Resource missing **or outside the caller's workspace**. |
| `409` | `conflict` | Duplicate email, membership or conflicting state. |
| `413` | `payload_too_large` | Upload exceeds `MAX_UPLOAD_SIZE_MB`. |
| `415` | `unsupported_media_type` | Extension or magic bytes not allowed. |
| `422` | `validation_error` | Request validation failed; `details` lists field errors. |
| `429` | `rate_limited` | Rate limit exceeded; `details.retry_after_seconds` and `Retry-After`. |
| `502` | `provider_error` | Upstream LLM provider failed. |
| `500` | `internal_error` | Unexpected failure; sanitised in production. |

Cross-tenant reads return `404`, not `403`, so the API does not disclose whether another
tenant's resource exists.

## Pagination

List endpoints that return `Page[T]` use `page` and `page_size` (max `100`):

```json
{
  "items": [],
  "total": 42,
  "page": 1,
  "page_size": 20,
  "pages": 3
}
```

## Endpoint map

### Health

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/health` | No | Liveness: status, version, environment, uptime. |
| `GET` | `/api/ready` | No | Readiness: database, vector store, provider, storage, ingestion. Returns `503` when the database check fails. |

### Users and sessions

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/v1/users/me` | Profile. |
| `PATCH` | `/api/v1/users/me` | Update `full_name` / `avatar_url`. |
| `POST` | `/api/v1/users/me/password` | Change password with `current_password` and `new_password`. |
| `GET` | `/api/v1/users/me/sessions` | List active refresh-token sessions. |
| `DELETE` | `/api/v1/users/me/sessions/{session_id}` | Revoke one session. |
| `DELETE` | `/api/v1/users/me/sessions` | Revoke all sessions. |

### Workspaces

| Method | Path | Role | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/v1/workspaces` | Any member | List workspaces the caller belongs to. |
| `POST` | `/api/v1/workspaces` | Authenticated | Create a workspace. |
| `GET` | `/api/v1/workspaces/{id}` | Viewer | Workspace detail. |
| `PATCH` | `/api/v1/workspaces/{id}` | Editor/Owner | Rename or update description. |
| `DELETE` | `/api/v1/workspaces/{id}` | Owner | Delete a non-personal workspace. |
| `GET` | `/api/v1/workspaces/{id}/members` | Viewer | List members. |
| `POST` | `/api/v1/workspaces/{id}/members` | Owner | Invite an existing user by email. |
| `PATCH` | `/api/v1/workspaces/{id}/members/{member_id}` | Owner | Change a member role. |
| `DELETE` | `/api/v1/workspaces/{id}/members/{member_id}` | Owner | Remove a member. |
| `GET` | `/api/v1/workspaces/{id}/folders` | Viewer | List folders. |
| `POST` | `/api/v1/workspaces/{id}/folders` | Editor | Create a folder. |
| `DELETE` | `/api/v1/workspaces/{id}/folders/{folder_id}` | Editor | Delete a folder. |
| `GET` | `/api/v1/workspaces/{id}/activity` | Viewer | Recent workspace activity. |

### Documents

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/v1/documents/upload` | Multipart upload: `workspace_id`, `files[]`, optional `folder_id`, comma-separated `tags`. Returns one `DocumentUploadResult` per file. |
| `GET` | `/api/v1/documents` | Paginated list. Filters: `workspace_id`, `search`, `status`, `extension`, `folder_id`, `tag`; sort by `created_at`, `name`, `size`, `status`. |
| `GET` | `/api/v1/documents/tags` | Tag vocabulary for a workspace. |
| `GET` | `/api/v1/documents/{id}` | Document detail, including ingestion status and counts. |
| `PATCH` | `/api/v1/documents/{id}` | Rename, move to folder or replace tags. |
| `DELETE` | `/api/v1/documents/{id}` | Delete the document and cascade its derived data. |
| `POST` | `/api/v1/documents/{id}/retry` | Re-queue a failed ingestion. |
| `GET` | `/api/v1/documents/{id}/chunks` | Stored chunks with page/section metadata. |
| `GET` | `/api/v1/documents/quota` | Caller's account-wide document count, bytes used and configured limits. |
| `GET` | `/api/v1/documents/{id}/jobs` | Ingestion job history. |
| `GET` | `/api/v1/documents/{id}/preview-url` | Short-lived preview URL (or the file route). |
| `GET` | `/api/v1/documents/{id}/file` | Stream the original file with authorization checks. |
| `GET` | `/api/v1/documents/{id}/suggested-questions` | Suggested questions derived from the document. |

Upload example:

```bash
curl -X POST http://127.0.0.1:8010/api/v1/documents/upload \
  -H "Authorization: Bearer $TOKEN" \
  -F "workspace_id=$WORKSPACE_ID" \
  -F "files=@docs/sample_documents/Q3_Financial_Report.pdf" \
  -F "tags=finance,quarterly"
```

Accepted extensions: `pdf`, `docx`, `txt`, `csv`, `xlsx`, `png`, `jpg`, `jpeg`.
Extension checks are backed by magic-byte inspection. Files are limited by
`MAX_UPLOAD_SIZE_MB` (default 10 MiB) and at most 20 files per request.
Each uploader can keep at most `MAX_DOCUMENTS_PER_USER` (5) documents and
`MAX_STORAGE_PER_USER_MB` (25 MiB) across all workspaces. The application also
limits tracked original-document bytes to `MAX_TOTAL_STORAGE_BYTES` (8,000,000,000).
The API returns HTTP 413 with a specific quota error code on rejection.
Uploads reserve quota before saving files. Identical SHA-256 checksums in the same
workspace reuse the existing document; concurrent/failed duplicates return HTTP 409
until the original finishes or is retried/deleted. Multi-file requests may partially
succeed before a later file is rejected; refresh the library after an error.

### Conversations and chat

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/v1/conversations?workspace_id=…` | List the caller's conversations in a workspace. |
| `POST` | `/api/v1/conversations` | Create a conversation with optional `document_ids`. |
| `GET` | `/api/v1/conversations/suggestions?workspace_id=…` | Suggested prompts. |
| `GET` | `/api/v1/conversations/{id}` | Conversation with messages, citations and feedback. |
| `PATCH` | `/api/v1/conversations/{id}` | Rename, change document scope or archive. |
| `DELETE` | `/api/v1/conversations/{id}` | Delete the conversation and its messages. |
| `POST` | `/api/v1/conversations/{id}/messages` | Stream an answer (SSE). |
| `POST` | `/api/v1/messages/{message_id}/feedback` | Rate an assistant message. |
| `GET` | `/api/v1/conversations/{id}/export` | Export as plain text. |
| `GET` | `/api/v1/chunks/{chunk_id}` | Fetch a citation's source passage and neighbours. |
| `GET` | `/api/v1/providers/status` | Configured provider, model and whether it is generative. |

Chat request:

```json
{
  "content": "What was total revenue in Q3?",
  "document_ids": ["<uuid>"],
  "regenerate": false
}
```

`content` is 1–8000 characters after trimming. Conversations are private to their
creator; workspace membership is still required. Chat is limited to 30 requests/minute
per user in addition to the global IP limit.

### Streaming protocol

The response is `text/event-stream` and uses standard named SSE frames:

```
event: meta
data: {"conversation_id":"…","rewritten_query":null}

event: retrieval
data: {"candidates":…,"dense":…,"sparse":…,"reranked":…}

event: sources
data: {"sources":[{"chunk_id":"…","document_name":"…","page_number":1,"quote":"…"}],"flagged":[]}

event: token
data: {"text":"Total "}

event: final
data: {"message_id":"…","content":"…","citations":[…],"provider":"…","model":"…","grounded":true}

event: done
data: {"message_id":"…","latency_ms":…,"retrieval_latency_ms":…,"generation_latency_ms":…,"prompt_tokens":…,"completion_tokens":…}

event: close
data: {}
```

| Event | Meaning |
| --- | --- |
| `meta` | Conversation/query-rewrite metadata. |
| `retrieval` | Retrieval counts and timings. |
| `sources` | Source previews and prompt-injection flags. |
| `token` | Incremental answer text. |
| `final` | Validated answer, citations and provider attribution. |
| `done` | Usage and latency totals. |
| `error` | `{message, code}`; the stream stops. |
| `close` | Sentinel emitted in `finally`, including after errors. |

Because the request needs a bearer header and a JSON body, the frontend uses `fetch`
with a readable stream rather than `EventSource`. Citation markers in `final.content`
are rewritten as `[Document name — Page N](cite:<chunk-uuid>)`; markers that cannot be
validated are removed.

### AI Studio

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/v1/summaries` | Generate a summary: `document_id`, `kind`, `force_refresh`. |
| `GET` | `/api/v1/summaries?document_id=…` | List recent summaries for a document. |
| `GET` | `/api/v1/summaries/{id}` | Fetch one summary. |
| `POST` | `/api/v1/comparisons` | Compare 2–6 documents: `document_ids`, optional `focus`. |
| `GET` | `/api/v1/comparisons?workspace_id=…` | List the caller's comparisons. |
| `GET` | `/api/v1/comparisons/{id}` | Fetch one comparison. |
| `POST` | `/api/v1/studio/quizzes` | Generate a quiz (3–20 questions). |
| `GET` | `/api/v1/studio/quizzes?document_id=…` | List quizzes. |
| `POST` | `/api/v1/studio/flashcards` | Generate 3–30 flashcards. |
| `GET` | `/api/v1/studio/flashcards?document_id=…` | List flashcard sets. |
| `POST` | `/api/v1/studio/extractions` | Extract `contacts`, `invoice`, `contract_clauses`, `dates_amounts` or `custom`. |
| `GET` | `/api/v1/studio/extractions?document_id=…` | List extractions. |

Studio writes require the `editor` role; reads require `viewer`. Endpoints are
rate-limited per user (summaries 20/min, comparisons 10/min, quiz/flashcards/extraction
15/min in addition to the global limit).

### Analytics and admin

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/v1/analytics/dashboard?workspace_id=…` | Dashboard aggregates: totals, type distribution, weekly activity, recent items, provider health. |
| `GET` | `/api/v1/analytics/workspace?workspace_id=…&range_days=30` | Usage, token and latency breakdown from `usage_logs`. |
| `GET` | `/api/v1/analytics/provider-health` | Provider status for the caller. |
| `GET` | `/api/v1/admin/stats` | Global totals (admin only). |
| `GET` | `/api/v1/admin/users` | Paginated users (admin only). |
| `PATCH` | `/api/v1/admin/users/{id}` | Activate/deactivate or change role (admin only). |
| `GET` | `/api/v1/admin/jobs` | Ingestion jobs across workspaces (admin only). |
| `POST` | `/api/v1/admin/jobs/{id}/retry` | Re-queue a failed job (admin only). |
| `GET` | `/api/v1/admin/audit-logs` | Paginated audit trail (admin only). |
| `GET` | `/api/v1/admin/storage` | Storage breakdown (admin only). |
| `GET` | `/api/v1/admin/provider-health` | Provider health (admin only). |
| `GET` | `/api/v1/admin/usage` | Global usage summary (admin only). |

All `/admin` routes require the global `admin` role. Workspace admins do not
automatically gain global admin access.

## Rate limits

| Scope | Default |
| --- | --- |
| Global per client IP, all `/api/v1` routes | `RATE_LIMIT_PER_MINUTE` (120) |
| Chat per user | 30/min |
| Summaries per user | 20/min |
| Comparisons per user | 10/min |
| Quiz, flashcards, extraction per user | 15/min |
| Registration per IP | 10/min |
| Login per IP | 20/min |

Limits use Redis when it is reachable and an in-process sliding window otherwise.

## CORS and cookies

Allowed origins come from `CORS_ORIGINS` (comma-separated). Credentials are enabled, so
the frontend origin must be listed exactly and the frontend/API must share a site
(`localhost` with `localhost`, or `127.0.0.1` with `127.0.0.1`). See
[Troubleshooting](TROUBLESHOOTING.md#session-disappears-after-a-reload).
