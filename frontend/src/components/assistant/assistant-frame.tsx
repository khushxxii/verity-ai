"use client";

import { History, SquarePen } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { type ReactNode, useState } from "react";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { SkeletonRows } from "@/components/ui/feedback";
import { useConversations } from "@/lib/queries";
import { cn } from "@/lib/utils";

/** Keeps the conversation list in place while the conversation beside it changes. */
export function AssistantFrame({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="flex h-[calc(100dvh-3.5rem)] lg:h-dvh">
      <aside className="hidden w-64 shrink-0 border-r xl:block">
        <ConversationList />
      </aside>
      <Dialog open={open} onOpenChange={setOpen} title="Conversations" placement="left">
        <ConversationList onNavigate={() => setOpen(false)} />
      </Dialog>
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex h-12 shrink-0 items-center justify-between border-b px-3 xl:hidden">
          <Button variant="ghost" size="small" onClick={() => setOpen(true)}>
            <History aria-hidden /> Conversations
          </Button>
          <Button asChild variant="ghost" size="small">
            <Link href="/assistant">
              <SquarePen aria-hidden /> New
            </Link>
          </Button>
        </div>
        <div className="min-h-0 flex-1">{children}</div>
      </div>
    </div>
  );
}

function ConversationList({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  const { data, isPending } = useConversations("");
  return (
    <div className="flex h-full flex-col">
      <div className="p-3">
        <Button asChild variant="secondary" className="w-full">
          <Link href="/assistant" onClick={onNavigate}>
            <SquarePen aria-hidden /> New conversation
          </Link>
        </Button>
      </div>
      <nav aria-label="Conversations" className="min-h-0 flex-1 overflow-y-auto px-3 pb-3">
        {isPending ? (
          <SkeletonRows />
        ) : (
          <ul className="space-y-0.5">
            {data?.items.map((conversation) => {
              const active = pathname === `/assistant/${conversation.id}`;
              return (
                <li key={conversation.id}>
                  <Link
                    href={`/assistant/${conversation.id}`}
                    onClick={onNavigate}
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "block truncate rounded-md px-3 py-2 text-sm text-muted hover:bg-sunken hover:text-ink",
                      active && "bg-sunken font-medium text-ink",
                    )}
                  >
                    {conversation.title}
                  </Link>
                </li>
              );
            })}
          </ul>
        )}
        {data && data.total > data.items.length && (
          <Link
            href="/conversations"
            onClick={onNavigate}
            className="mt-2 block px-3 text-sm text-accent hover:underline"
          >
            Show all {data.total}
          </Link>
        )}
      </nav>
    </div>
  );
}
