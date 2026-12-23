import { toApiError } from "./api";
import type { AskEvent } from "./types";

/** Splits a server-sent event stream into events. Chunks can end anywhere, even mid-character. */
export async function* readEvents(body: ReadableStream<Uint8Array>): AsyncGenerator<AskEvent> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      let end: number;
      while ((end = buffer.indexOf("\n\n")) >= 0) {
        const event = buffer.slice(0, end);
        buffer = buffer.slice(end + 2);
        if (event.startsWith("data: ")) yield JSON.parse(event.slice(6)) as AskEvent;
      }
      if (done) return;
    }
  } finally {
    reader.releaseLock();
  }
}

export interface AskInput {
  question: string;
  conversation_id?: string;
  collection_ids?: string[];
}

export async function* ask(input: AskInput, signal: AbortSignal): AsyncGenerator<AskEvent> {
  const response = await fetch("/api/v1/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
    signal,
  });
  if (!response.ok || !response.body) throw toApiError(response.status, await response.text());
  yield* readEvents(response.body);
}
