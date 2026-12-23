import {
  keepPreviousData,
  queryOptions,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import { api } from "./api";
import type {
  Analytics,
  Collection,
  Conversation,
  ConversationDetail,
  Dashboard,
  DocumentChunk,
  DocumentDetail,
  DocumentItem,
  DocumentSection,
  Grant,
  Invitation,
  Me,
  Member,
  Page,
} from "./types";

/** Documents are polled only while something is still being indexed. */
const POLL_MS = 2000;

const pending = (document: DocumentItem) =>
  document.status === "uploaded" || document.status === "processing";

export const meQuery = queryOptions({
  queryKey: ["me"],
  queryFn: () => api.get<Me>("/auth/me"),
  staleTime: 60_000,
});

export function useMe(): Me {
  const { data } = useQuery(meQuery);
  // The application shell renders its children only after this has loaded.
  if (!data) throw new Error("useMe was called outside the signed-in area");
  return data;
}

export function useDashboard() {
  return useQuery({
    queryKey: ["dashboard"],
    queryFn: () => api.get<Dashboard>("/dashboard"),
    refetchInterval: ({ state }) => (state.data?.in_progress.length ? POLL_MS : false),
  });
}

export interface DocumentFilters {
  q?: string;
  status?: string;
  collection_id?: string;
  file_type?: string;
  sort?: string;
  limit?: number;
  offset?: number;
}

export function useDocuments(filters: DocumentFilters, enabled = true) {
  return useQuery({
    queryKey: ["documents", filters],
    queryFn: () => api.get<Page<DocumentItem>>("/documents", { ...filters }),
    placeholderData: keepPreviousData,
    enabled,
    refetchInterval: ({ state }) => (state.data?.items.some(pending) ? POLL_MS : false),
  });
}

export function useDocument(id: string) {
  return useQuery({
    queryKey: ["document", id],
    queryFn: () => api.get<DocumentDetail>(`/documents/${id}`),
    refetchInterval: ({ state }) => (state.data && pending(state.data) ? POLL_MS : false),
  });
}

export function useDocumentContent(document: DocumentDetail | undefined) {
  return useQuery({
    // The indexing time makes a re-indexed document load its new content.
    queryKey: ["document", document?.id, "content", document?.indexed_at],
    queryFn: () =>
      api.get<{ sections: DocumentSection[]; chunks: DocumentChunk[] }>(
        `/documents/${document?.id}/content`,
      ),
    enabled: Boolean(document?.indexed_at),
  });
}

export function useCollections() {
  return useQuery({
    queryKey: ["collections"],
    queryFn: () => api.get<Collection[]>("/collections"),
  });
}

export function useGrants(collectionId: string) {
  return useQuery({
    queryKey: ["collections", collectionId, "grants"],
    queryFn: () => api.get<Grant[]>(`/collections/${collectionId}/grants`),
  });
}

export function useMembers() {
  return useQuery({ queryKey: ["members"], queryFn: () => api.get<Member[]>("/members") });
}

export function useInvitations() {
  return useQuery({
    queryKey: ["invitations"],
    queryFn: () => api.get<Invitation[]>("/invitations"),
  });
}

export function useConversations(q: string, limit = 30, offset = 0) {
  return useQuery({
    queryKey: ["conversations", { q, limit, offset }],
    queryFn: () => api.get<Page<Conversation>>("/conversations", { q, limit, offset }),
    placeholderData: keepPreviousData,
  });
}

export function useConversation(id: string | undefined) {
  return useQuery({
    queryKey: ["conversation", id],
    queryFn: () => api.get<ConversationDetail>(`/conversations/${id}`),
    enabled: Boolean(id),
  });
}

export function useSuggestedQuestions() {
  return useQuery({
    queryKey: ["suggested-questions"],
    queryFn: () => api.get<string[]>("/suggested-questions"),
  });
}

export function useAnalytics(days: number) {
  return useQuery({
    queryKey: ["analytics", days],
    queryFn: () => api.get<Analytics>("/analytics", { days }),
    placeholderData: keepPreviousData,
  });
}

/** A mutation that refreshes the named queries when it succeeds. */
export function useAction<Input, Output>(
  action: (input: Input) => Promise<Output>,
  refreshes: string[],
) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: action,
    onSuccess: () =>
      Promise.all(refreshes.map((key) => client.invalidateQueries({ queryKey: [key] }))),
  });
}
