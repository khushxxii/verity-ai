"use client";

import { ChevronLeft, ChevronRight, Lock, Search, Upload } from "lucide-react";
import Link from "next/link";
import { useDeferredValue, useState } from "react";

import { Page } from "@/components/layout/page";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, SkeletonRows } from "@/components/ui/feedback";
import { Input, Select } from "@/components/ui/input";
import { Panel } from "@/components/ui/panel";
import { formatBytes, formatDate, plural } from "@/lib/format";
import { useCollections, useDocuments } from "@/lib/queries";
import type { DocumentItem } from "@/lib/types";

import { DocumentActions } from "./document-actions";
import { FileIcon } from "./file-icon";
import { STATUS_LABELS, StatusBadge } from "./status-badge";

const PAGE_SIZE = 25;

interface DocumentLibraryProps {
  initialStatus: string;
  initialCollection: string;
}

export function DocumentLibrary({ initialStatus, initialCollection }: DocumentLibraryProps) {
  const [filters, setFilters] = useState({
    q: "",
    status: initialStatus,
    collection_id: initialCollection,
    file_type: "",
    sort: "newest",
  });
  const [offset, setOffset] = useState(0);
  const query = useDeferredValue(filters);
  const { data, error, isPending, refetch } = useDocuments({ ...query, limit: PAGE_SIZE, offset });
  const { data: collections = [] } = useCollections();
  const writable = new Set(collections.filter((c) => c.can_write).map((c) => c.id));
  const filtered = Boolean(
    filters.q || filters.status || filters.collection_id || filters.file_type,
  );

  function change(name: keyof typeof filters, value: string) {
    setFilters((current) => ({ ...current, [name]: value }));
    setOffset(0);
  }

  const upload = writable.size > 0 && (
    <Button asChild>
      <Link href="/documents/upload">
        <Upload /> Upload documents
      </Link>
    </Button>
  );

  return (
    <Page title="Documents" description="Everything you can read and ask about." actions={upload}>
      <div className="mb-4 flex flex-wrap gap-2">
        <div className="relative min-w-60 flex-1">
          <Search
            className="pointer-events-none absolute top-2.5 left-3 size-4 text-muted"
            aria-hidden
          />
          <Input
            type="search"
            value={filters.q}
            onChange={(event) => change("q", event.target.value)}
            aria-label="Search by title or file name"
            placeholder="Search by title or file name"
            className="pl-9"
          />
        </div>
        <Select
          aria-label="Collection"
          value={filters.collection_id}
          onChange={(event) => change("collection_id", event.target.value)}
          className="w-auto max-w-52"
        >
          <option value="">All collections</option>
          {collections.map((collection) => (
            <option key={collection.id} value={collection.id}>
              {collection.name}
            </option>
          ))}
        </Select>
        <Select
          aria-label="Status"
          value={filters.status}
          onChange={(event) => change("status", event.target.value)}
          className="w-auto"
        >
          <option value="">Any status</option>
          {Object.entries(STATUS_LABELS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </Select>
        <Select
          aria-label="File type"
          value={filters.file_type}
          onChange={(event) => change("file_type", event.target.value)}
          className="w-auto"
        >
          <option value="">Any type</option>
          <option value="pdf">PDF</option>
          <option value="docx">Word</option>
          <option value="md">Markdown</option>
          <option value="txt">Text</option>
        </Select>
        <Select
          aria-label="Sort by"
          value={filters.sort}
          onChange={(event) => change("sort", event.target.value)}
          className="w-auto"
        >
          <option value="newest">Newest first</option>
          <option value="oldest">Oldest first</option>
          <option value="title">Title</option>
          <option value="size">Largest first</option>
        </Select>
      </div>

      <Panel>
        {error ? (
          <ErrorState error={error} onRetry={() => void refetch()} />
        ) : isPending ? (
          <SkeletonRows rows={6} />
        ) : data.items.length === 0 ? (
          filtered ? (
            <EmptyState title="No documents match">Try fewer filters or another word.</EmptyState>
          ) : (
            <EmptyState title="No documents yet" action={upload}>
              {writable.size
                ? "Upload PDF, Word, Markdown or text files to start asking questions."
                : "Documents shared with you will appear here."}
            </EmptyState>
          )
        ) : (
          <ul aria-label="Documents" className="divide-y">
            {data.items.map((document) => (
              <DocumentRow
                key={document.id}
                document={document}
                canEdit={writable.has(document.collection.id)}
              />
            ))}
          </ul>
        )}
      </Panel>

      {data && data.total > 0 && (
        <div className="mt-4 flex items-center justify-between text-sm text-muted">
          <p aria-live="polite">{plural(data.total, "document")}</p>
          {data.total > PAGE_SIZE && (
            <div className="flex items-center gap-2">
              <Button
                variant="secondary"
                size="icon"
                aria-label="Previous page"
                disabled={offset === 0}
                onClick={() => setOffset(offset - PAGE_SIZE)}
              >
                <ChevronLeft />
              </Button>
              <span>
                {offset + 1} to {Math.min(offset + PAGE_SIZE, data.total)}
              </span>
              <Button
                variant="secondary"
                size="icon"
                aria-label="Next page"
                disabled={offset + PAGE_SIZE >= data.total}
                onClick={() => setOffset(offset + PAGE_SIZE)}
              >
                <ChevronRight />
              </Button>
            </div>
          )}
        </div>
      )}
    </Page>
  );
}

function DocumentRow({ document, canEdit }: { document: DocumentItem; canEdit: boolean }) {
  return (
    <li className="relative flex items-center gap-4 px-4 py-3 hover:bg-page sm:px-5">
      <FileIcon type={document.file_type} />
      <div className="min-w-0 flex-1">
        <Link
          href={`/documents/${document.id}`}
          // Stretches over the row, so the whole row is one large target.
          className="block truncate font-medium after:absolute after:inset-0"
        >
          {document.title}
        </Link>
        <p className="truncate text-[0.8125rem] text-muted">
          {document.status === "failed" ? (
            <span className="text-critical">{document.error_message}</span>
          ) : (
            document.filename
          )}
        </p>
      </div>
      <p className="hidden w-36 items-center gap-1.5 truncate text-sm text-muted md:flex">
        {document.collection.visibility === "restricted" && (
          <Lock className="size-3.5 shrink-0" aria-label="Restricted" />
        )}
        <span className="truncate">{document.collection.name}</span>
      </p>
      <p className="hidden w-16 text-right text-sm text-muted lg:block">
        {formatBytes(document.size_bytes)}
      </p>
      <p className="hidden w-24 text-right text-sm text-muted sm:block">
        {formatDate(document.created_at)}
      </p>
      <div className="flex w-auto justify-end sm:w-28">
        <StatusBadge status={document.status} />
      </div>
      <div className="relative z-10">
        <DocumentActions document={document} canEdit={canEdit} />
      </div>
    </li>
  );
}
