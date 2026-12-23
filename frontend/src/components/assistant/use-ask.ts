import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { api, errorMessage } from "@/lib/api";
import { ask } from "@/lib/ask";
import type { ConversationDetail, Source } from "@/lib/types";

/** The question being answered. Once finished it becomes part of the stored conversation. */
export interface PendingTurn {
  question: string;
  text: string;
  /** Null until the search has finished. */
  sources: Source[] | null;
  error: string | null;
}

export function useAsk(conversationId: string | undefined) {
  const router = useRouter();
  const client = useQueryClient();
  const [turn, setTurn] = useState<PendingTurn | null>(null);
  const controller = useRef<AbortController | null>(null);
  const busy = turn !== null && turn.error === null;

  // Leaving the page ends the request, and the server then stops generating.
  useEffect(() => () => controller.current?.abort(), []);

  const send = useCallback(
    async (question: string, collectionIds: string[]) => {
      const abort = new AbortController();
      controller.current = abort;
      let id = conversationId;
      setTurn({ question, text: "", sources: null, error: null });

      /** Shows the stored conversation. A new one gets its own address only now, because changing
       * the address earlier would remount this component in the middle of the answer. */
      async function showStored() {
        if (!id) return setTurn(null);
        const target = id;
        await client.fetchQuery({
          queryKey: ["conversation", target],
          queryFn: () => api.get<ConversationDetail>(`/conversations/${target}`),
          staleTime: 0,
        });
        void client.invalidateQueries({ queryKey: ["conversations"] });
        void client.invalidateQueries({ queryKey: ["dashboard"] });
        void client.invalidateQueries({ queryKey: ["analytics"] });
        if (conversationId) setTurn(null);
        else router.replace(`/assistant/${target}`);
      }

      try {
        for await (const event of ask(
          {
            question,
            conversation_id: conversationId,
            collection_ids: collectionIds.length ? collectionIds : undefined,
          },
          abort.signal,
        )) {
          if (event.type === "started") id = event.conversation_id;
          else if (event.type === "sources") {
            setTurn((current) => current && { ...current, sources: event.sources });
          } else if (event.type === "delta") {
            setTurn((current) => current && { ...current, text: current.text + event.text });
          }
        }
        await showStored();
      } catch (error) {
        if (abort.signal.aborted) return;
        setTurn((current) => current && { ...current, error: errorMessage(error) });
      }
    },
    [client, conversationId, router],
  );

  const stop = useCallback(() => {
    controller.current?.abort();
    setTurn(null);
    void client.invalidateQueries({ queryKey: ["conversations"] });
    if (conversationId) {
      void client.invalidateQueries({ queryKey: ["conversation", conversationId] });
    }
  }, [client, conversationId]);

  return { turn, busy, send, stop, dismiss: () => setTurn(null) };
}
