export type UUID = string;

export interface User {
  id: UUID;
  email: string;
  full_name: string;
  role: "user" | "admin" | string;
  is_active: boolean;
  is_verified: boolean;
  avatar_url: string | null;
  storage_quota_mb: number;
  created_at: string;
  last_login_at: string | null;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: User;
}

export interface Workspace {
  id: UUID;
  name: string;
  description: string;
  owner_id: UUID;
  is_personal: boolean;
  role: "owner" | "editor" | "viewer";
  member_count: number;
  document_count: number;
  created_at: string;
  updated_at: string;
}

export interface Document {
  id: UUID;
  workspace_id: UUID;
  folder_id: UUID | null;
  uploaded_by: UUID;
  name: string;
  original_filename: string;
  mime_type: string;
  extension: string;
  size_bytes: number;
  checksum_sha256: string;
  status: "pending" | "uploading" | "processing" | "indexed" | "failed";
  page_count: number;
  chunk_count: number;
  error_message: string | null;
  tags: string[];
  doc_metadata: Record<string, unknown>;
  has_ocr: boolean;
  processing_started_at: string | null;
  processing_finished_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface DocumentQuota {
  max_file_bytes: number;
  max_documents: number;
  max_storage_bytes: number;
  used_documents: number;
  used_storage_bytes: number;
}

export interface DocumentUploadResult {
  document: Document;
  duplicate: boolean;
  job_id: UUID | null;
}

export interface Chunk {
  id: UUID;
  chunk_index: number;
  page_number: number | null;
  section: string | null;
  content: string;
  token_count: number;
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
}

export interface Conversation {
  id: UUID;
  workspace_id: UUID;
  title: string;
  document_ids: UUID[];
  provider: string | null;
  model: string | null;
  is_archived: boolean;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export interface Citation {
  id?: UUID;
  chunk_id: UUID | null;
  document_id: UUID | null;
  document_name: string;
  page_number: number | null;
  section: string | null;
  quote: string;
  score: number;
  rank: number;
}

export interface Message {
  id: UUID;
  conversation_id: UUID;
  role: "user" | "assistant" | "system";
  content: string;
  provider: string | null;
  model: string | null;
  prompt_tokens: number;
  completion_tokens: number;
  latency_ms: number | null;
  retrieval_latency_ms: number | null;
  generation_latency_ms: number | null;
  rewritten_query: string | null;
  retrieval_meta: Record<string, unknown>;
  grounded: boolean;
  is_error: boolean;
  created_at: string;
  citations: Citation[];
  feedback: number | null;
}

export interface ConversationDetail extends Conversation {
  messages: Message[];
}

export interface StreamEvent {
  event: string;
  data: Record<string, unknown>;
}

export interface Summary {
  id: UUID;
  document_id: UUID;
  kind: string;
  content: string;
  payload: Record<string, unknown>;
  provider: string;
  model: string;
  created_at: string;
}

export interface Comparison {
  id: UUID;
  document_ids: UUID[];
  content: string;
  payload: Record<string, unknown>;
  provider: string;
  model: string;
  created_at: string;
}

export interface Quiz {
  id: UUID;
  document_id: UUID;
  difficulty: string;
  items: QuizItem[];
  provider: string;
  model: string;
  created_at: string;
}

export interface QuizItem {
  id?: string;
  type: string;
  question: string;
  options: string[];
  answer: string;
  explanation: string;
  difficulty?: string;
  source?: string | null;
}

export interface Flashcard {
  id: UUID;
  document_id: UUID;
  items: FlashcardItem[];
  provider: string;
  model: string;
  created_at: string;
}

export interface FlashcardItem {
  front?: string;
  back?: string;
  term?: string;
  definition?: string;
  [key: string]: unknown;
}

export interface Extraction {
  id: UUID;
  document_id: UUID;
  schema_name: string;
  data: Record<string, unknown>;
  provider: string;
  model: string;
  created_at: string;
}

export interface DashboardResponse {
  stats: {
    total_documents: number;
    indexed_documents: number;
    processing_documents: number;
    failed_documents: number;
    active_conversations: number;
    total_questions: number;
    storage_bytes: number;
    storage_quota_bytes: number;
    documents_this_week: number;
    questions_this_week: number;
  };
  type_distribution: { extension: string; count: number; size_bytes: number }[];
  weekly_activity: { date: string; documents: number; questions: number }[];
  recent_documents: {
    id: UUID;
    name: string;
    extension: string;
    status: string;
    size_bytes: number;
    created_at: string;
  }[];
  recent_conversations: {
    id: UUID;
    title: string;
    message_count: number;
    updated_at: string;
  }[];
  processing_jobs: number;
  provider_health: Record<string, unknown>;
}

export interface AnalyticsResponse {
  range_days: number;
  total_requests: number;
  failed_requests: number;
  prompt_tokens: number;
  completion_tokens: number;
  latency: { avg_ms: number; p95_ms: number; count: number };
  retrieval_latency: { avg_ms: number; p95_ms: number; count: number };
  generation_latency: { avg_ms: number; p95_ms: number; count: number };
  usage_by_kind: {
    kind: string;
    requests: number;
    prompt_tokens: number;
    completion_tokens: number;
    avg_latency_ms: number;
    failures: number;
  }[];
  daily_requests: { date: string; requests: number; failures: number }[];
  feedback: { positive: number; negative: number; total: number };
  processing: Record<string, number>;
  storage_bytes: number;
}

export interface AdminStats {
  total_users: number;
  active_users: number;
  total_workspaces: number;
  total_documents: number;
  failed_jobs: number;
  pending_jobs: number;
  storage_bytes: number;
  requests_24h: number;
  failures_24h: number;
}

export interface AdminUser {
  id: UUID;
  email: string;
  full_name: string;
  role: string;
  is_active: boolean;
  is_verified: boolean;
  document_count: number;
  created_at: string;
  last_login_at: string | null;
}

export interface Job {
  id: UUID;
  document_id: UUID;
  job_type: string;
  status: string;
  attempts: number;
  error: string | null;
  log: string;
  duration_ms: number | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
}

export interface AuditLog {
  id: UUID;
  actor_id: UUID | null;
  actor_email: string | null;
  workspace_id: UUID | null;
  action: string;
  target_type: string | null;
  target_id: string | null;
  ip_address: string | null;
  detail: Record<string, unknown>;
  created_at: string;
}

export interface Member {
  id: UUID;
  user_id: UUID;
  email: string;
  full_name: string;
  role: string;
  created_at: string;
}

export interface Session {
  id: UUID;
  created_at: string;
  expires_at: string;
  user_agent: string | null;
  ip_address: string | null;
  revoked_at: string | null;
}
