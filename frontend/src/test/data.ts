import type { Collection, DocumentDetail, Me, Message, Role, Source } from "@/lib/types";

export function makeMe(role: Role = "admin"): Me {
  const organisation = { id: "org-1", name: "Halden" };
  return {
    user: { id: "user-1", name: "Avery Collins", email: "avery@example.com" },
    organisation,
    role,
    organisations: [{ organisation, role }],
    assistant: { provider: "openai", model: "test-model", ready: true },
    max_upload_bytes: 1024,
    demo: null,
  };
}

export function makeCollection(change: Partial<Collection> = {}): Collection {
  return {
    id: "col-1",
    name: "General",
    visibility: "organisation",
    description: "",
    document_count: 0,
    can_write: true,
    ...change,
  };
}

export function makeDocument(change: Partial<DocumentDetail> = {}): DocumentDetail {
  return {
    id: "doc-1",
    title: "Leave policy",
    filename: "leave-policy.pdf",
    file_type: "pdf",
    size_bytes: 500,
    status: "indexed",
    error_code: null,
    error_message: null,
    collection: { id: "col-1", name: "General", visibility: "organisation" },
    uploaded_by: "Avery Collins",
    created_at: "2026-01-05T10:00:00Z",
    indexed_at: "2026-01-05T10:00:05Z",
    page_count: 2,
    word_count: 90,
    chunk_count: 2,
    flagged_chunk_count: 0,
    author: null,
    can_edit: true,
    ...change,
  };
}

export function makeSource(change: Partial<Source> = {}): Source {
  const content = "Leave is 27 days. Unused days expire in March.";
  return {
    marker: 1,
    cited: true,
    document_id: "doc-1",
    document_title: "Leave policy",
    chunk_id: "chunk-1",
    page_number: 2,
    heading: null,
    content,
    excerpt_start: 0,
    excerpt_end: 17,
    support: 0.9,
    similarity: 0.7,
    available: true,
    ...change,
  };
}

export function makeAnswer(change: Partial<Message> = {}): Message {
  return {
    id: "answer-1",
    role: "assistant",
    content: "You get 27 days of leave [1].",
    created_at: "2026-01-05T10:00:00Z",
    status: "answered",
    trace: null,
    sources: [makeSource()],
    withheld: false,
    ...change,
  };
}

export function makeQuestion(content: string): Message {
  return { ...makeAnswer(), id: "question-1", role: "user", content, status: null, sources: [] };
}
