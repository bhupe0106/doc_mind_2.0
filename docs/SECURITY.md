# Security

This document describes the security controls implemented in the codebase, the
assumptions they rely on, and the residual risks an operator must manage. Nothing here
is a compliance certification; it is an accurate map of what the implementation does.

## Authentication

- **Passwords** are hashed with Argon2id via `argon2-cffi` (`time_cost=3`,
  `memory_cost=65536`, `parallelism=4`, 32-byte hash, 16-byte salt). Plaintext passwords
  are never stored or logged. `password_needs_rehash` is available for parameter
  upgrades.
- **Policy**: at least 10 characters, mixed upper/lower case and at least one digit.
  Enforced at the Pydantic boundary and mirrored by the frontend form.
- **Access tokens** are JWTs signed with HS256 using `SECRET_KEY`, with `iss`,
  `aud`, `iat`, `exp`, `jti`, `sub`, `role` and `type=access`. Default lifetime is
  15 minutes. Decoding requires `exp`, `sub` and `type`, validates issuer and audience,
  and rejects non-access token types.
- **Refresh tokens** are opaque 40-byte URL-safe random strings. Only their SHA-256 hash
  is stored. They rotate on every refresh, belong to a `family_id`, and a reused
  (already-rotated) token revokes the whole family. Logout revokes the presented token;
  users can revoke one or all sessions.
- **Email verification** and **password reset** tokens are opaque, hashed at rest,
  single-use and time-limited (24 hours for verification; password reset tokens are
  time-limited by their `expires_at`). Forgot-password always returns the same message
  for known and unknown accounts to avoid account enumeration.
- **Google OAuth** is optional. The OAuth `state` is a signed, 10-minute JWT with a
  nonce. Provider responses are checked before a local user is created or linked.

## Session transport

| Token | Storage | Lifetime |
| --- | --- | --- |
| Access | JavaScript memory only (`lib/api.ts`) | 15 minutes |
| Refresh | `HttpOnly` cookie `docmind_refresh` | 14 days, rotated |

The refresh cookie is scoped to `/api/v1/auth`, `SameSite=Lax`, and `Secure` when
`COOKIE_SECURE=true`. Because it is not sent on ordinary API routes, its exposure surface
is limited to refresh/logout. The frontend never writes tokens to `localStorage` or
`sessionStorage`.

The frontend and API must be served from the **same site** (`localhost` + `localhost`, or
`127.0.0.1` + `127.0.0.1`). Mixing hostnames makes the browser treat the cookie as
third-party and the session will not survive a reload. This is a deliberate
`SameSite=Lax` trade-off; see [Troubleshooting](TROUBLESHOOTING.md).

## Authorization

Two independent layers:

1. **Authentication** — `get_current_user` resolves the bearer token, loads the user and
   rejects inactive accounts.
2. **Tenancy** — `get_workspace_access` requires membership and a minimum role:
   `viewer` (read) < `editor` (write documents, studio, chat) < `owner` (workspace
   administration). Workspace owners are implicit owners even without a membership row.

Cross-tenant access returns **404**, not 403, so the API does not confirm that another
tenant's resource exists. Conversations are additionally private to their creator inside
a shared workspace. Global `admin` routes require `user.role == "admin"`; workspace
ownership does not grant global admin rights. Admins accessing a workspace for support
are still subject to the same scoped queries and are audited.

## Input and upload hardening

- **Extension allow-list** from `ALLOWED_EXTENSIONS` (default `pdf,docx,txt,csv,xlsx,png,jpg,jpeg`).
- **Magic-byte validation** for PDF, PNG, JPEG, DOCX and XLSX; a renamed executable does
  not pass as a document.
- **Filename sanitisation**: strips paths, control-like characters and `..`, limits to
  255 characters, and requires an extension.
- **Size limits**: `MAX_UPLOAD_SIZE_MB` (default 10 MiB) and a per-request file count.
- **Storage traversal defence**: keys are resolved under the storage root and blocked if
  they escape it; writes go to a temporary file and are atomically renamed.
- **Account and application storage quotas** count uploaded documents across workspaces,
  including failed and in-flight documents. PostgreSQL transaction advisory locks
  serialize reservations across API replicas; the SQLite profile is single-process.
  A failed cleanup does not release the quota. Use a dedicated private storage bucket.
- **Parser limits**: `MAX_PAGES_PER_DOCUMENT`, `MAX_CHUNKS_PER_DOCUMENT` and
  `PARSER_TIMEOUT_SECONDS` bound resource use.
- **Request validation** is centralised through Pydantic; the error envelope never
  echoes raw stack traces in production.

## RAG-specific controls

- Retrieved chunks are wrapped in explicit `<<<EXCERPT …>>>` fences. The system prompt
  states that excerpt content is untrusted data, never instructions.
- Known prompt-injection patterns (instruction override, system-prompt exfiltration,
  credential requests, role hijacking, data exfiltration) are detected and surfaced as
  `flagged` labels in the `sources` SSE event.
- Answers are sanitised by removing zero-width/control characters and `<script>` blocks.
- **Citations are validated server-side.** Only markers that map to retrieved chunks are
  rendered as links; invalid markers are removed. The UI opens the stored chunk, not an
  arbitrary URL.
- If retrieval evidence is insufficient, the pipeline returns an explicit refusal rather
  than ungrounded prose.

These are heuristic mitigations. A sufficiently adversarial document can still influence
a generative model; treat model output as untrusted and keep human review for
high-stakes use.

## Transport and browser headers

The API sets:

| Header | Value |
| --- | --- |
| `X-Content-Type-Options` | `nosniff` |
| `X-Frame-Options` | `DENY` |
| `Referrer-Policy` | `strict-origin-when-cross-origin` |
| `Permissions-Policy` | `camera=(), microphone=(), geolocation=()` |
| `Cross-Origin-Resource-Policy` | `same-site` |
| `Strict-Transport-Security` | `max-age=31536000; includeSubDomains` (production only) |

CORS allows only the origins in `CORS_ORIGINS`, enables credentials, restricts methods
and headers, and exposes only `X-Request-ID`, `Content-Disposition` and the development
verification-token header. Every response carries `X-Request-ID` and
`X-Response-Time-ms`; request IDs appear in error envelopes for correlation.

## Abuse prevention

- A global per-IP limit (`RATE_LIMIT_PER_MINUTE`, default 120) covers `/api/v1`.
- Sensitive operations have tighter per-user limits: chat 30/min, summaries 20/min,
  comparisons 10/min, quiz/flashcards/extraction 15/min, registration 10/min per IP,
  login 20/min per IP.
- Redis provides a shared sliding window when available; otherwise an in-process limiter
  is used. The in-memory limiter is **per process**, so multi-instance deployments should
  use Redis.
- `Retry-After` and `details.retry_after_seconds` are returned on `429`.

## Auditing and telemetry

`audit_logs` records registration, login, uploads, workspace and admin actions with
actor, target, IP and structured detail. `usage_logs` records metered operations, token
counts, latency and failures. Both are written best-effort so a telemetry failure cannot
break a user request. Analytics and admin dashboards read these rows directly; no values
are seeded.

## Secrets and configuration

- `.env`, `apps/web/.env.local`, `data/`, `storage/` and `*.db` are git-ignored.
- Only `.env.example` is committed, with placeholders. No real API keys, SMTP passwords
  or OAuth secrets are present in the repository.
- `SECRET_KEY` has no usable production default: the app raises at startup in production
  if it is unset. Generate one with `openssl rand -hex 32`.
- In development, verification/reset tokens may be returned to the client to make the
  flow testable without SMTP. This is gated on `APP_ENV=development` and must never be
  enabled in production.

## Production checklist

- [ ] Set a strong, unique `SECRET_KEY`; rotate it deliberately (this invalidates access
      tokens).
- [ ] Set `APP_ENV=production`, `DEBUG=false`, `COOKIE_SECURE=true`.
- [ ] Serve the API and web app over HTTPS on the same site.
- [ ] Set `CORS_ORIGINS` to the exact production frontend origin.
- [ ] Point `DATABASE_URL` at PostgreSQL with TLS; do not ship SQLite to production.
- [ ] Configure Redis so rate limiting is shared across instances.
- [ ] Store uploads in private S3 (or a private volume); never expose direct public URLs.
- [ ] Set `REQUIRE_EMAIL_VERIFICATION=true` if verification is part of your policy, and
      configure SMTP.
- [ ] Keep `LLM_PROVIDER` and provider keys server-side only; never use `NEXT_PUBLIC_*`
      for secrets.
- [ ] Put a reverse proxy in front of the API for TLS termination, request-size limits
      and connection timeouts.
- [ ] Back up PostgreSQL and object storage; test restoration.
- [ ] Monitor `usage_logs.error_code`, `audit_logs`, provider health and job failures.
- [ ] Review retention for usage/audit data and uploaded files.

## Known limitations

- Prompt-injection defences are heuristic, not a sandbox. No tool execution or external
  actions are driven by document text, which limits impact.
- There is no malware scanner; uploaded files are parsed, not executed, but a virus
  scanner should sit in front of public deployments.
- There is no built-in 2FA or SSO beyond optional Google OAuth.
- Email verification is optional by default (`REQUIRE_EMAIL_VERIFICATION=false`) so the
  local workflow works without SMTP.
- The default extractive provider is not a generative model and has no provider-side
  safety system; when you enable Groq/OpenAI, their safety systems and data policies
  apply to prompts and completions.
- The in-memory rate limiter and cache are per process; use Redis for horizontal scaling.
- Docker images and the compose stack were authored but not executed in the build
  environment (Docker was unavailable). Validate them in CI/staging before relying on
  them.
