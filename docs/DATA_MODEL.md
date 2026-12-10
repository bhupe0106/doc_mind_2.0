# Data model

DocMind uses SQLAlchemy 2.0 declarative models over a single relational schema. The
same models run on SQLite (`aiosqlite`, local profile) and PostgreSQL (`asyncpg`,
production). Primary keys are UUIDs generated in Python, timestamps are timezone-aware
UTC, and every tenant-owned row carries a `workspace_id` so queries can be scoped and
cross-tenant reads can return `404` instead of leaking existence.

## Entity relationship overview

```mermaid
erDiagram
    USERS ||--o{ REFRESH_TOKENS : owns
    USERS ||--o{ EMAIL_VERIFICATION_TOKENS : owns
    USERS ||--o{ PASSWORD_RESET_TOKENS : owns
    USERS ||--o{ WORKSPACES : owns
    USERS ||--o{ WORKSPACE_MEMBERS : joins
    WORKSPACES ||--o{ WORKSPACE_MEMBERS : has
    WORKSPACES ||--o{ FOLDERS : contains
    WORKSPACES ||--o{ WORKSPACE_ACTIVITY : records
    WORKSPACES ||--o{ DOCUMENTS : contains
    FOLDERS ||--o{ DOCUMENTS : groups
    DOCUMENTS ||--o{ DOCUMENT_CHUNKS : splits_into
    DOCUMENTS ||--o{ DOCUMENT_JOBS : queues
    DOCUMENTS ||--o{ SUMMARIES : has
    DOCUMENTS ||--o{ QUIZZES : has
    DOCUMENTS ||--o{ FLASHCARDS : has
    DOCUMENTS ||--o{ EXTRACTIONS : has
    DOCUMENT_CHUNKS ||--o{ EMBEDDING_POINTS : vectorises
    DOCUMENT_CHUNKS ||--o{ CITATIONS : cited_by
    WORKSPACES ||--o{ CONVERSATIONS : contains
    CONVERSATIONS ||--o{ MESSAGES : contains
    MESSAGES ||--o{ CITATIONS : supports
    MESSAGES ||--o{ USER_FEEDBACK : rated
    WORKSPACES ||--o{ COMPARISONS : contains
    USERS ||--o{ USAGE_LOGS : generates
    WORKSPACES ||--o{ USAGE_LOGS : scopes
    USERS ||--o{ AUDIT_LOGS : acts_in
```

## Tables

### Identity and sessions

| Table | Purpose | Key columns |
| --- | --- | --- |
| `users` | Accounts, profile, global role | `email` (unique), `hashed_password` (Argon2, nullable for OAuth), `full_name`, `role` (`user`/`admin`), `is_active`, `is_verified`, `storage_quota_mb`, `google_id` (unique), `last_login_at` |
| `refresh_tokens` | Rotating refresh-token families | `user_id`, `token_hash` (SHA-256, unique), `family_id`, `expires_at`, `revoked_at`, `replaced_by_hash`, `user_agent`, `ip_address` |
| `email_verification_tokens` | Single-use email verification | `user_id`, `token_hash`, `expires_at`, `used_at` |
| `password_reset_tokens` | Single-use password reset | `user_id`, `token_hash`, `expires_at`, `used_at` |

Only the hash of an opaque token is stored. A refresh token belongs to a `family_id`;
rotation revokes the presented token and records its replacement. Presenting an
already-rotated token is treated as reuse and revokes the family.

### Tenancy and collaboration

| Table | Purpose | Key columns |
| --- | --- | --- |
| `workspaces` | Tenant boundary | `name`, `description`, `owner_id`, `is_personal` |
| `workspace_members` | Membership and role | `workspace_id`, `user_id`, `role` (`owner`/`editor`/`viewer`), `invited_by`; unique `(workspace_id, user_id)` |
| `folders` | Optional document grouping | `workspace_id`, `name`, `parent_id` (self-referencing), `created_by` |
| `workspace_activity` | Human-readable workspace feed | `workspace_id`, `actor_id`, `action`, `detail` |

Registration provisions a personal workspace and an `owner` membership. A user may
belong to several workspaces; every document, conversation, summary, comparison and
analytics query is scoped to one.

### Documents and retrieval

| Table | Purpose | Key columns |
| --- | --- | --- |
| `documents` | Uploaded file and ingestion state | `workspace_id`, `folder_id`, `uploaded_by`, `name`, `original_filename`, `storage_key`, `mime_type`, `extension`, `size_bytes`, `checksum_sha256`, `status`, `page_count`, `chunk_count`, `error_message`, `tags` (JSON), `doc_metadata` (JSON), `has_ocr`, processing timestamps |
| `document_chunks` | Page/section-aware text units | `document_id`, `workspace_id`, `user_id`, `document_name`, `chunk_index`, `page_number`, `section`, `content`, `token_count`, `char_start`, `char_end` |
| `embedding_points` | Local vector store persistence | `collection`, `chunk_id`, `document_id`, `workspace_id`, `dense` (JSON array), `sparse_terms` (JSON) |
| `document_jobs` | Ingestion job history | `document_id`, `workspace_id`, `job_type`, `status`, `attempts`, `max_attempts`, `task_id`, `error`, `log`, `duration_ms`, timestamps |

`documents` has indexes on `(workspace_id, status)`, `(workspace_id, created_at)` and
`(workspace_id, checksum_sha256)`. Duplicate detection is scoped to a workspace:
uploading the same bytes again returns the existing document with `duplicate: true`
instead of re-indexing.

`embedding_points` is only used when `VECTOR_STORE=local`. In the Qdrant profile the
same dense and sparse payloads are written to the configured collection, and the SQL
table is not the source of truth. Deleting a document removes chunks, vectors, jobs,
studio artifacts, citations' `chunk_id` references (set null) and the stored file.

### Conversations and evidence

| Table | Purpose | Key columns |
| --- | --- | --- |
| `conversations` | Chat thread | `workspace_id`, `user_id`, `title`, `document_ids` (JSON), `provider`, `model`, `is_archived`, `message_count` |
| `messages` | User/assistant/system turns | `conversation_id`, `role`, `content`, `provider`, `model`, token counts, `latency_ms`, `retrieval_latency_ms`, `generation_latency_ms`, `rewritten_query`, `retrieval_meta` (JSON), `grounded`, `is_error` |
| `citations` | Validated evidence rows | `message_id`, `chunk_id`, `document_id`, `document_name`, `page_number`, `section`, `quote`, `score`, `rank` |
| `user_feedback` | Thumbs up/down per message | `message_id`, `user_id`, `rating` (`1`/`-1`), `comment`; unique `(message_id, user_id)` |

Conversations are private to their creator even inside a shared workspace. Citations
are written only for markers that survived validation against the retrieved chunk set;
`chunk_id` is `ON DELETE SET NULL` so a citation row remains as an audit record if a
document is later deleted, while `document_name`, page and quote are denormalised.

### AI Studio

| Table | Purpose | Key columns |
| --- | --- | --- |
| `summaries` | Generated summaries by kind | `document_id`, `workspace_id`, `user_id`, `kind`, `content`, `payload` (JSON), `provider`, `model` |
| `comparisons` | Cross-document comparison | `workspace_id`, `user_id`, `document_ids` (JSON), `content`, `payload`, `provider`, `model` |
| `quizzes` | Generated quiz | `document_id`, `workspace_id`, `user_id`, `difficulty`, `items` (JSON), `provider`, `model` |
| `flashcards` | Generated flashcard set | `document_id`, `workspace_id`, `user_id`, `items` (JSON), `provider`, `model` |
| `extractions` | Schema-based extraction | `document_id`, `workspace_id`, `user_id`, `schema_name`, `data` (JSON), `provider`, `model` |

Studio artifacts store both the provider/model that produced them and their structured
payload, so results are reproducible and auditable. `provider` is `local-extractive`
when the deterministic fallback generated the artifact.

### Operations and telemetry

| Table | Purpose | Key columns |
| --- | --- | --- |
| `usage_logs` | One row per metered operation | `user_id`, `workspace_id`, `kind`, `provider`, `model`, token counts, latency fields, `success`, `error_code`, `detail` (JSON) |
| `audit_logs` | Security-relevant actions | `actor_id`, `workspace_id`, `action`, `target_type`, `target_id`, `ip_address`, `detail` (JSON) |

Analytics and admin dashboards aggregate these rows directly; no metric is seeded or
fabricated. `usage_logs` is indexed by `(workspace_id, created_at)` and
`(user_id, created_at)`; `audit_logs` by `(actor_id, created_at)`.

## Enumerations

| Enum | Values |
| --- | --- |
| `UserRole` | `user`, `admin` |
| `WorkspaceRole` | `owner`, `editor`, `viewer` |
| `DocumentStatus` | `pending`, `uploading`, `processing`, `indexed`, `failed` |
| `JobStatus` | `pending`, `running`, `succeeded`, `failed` |
| `MessageRole` | `user`, `assistant`, `system` |
| `SummaryKind` | `short`, `detailed`, `executive`, `key_points`, `action_items`, `section_wise` |
| `StudioArtifactKind` | `quiz`, `flashcards`, `extraction` |
| `FeedbackRating` | `1` (up), `-1` (down) |

## Referential actions

- Workspace deletion cascades to members, folders, documents, chunks, conversations,
  studio artifacts, activity and usage references. Personal workspaces cannot be
  deleted.
- Document deletion cascades to chunks, embedding points, jobs, summaries, quizzes,
  flashcards and extractions; citations keep their denormalised evidence with
  `chunk_id` set to null.
- User deletion cascades to owned tokens and workspaces; actor references in audit and
  activity logs are set to null so history remains.
- Conversation deletion cascades to messages, citations and feedback.

## Retention

`USAGE_RETENTION_DAYS` (default `365`) is the configured retention window for usage
telemetry. Audit logs are retained for security review; purge them with your database
retention policy if your deployment requires a shorter window. Uploaded files live
under `STORAGE_LOCAL_PATH` (local) or the configured S3 bucket, and are removed when the
document is deleted.
