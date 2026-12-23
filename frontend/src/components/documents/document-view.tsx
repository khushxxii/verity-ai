"use client";

import { ArrowLeft, ExternalLink, MessageSquareText, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, Notice, SkeletonRows } from "@/components/ui/feedback";
import { Panel } from "@/components/ui/panel";
import { documentFileUrl } from "@/lib/api";
import { formatBytes, formatDate, formatNumber } from "@/lib/format";
import { useDocument, useDocumentContent } from "@/lib/queries";
import type { DocumentChunk, DocumentDetail, DocumentSection } from "@/lib/types";
import { cn } from "@/lib/utils";

import { DocumentActions } from "./document-actions";
import { StatusBadge } from "./status-badge";

export function DocumentView({ id, passageId }: { id: string; passageId?: string }) {
  const router = useRouter();
  const document = useDocument(id);
  const content = useDocumentContent(document.data);
  const [selected, setSelected] = useState(passageId);

  if (document.error) {
    return <ErrorState error={document.error} onRetry={() => void document.refetch()} />;
  }
  if (!document.data) return <SkeletonRows rows={8} />;
  const item = document.data;
  const chunk = content.data?.chunks.find((candidate) => candidate.id === selected);

  return (
    <div className="mx-auto max-w-6xl px-4 py-6 sm:px-8 lg:py-8">
      <Link
        href="/documents"
        className="inline-flex items-center gap-1.5 text-sm text-muted hover:text-ink"
      >
        <ArrowLeft className="size-4" aria-hidden /> Documents
      </Link>
      <header className="mt-4 flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-2xl font-semibold wrap-anywhere">{item.title}</h1>
          <p className="mt-1 text-sm text-muted">
            {item.collection.name}, added by {item.uploaded_by ?? "a former member"} on{" "}
            {formatDate(item.created_at)}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge status={item.status} />
          <Button asChild variant="secondary">
            <a
              href={documentFileUrl(id, { inline: true, page: chunk?.page_number })}
              target="_blank"
              rel="noreferrer"
            >
              <ExternalLink aria-hidden /> Open original
            </a>
          </Button>
          <DocumentActions
            document={item}
            canEdit={item.can_edit}
            onDeleted={() => router.replace("/documents")}
          />
        </div>
      </header>

      {item.status === "failed" && (
        <Notice tone="critical" className="mt-6">
          <strong className="font-semibold">Indexing failed.</strong> {item.error_message}
        </Notice>
      )}
      {item.flagged_chunk_count > 0 && (
        <Notice tone="warning" className="mt-6">
          <strong className="font-semibold">Some text looks like instructions to an AI.</strong> It
          is treated as ordinary text and cannot give the assistant orders. Read the marked passages
          if you did not expect this.
        </Notice>
      )}

      <div className="mt-7 grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_19rem]">
        <Panel className="order-2 lg:order-1">
          {!item.indexed_at ? (
            <EmptyState
              title={
                item.status === "failed" ? "No text to show" : "This document is being indexed"
              }
            >
              {item.status === "failed"
                ? "The original file is still available."
                : "Its text appears here as soon as it is ready."}
            </EmptyState>
          ) : content.error ? (
            <ErrorState error={content.error} onRetry={() => void content.refetch()} />
          ) : content.data ? (
            <Reader sections={content.data.sections} chunk={chunk} />
          ) : (
            <SkeletonRows rows={10} />
          )}
        </Panel>
        <aside className="order-1 space-y-6 lg:sticky lg:top-6 lg:order-2">
          <Details item={item} />
          {content.data && (
            <Passages
              chunks={content.data.chunks}
              sections={content.data.sections}
              selected={selected}
              onSelect={setSelected}
            />
          )}
        </aside>
      </div>
    </div>
  );
}

function Details({ item }: { item: DocumentDetail }) {
  const rows = [
    ["File", item.filename],
    ["Size", formatBytes(item.size_bytes)],
    ["Pages", item.page_count && formatNumber(item.page_count)],
    ["Words", item.word_count && formatNumber(item.word_count)],
    ["Author", item.author],
    ["Indexed", item.indexed_at && formatDate(item.indexed_at)],
  ].filter(([, value]) => value);
  return (
    <Panel>
      <dl className="space-y-2 p-5 text-sm">
        {rows.map(([label, value]) => (
          <div key={label} className="flex gap-3">
            <dt className="w-16 shrink-0 text-muted">{label}</dt>
            <dd className="min-w-0 wrap-anywhere">{value}</dd>
          </div>
        ))}
      </dl>
      {item.indexed_at && (
        <div className="border-t p-3">
          <Button asChild variant="secondary" className="w-full">
            <Link
              href={`/assistant?q=${encodeURIComponent(`What are the main points of “${item.title}”?`)}`}
            >
              <MessageSquareText aria-hidden /> Ask about this document
            </Link>
          </Button>
        </div>
      )}
    </Panel>
  );
}

function Passages({
  chunks,
  sections,
  selected,
  onSelect,
}: {
  chunks: DocumentChunk[];
  sections: DocumentSection[];
  selected?: string;
  onSelect: (id: string) => void;
}) {
  return (
    <Panel title="Indexed passages">
      <ul className="max-h-96 overflow-y-auto p-1.5">
        {chunks.map((chunk) => (
          <li key={chunk.id}>
            <button
              type="button"
              aria-pressed={chunk.id === selected}
              onClick={() => onSelect(chunk.id)}
              className={cn(
                "w-full rounded-md px-3 py-2 text-left text-sm hover:bg-sunken",
                chunk.id === selected && "bg-marker-soft hover:bg-marker-soft",
              )}
            >
              <span className="flex items-center gap-2 text-[0.8125rem] text-muted">
                {chunk.page_number ? `Page ${chunk.page_number}` : `Passage ${chunk.position + 1}`}
                {chunk.injection_flag && (
                  <TriangleAlert
                    className="size-3.5 text-warning"
                    aria-label="Looks like instructions to an AI"
                  />
                )}
              </span>
              <span className="line-clamp-2 font-source">
                {sections[chunk.section_position]?.content.slice(chunk.char_start, chunk.char_end)}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </Panel>
  );
}

function Reader({ sections, chunk }: { sections: DocumentSection[]; chunk?: DocumentChunk }) {
  const mark = useRef<HTMLElement>(null);
  const chunkId = chunk?.id;

  useEffect(() => {
    if (chunkId) mark.current?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [chunkId]);

  return (
    <article className="px-6 py-8 font-source text-[1.0625rem] leading-relaxed sm:px-12 sm:py-10">
      {sections.map((section) => {
        const marked = chunk?.section_position === section.position ? chunk : undefined;
        return (
          <section key={section.position} className="mx-auto max-w-[66ch] [&+section]:mt-9">
            {section.heading && (
              <h2 className="mb-2 font-sans text-base font-semibold">
                {section.heading.split(" > ").at(-1)}
              </h2>
            )}
            <div className="wrap-anywhere whitespace-pre-line">
              {marked ? (
                <>
                  {section.content.slice(0, marked.char_start)}
                  <mark ref={mark} className="marker">
                    {section.content.slice(marked.char_start, marked.char_end)}
                  </mark>
                  {section.content.slice(marked.char_end)}
                </>
              ) : (
                section.content
              )}
            </div>
            {section.page_number && (
              <p className="mt-6 border-b pb-2 text-right font-sans text-[0.8125rem] text-muted">
                Page {section.page_number}
              </p>
            )}
          </section>
        );
      })}
    </article>
  );
}
