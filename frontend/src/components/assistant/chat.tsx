"use client";

import { ArrowUp, Square } from "lucide-react";
import {
  type FormEvent,
  type KeyboardEvent,
  useEffect,
  useEffectEvent,
  useRef,
  useState,
} from "react";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { ErrorState, SkeletonRows } from "@/components/ui/feedback";
import { useCollections, useConversation, useSuggestedQuestions } from "@/lib/queries";
import type { Source } from "@/lib/types";
import { useMediaQuery } from "@/lib/use-media-query";

import { AnswerMessage, PendingAnswer, QuestionMessage } from "./messages";
import { AssistantNotice } from "./assistant-notice";
import { CollectionFilter } from "./collection-filter";
import { SourcePanel } from "./source-panel";
import { useAsk } from "./use-ask";

interface ChatProps {
  conversationId?: string;
  initialQuestion?: string;
}

export function Chat({ conversationId, initialQuestion }: ChatProps) {
  const conversation = useConversation(conversationId);
  const { turn, busy, send, stop, dismiss } = useAsk(conversationId);
  const [source, setSource] = useState<Source | null>(null);
  const [collections, setCollections] = useState<string[]>([]);
  const wide = useMediaQuery("(min-width: 1280px)");
  const end = useRef<HTMLDivElement>(null);
  const messages = conversation.data?.messages ?? [];

  function submit(question: string) {
    setSource(null);
    void send(question, collections);
  }

  const askInitial = useEffectEvent((question: string) => {
    // Without this, reloading the page would ask again.
    window.history.replaceState(null, "", "/assistant");
    submit(question);
  });
  useEffect(() => {
    if (!initialQuestion) return;
    // Deferred so that React's development double mount cancels the first attempt.
    const timer = setTimeout(() => askInitial(initialQuestion), 0);
    return () => clearTimeout(timer);
  }, [initialQuestion]);

  const lastMessage = messages.at(-1)?.id;
  const question = turn?.question;
  useEffect(() => {
    if (lastMessage || question) end.current?.scrollIntoView({ block: "end" });
  }, [lastMessage, question]);

  if (conversation.error) {
    return <ErrorState error={conversation.error} onRetry={() => void conversation.refetch()} />;
  }
  const empty = !conversationId && !turn && !initialQuestion;

  return (
    <div className="flex h-full">
      <section aria-label="Conversation" className="flex min-w-0 flex-1 flex-col">
        <div className="min-h-0 flex-1 overflow-y-auto">
          <div className="mx-auto max-w-3xl px-4 py-8 sm:px-8">
            {conversationId && conversation.isPending && <SkeletonRows rows={5} />}
            {empty && <Welcome onAsk={submit} />}
            {messages.map((message) =>
              message.role === "user" ? (
                <QuestionMessage key={message.id} text={message.content} />
              ) : (
                <AnswerMessage
                  key={message.id}
                  message={message}
                  selected={source}
                  onSelect={setSource}
                />
              ),
            )}
            {turn && (
              <>
                <QuestionMessage text={turn.question} />
                <PendingAnswer
                  turn={turn}
                  onSelect={setSource}
                  onRetry={() => {
                    dismiss();
                    submit(turn.question);
                  }}
                />
              </>
            )}
            <div ref={end} />
          </div>
        </div>
        <Composer
          busy={busy}
          onAsk={submit}
          onStop={stop}
          collections={collections}
          onCollections={setCollections}
        />
      </section>
      {source && wide && (
        <aside aria-label="Source" className="w-[25rem] shrink-0 border-l bg-surface">
          <SourcePanel source={source} onClose={() => setSource(null)} />
        </aside>
      )}
      <Dialog
        open={source !== null && !wide}
        onOpenChange={() => setSource(null)}
        title="Source"
        placement="right"
      >
        {source && <SourcePanel source={source} onClose={() => setSource(null)} />}
      </Dialog>
    </div>
  );
}

function Welcome({ onAsk }: { onAsk: (question: string) => void }) {
  const { data: suggestions } = useSuggestedQuestions();
  return (
    <div className="pt-[12vh]">
      <h1 className="text-3xl font-semibold">What do you want to know?</h1>
      <p className="mt-2 max-w-xl text-muted">
        Answers come only from documents you can read. Each statement links to its passage, so you
        can check it yourself.
      </p>
      <AssistantNotice className="mt-6" />
      {suggestions && suggestions.length > 0 && (
        <ul aria-label="Suggested questions" className="mt-8 divide-y border-y">
          {suggestions.map((suggestion) => (
            <li key={suggestion}>
              <button
                type="button"
                onClick={() => onAsk(suggestion)}
                className="w-full py-3 text-left text-ink hover:text-accent"
              >
                {suggestion}
              </button>
            </li>
          ))}
        </ul>
      )}
      {suggestions?.length === 0 && (
        <p className="mt-8 text-sm text-muted">
          There are no indexed documents yet. Questions can be answered once one is ready.
        </p>
      )}
    </div>
  );
}

interface ComposerProps {
  busy: boolean;
  onAsk: (question: string) => void;
  onStop: () => void;
  collections: string[];
  onCollections: (ids: string[]) => void;
}

function Composer({ busy, onAsk, onStop, collections, onCollections }: ComposerProps) {
  const [text, setText] = useState("");
  const { data: available = [] } = useCollections();
  const ready = text.trim().length >= 2 && !busy;

  function submit(event?: FormEvent) {
    event?.preventDefault();
    if (!ready) return;
    onAsk(text.trim());
    setText("");
  }

  function handleKey(event: KeyboardEvent) {
    // Enter can also confirm a character in Japanese or Chinese input, which must not send.
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      submit();
    }
  }

  return (
    <form onSubmit={submit} className="mx-auto w-full max-w-3xl px-4 pb-5 sm:px-8">
      <div className="rounded-xl border border-line-strong bg-surface shadow-raised focus-within:border-accent">
        <textarea
          value={text}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={handleKey}
          rows={1}
          maxLength={2000}
          aria-label="Your question"
          placeholder="Ask about your documents"
          className="field-sizing-content max-h-48 min-h-12 w-full resize-none bg-transparent px-4 pt-3.5 outline-none placeholder:text-faint"
        />
        <div className="flex items-center justify-between px-2 pb-2">
          <CollectionFilter
            collections={available}
            selected={collections}
            onChange={onCollections}
          />
          {busy ? (
            <Button size="icon" variant="secondary" aria-label="Stop" onClick={onStop}>
              <Square className="fill-current" />
            </Button>
          ) : (
            <Button type="submit" size="icon" aria-label="Ask" disabled={!ready}>
              <ArrowUp />
            </Button>
          )}
        </div>
      </div>
    </form>
  );
}
