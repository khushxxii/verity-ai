/** Shapes returned by the API. They mirror backend/src/verity/api/schemas.py. */

export type Role = "admin" | "editor" | "viewer";
export type Visibility = "organisation" | "restricted";
export type AccessLevel = "read" | "write";
export type DocumentStatus = "uploaded" | "processing" | "indexed" | "failed";
export type FileType = "pdf" | "docx" | "txt" | "md";
export type AnswerStatus = "answered" | "no_evidence" | "unsupported" | "failed";

export interface User {
  id: string;
  name: string;
  email: string;
}

export interface Organisation {
  id: string;
  name: string;
}

export interface Me {
  user: User;
  organisation: Organisation | null;
  role: Role | null;
  organisations: { organisation: Organisation; role: Role }[];
  assistant: { provider: string; model: string; ready: boolean };
  max_upload_bytes: number;
  /** Set for guests of a public demo. */
  demo: { expires_at: string; uploads_per_day: number } | null;
}

export interface AuthOptions {
  demo: boolean;
  registration: boolean;
}

export interface Member {
  user: User;
  role: Role;
  joined_at: string;
}

export interface Invitation {
  id: string;
  email: string;
  role: Role;
  expires_at: string;
}

export interface InvitationPreview {
  organisation_name: string;
  email: string;
  role: Role;
  has_account: boolean;
}

export interface CollectionRef {
  id: string;
  name: string;
  visibility: Visibility;
}

export interface Collection extends CollectionRef {
  description: string;
  document_count: number;
  can_write: boolean;
}

export interface Grant {
  user_id: string;
  access: AccessLevel;
}

export interface DocumentItem {
  id: string;
  title: string;
  filename: string;
  file_type: FileType;
  size_bytes: number;
  status: DocumentStatus;
  error_code: string | null;
  error_message: string | null;
  collection: CollectionRef;
  uploaded_by: string | null;
  created_at: string;
  indexed_at: string | null;
  page_count: number | null;
  word_count: number | null;
  chunk_count: number;
  flagged_chunk_count: number;
  author: string | null;
}

export interface DocumentDetail extends DocumentItem {
  can_edit: boolean;
}

export interface DocumentSection {
  position: number;
  page_number: number | null;
  heading: string | null;
  content: string;
}

export interface DocumentChunk {
  id: string;
  position: number;
  section_position: number;
  char_start: number;
  char_end: number;
  page_number: number | null;
  heading: string | null;
  token_count: number;
  injection_flag: boolean;
}

export interface Page<T> {
  items: T[];
  total: number;
}

export interface Conversation {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface Source {
  marker: number;
  cited: boolean;
  document_id: string | null;
  document_title: string;
  chunk_id: string | null;
  page_number: number | null;
  heading: string | null;
  content: string | null;
  excerpt_start: number;
  excerpt_end: number;
  support: number | null;
  similarity: number | null;
  available: boolean;
}

export interface Trace {
  provider: string;
  model: string;
  searched_for: string;
  mode: string;
  reranker: string;
  candidates: number;
  passages: number;
  removed_citations: number;
  retrieval_ms: number;
  generation_ms: number;
  total_ms: number;
  input_tokens: number;
  output_tokens: number;
}

export interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  created_at: string;
  status: AnswerStatus | null;
  trace: Trace | null;
  sources: Source[];
  withheld: boolean;
}

export interface ConversationDetail extends Conversation {
  messages: Message[];
}

export type AskEvent =
  | { type: "started"; conversation_id: string; title: string }
  | { type: "sources"; sources: Source[] }
  | { type: "delta"; text: string }
  | { type: "finished"; message: Message }
  | { type: "failed"; message: string };

export interface Dashboard {
  documents: Record<DocumentStatus, number>;
  recent_documents: DocumentItem[];
  in_progress: DocumentItem[];
  failed: DocumentItem[];
  recent_conversations: Conversation[];
}

export interface DailyUsage {
  day: string;
  questions: number;
  average_retrieval_ms: number;
  average_generation_ms: number;
  tokens: number;
  cost_usd: string;
}

export interface Analytics {
  since: string;
  documents: Record<DocumentStatus, number>;
  jobs: Record<"queued" | "running" | "succeeded" | "failed" | "superseded", number>;
  failures: Record<string, number>;
  queries: {
    questions: number;
    retrieved: number;
    answered: number;
    failed: number;
    average_total_ms: number | null;
    p95_total_ms: number | null;
    average_retrieval_ms: number | null;
    average_generation_ms: number | null;
    input_tokens: number;
    output_tokens: number;
    embedding_tokens: number;
    cost_usd: string;
  };
  daily: DailyUsage[];
}
