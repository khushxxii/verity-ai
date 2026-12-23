"use client";

import { ArrowRight, CornerDownLeft, FileText, Search, Upload } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useDeferredValue, useState } from "react";

import { AssistantNotice } from "@/components/assistant/assistant-notice";
import { FileIcon } from "@/components/documents/file-icon";
import { StatusBadge } from "@/components/documents/status-badge";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, SkeletonRows } from "@/components/ui/feedback";
import { Panel } from "@/components/ui/panel";
import { formatNumber, formatRelative } from "@/lib/format";
import { useCollections, useDashboard, useDocuments, useMe } from "@/lib/queries";
import type { Dashboard, DocumentItem } from "@/lib/types";

export function DashboardView() {
  const me = useMe();
  const dashboard = useDashboard();
  const collections = useCollections();
  const canUpload = collections.data?.some((collection) => collection.can_write) ?? false;

  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-8 lg:py-12">
      <h1 className="text-3xl font-semibold">Welcome, {me.user.name.split(" ")[0]}</h1>
      <p className="mt-1.5 text-muted">
        Ask a question and get an answer with the passage it came from.
      </p>
      <QuickSearch />
      <AssistantNotice className="mt-4" />

      {dashboard.error ? (
        <ErrorState error={dashboard.error} onRetry={() => void dashboard.refetch()} />
      ) : dashboard.data ? (
        <Overview data={dashboard.data} canUpload={canUpload} />
      ) : (
        <SkeletonRows rows={6} />
      )}
    </div>
  );
}

function QuickSearch() {
  const router = useRouter();
  const [text, setText] = useState("");
  const query = useDeferredValue(text.trim());
  const matches = useDocuments({ q: query, limit: 4 }, query.length >= 2);
  const showMatches = query.length >= 2 && (matches.data?.items.length ?? 0) > 0;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (text.trim().length >= 2) router.push(`/assistant?q=${encodeURIComponent(text.trim())}`);
  }

  return (
    <form
      onSubmit={submit}
      role="search"
      className="mt-6 overflow-hidden rounded-xl border border-line-strong bg-surface shadow-raised focus-within:border-accent"
    >
      <div className="flex items-center gap-3 pr-2 pl-4">
        <Search className="size-5 shrink-0 text-muted" aria-hidden />
        <input
          value={text}
          onChange={(event) => setText(event.target.value)}
          maxLength={2000}
          aria-label="Ask a question or find a document"
          placeholder="Ask a question or find a document"
          className="h-13 min-w-0 flex-1 bg-transparent text-base outline-none placeholder:text-faint"
        />
        <Button type="submit" disabled={text.trim().length < 2}>
          Ask <CornerDownLeft aria-hidden />
        </Button>
      </div>
      {showMatches && (
        <ul aria-label="Matching documents" className="border-t p-1.5">
          {matches.data?.items.map((document) => (
            <li key={document.id}>
              <Link
                href={`/documents/${document.id}`}
                className="flex items-center gap-3 rounded-md px-3 py-2 text-sm hover:bg-sunken"
              >
                <FileText className="size-4 text-muted" aria-hidden />
                <span className="truncate">{document.title}</span>
                <span className="ml-auto shrink-0 text-muted">{document.collection.name}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </form>
  );
}

function Overview({ data, canUpload }: { data: Dashboard; canUpload: boolean }) {
  const { indexed, processing, uploaded, failed } = data.documents;
  const total = indexed + processing + uploaded + failed;
  const activity = [...data.in_progress, ...data.failed];
  const figures = [
    { label: "Documents", value: total, href: "/documents" },
    { label: "Ready to search", value: indexed, href: "/documents?status=indexed" },
    { label: "In progress", value: processing + uploaded, href: "/documents" },
    { label: "Failed", value: failed, href: "/documents?status=failed" },
  ];

  return (
    <>
      <div className="mt-10 grid grid-cols-2 gap-y-6 border-y py-6 sm:grid-cols-4 sm:divide-x">
        {figures.map(({ label, value, href }) => (
          <Link key={label} href={href} className="group px-1 sm:px-6 sm:first:pl-0">
            <span className="block text-sm text-muted group-hover:text-ink">{label}</span>
            <span className="mt-1 block text-3xl font-semibold">{formatNumber(value)}</span>
          </Link>
        ))}
      </div>

      <div className="mt-8 grid grid-cols-[minmax(0,1fr)] items-start gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <Panel title="Recent uploads" action={<MoreLink href="/documents" label="All documents" />}>
          {data.recent_documents.length ? (
            <DocumentRows documents={data.recent_documents} />
          ) : (
            <EmptyState
              title="No documents yet"
              action={
                canUpload && (
                  <Button asChild>
                    <Link href="/documents/upload">
                      <Upload /> Upload documents
                    </Link>
                  </Button>
                )
              }
            >
              {canUpload
                ? "Upload a few files, and you can start asking questions about them."
                : "Documents shared with you will appear here."}
            </EmptyState>
          )}
        </Panel>
        <div className="space-y-6">
          <Panel
            title="Recent conversations"
            action={<MoreLink href="/conversations" label="All conversations" />}
          >
            {data.recent_conversations.length ? (
              <ul className="divide-y">
                {data.recent_conversations.map((conversation) => (
                  <li key={conversation.id}>
                    <Link
                      href={`/assistant/${conversation.id}`}
                      className="block px-5 py-3 hover:bg-page"
                    >
                      <span className="block truncate text-sm">{conversation.title}</span>
                      <span className="text-[0.8125rem] text-muted">
                        {formatRelative(conversation.updated_at)}
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            ) : (
              <EmptyState title="No conversations yet">
                Questions you ask are kept here, and only you can see them.
              </EmptyState>
            )}
          </Panel>
          <Panel title="Indexing activity">
            {activity.length ? (
              <DocumentRows documents={activity} />
            ) : (
              <p className="px-5 py-6 text-sm text-muted">
                Nothing is waiting, and nothing has failed.
              </p>
            )}
          </Panel>
        </div>
      </div>
    </>
  );
}

function MoreLink({ href, label }: { href: string; label: string }) {
  return (
    <Link
      href={href}
      className="flex shrink-0 items-center gap-1 text-sm text-accent hover:underline"
    >
      {label} <ArrowRight className="size-3.5" aria-hidden />
    </Link>
  );
}

function DocumentRows({ documents }: { documents: DocumentItem[] }) {
  return (
    <ul className="divide-y">
      {documents.map((document) => (
        <li key={document.id}>
          <Link
            href={`/documents/${document.id}`}
            className="flex items-center gap-3.5 px-5 py-3 hover:bg-page"
          >
            <FileIcon type={document.file_type} />
            <span className="min-w-0 flex-1">
              <span className="block truncate text-sm font-medium">{document.title}</span>
              <span className="block truncate text-[0.8125rem] text-muted">
                {document.status === "failed"
                  ? document.error_message
                  : `${document.collection.name}, ${formatRelative(document.created_at)}`}
              </span>
            </span>
            <StatusBadge status={document.status} />
          </Link>
        </li>
      ))}
    </ul>
  );
}
