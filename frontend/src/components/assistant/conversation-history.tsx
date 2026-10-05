"use client";

import { Pencil, Search, Trash2 } from "lucide-react";
import Link from "next/link";
import { type FormEvent, useDeferredValue, useState } from "react";
import { toast } from "sonner";

import { Page } from "@/components/layout/page";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState, ErrorState, SkeletonRows } from "@/components/ui/feedback";
import { Field, Input } from "@/components/ui/input";
import { Panel } from "@/components/ui/panel";
import { api, errorMessage } from "@/lib/api";
import { formatRelative } from "@/lib/format";
import { useAction, useConversations } from "@/lib/queries";
import type { Conversation } from "@/lib/types";

const REFRESHES = ["conversations", "conversation", "dashboard"];
const PAGE_SIZE = 30;
// The largest page the API returns.
const MAX_SHOWN = 100;

export function ConversationHistory() {
  const [text, setText] = useState("");
  const [limit, setLimit] = useState(PAGE_SIZE);
  const query = useDeferredValue(text.trim());
  const { data, error, isPending, refetch } = useConversations(query, limit);
  const [renaming, setRenaming] = useState<Conversation | null>(null);
  const [deleting, setDeleting] = useState<Conversation | null>(null);
  const remove = useAction((id: string) => api.delete(`/conversations/${id}`), REFRESHES);

  return (
    <Page
      title="Conversations"
      description="Your questions and answers. Nobody else can see them, not even admins."
      actions={
        <Button asChild>
          <Link href="/assistant">New conversation</Link>
        </Button>
      }
    >
      <div className="relative mb-4 max-w-md">
        <Search
          className="pointer-events-none absolute top-2.5 left-3 size-4 text-muted"
          aria-hidden
        />
        <Input
          type="search"
          value={text}
          onChange={(event) => setText(event.target.value)}
          aria-label="Search questions and answers"
          placeholder="Search questions and answers"
          className="pl-9"
        />
      </div>
      <Panel>
        {error ? (
          <ErrorState error={error} onRetry={() => void refetch()} />
        ) : isPending ? (
          <SkeletonRows />
        ) : data.items.length === 0 ? (
          <EmptyState title={query ? "Nothing matches" : "No conversations yet"}>
            {query
              ? "Try another word from the question or the answer."
              : "Ask the assistant something, and it will be kept here."}
          </EmptyState>
        ) : (
          <ul aria-label="Conversations" className="divide-y">
            {data.items.map((conversation) => (
              <li
                key={conversation.id}
                className="relative flex items-center gap-3 px-5 py-3 hover:bg-page"
              >
                <Link
                  href={`/assistant/${conversation.id}`}
                  className="min-w-0 flex-1 truncate after:absolute after:inset-0"
                >
                  {conversation.title}
                </Link>
                <span className="hidden shrink-0 text-sm text-muted sm:block">
                  {formatRelative(conversation.updated_at)}
                </span>
                <span className="relative z-10 flex shrink-0">
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={`Rename ${conversation.title}`}
                    onClick={() => setRenaming(conversation)}
                  >
                    <Pencil />
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={`Delete ${conversation.title}`}
                    onClick={() => setDeleting(conversation)}
                  >
                    <Trash2 />
                  </Button>
                </span>
              </li>
            ))}
          </ul>
        )}
      </Panel>
      {data && data.total > data.items.length && (
        <div className="mt-4 text-center text-sm text-muted">
          {limit < MAX_SHOWN ? (
            <Button variant="secondary" onClick={() => setLimit(MAX_SHOWN)}>
              Show more
            </Button>
          ) : (
            `Showing the latest ${data.items.length} of ${data.total}. Search to find older ones.`
          )}
        </div>
      )}
      {renaming && <RenameConversation conversation={renaming} onClose={() => setRenaming(null)} />}
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={() => setDeleting(null)}
        title="Delete this conversation?"
        description="Its questions and answers are removed for good."
        action="Delete conversation"
        onConfirm={async () => {
          if (deleting) await remove.mutateAsync(deleting.id);
          toast.success("Conversation deleted");
        }}
      />
    </Page>
  );
}

function RenameConversation({
  conversation,
  onClose,
}: {
  conversation: Conversation;
  onClose: () => void;
}) {
  const rename = useAction(
    (title: string) => api.patch(`/conversations/${conversation.id}`, { title }),
    REFRESHES,
  );

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    rename.mutate(String(new FormData(event.currentTarget).get("title")), { onSuccess: onClose });
  }

  return (
    <Dialog open onOpenChange={onClose} title="Rename conversation">
      <form onSubmit={submit} className="space-y-4">
        <Field
          id="title"
          label="Title"
          error={rename.error ? errorMessage(rename.error) : undefined}
        >
          <Input
            id="title"
            name="title"
            defaultValue={conversation.title}
            maxLength={200}
            required
          />
        </Field>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" loading={rename.isPending}>
            Save
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
