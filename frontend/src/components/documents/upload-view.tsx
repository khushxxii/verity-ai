"use client";

import { useQueryClient } from "@tanstack/react-query";
import { FileUp, X } from "lucide-react";
import Link from "next/link";
import { type DragEvent, useRef, useState } from "react";

import { Page } from "@/components/layout/page";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/feedback";
import { Field, Select } from "@/components/ui/input";
import { Panel } from "@/components/ui/panel";
import { ApiError, errorMessage } from "@/lib/api";
import { formatBytes } from "@/lib/format";
import { useCollections, useDocument, useMe } from "@/lib/queries";
import { ACCEPTED_EXTENSIONS, checkFile, uploadDocument } from "@/lib/upload";
import { cn } from "@/lib/utils";

import { StatusBadge } from "./status-badge";

interface Item {
  key: string;
  file: File;
  state: "waiting" | "sending" | "sent" | "refused";
  progress: number;
  documentId?: string;
  error?: string;
}

export function UploadView() {
  const me = useMe();
  const client = useQueryClient();
  const { data: collections, error, refetch } = useCollections();
  const writable = collections?.filter((collection) => collection.can_write) ?? [];
  const [chosen, setChosen] = useState("");
  const collectionId = chosen || writable[0]?.id || "";
  const [items, setItems] = useState<Item[]>([]);
  const [dragging, setDragging] = useState(false);
  const picker = useRef<HTMLInputElement>(null);

  function patch(key: string, change: Partial<Item>) {
    setItems((current) =>
      current.map((item) => (item.key === key ? { ...item, ...change } : item)),
    );
  }

  async function add(files: FileList | null) {
    if (!files?.length || !collectionId) return;
    const added = Array.from(files, (file): Item => {
      const problem = checkFile(file, me.max_upload_bytes);
      return {
        key: crypto.randomUUID(),
        file,
        progress: 0,
        state: problem ? "refused" : "waiting",
        error: problem ?? undefined,
      };
    });
    setItems((current) => [...added, ...current]);
    // One at a time: a slow connection finishes whole files instead of sharing itself out.
    for (const item of added.filter(({ state }) => state === "waiting")) {
      patch(item.key, { state: "sending" });
      try {
        const document = await uploadDocument(item.file, collectionId, (progress) =>
          patch(item.key, { progress }),
        );
        patch(item.key, { state: "sent", documentId: document.id });
      } catch (reason) {
        const existing =
          reason instanceof ApiError && reason.code === "duplicate_document"
            ? String(reason.details.document_id)
            : undefined;
        patch(item.key, {
          state: "refused",
          error: errorMessage(reason),
          documentId: existing,
        });
      }
    }
    for (const key of ["documents", "dashboard", "collections", "suggested-questions"]) {
      void client.invalidateQueries({ queryKey: [key] });
    }
  }

  function drop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    void add(event.dataTransfer.files);
  }

  if (error) return <ErrorState error={error} onRetry={() => void refetch()} />;
  if (collections && !writable.length) {
    return (
      <EmptyState title="You cannot upload documents">
        Your role is read-only. Ask an admin for editor access.
      </EmptyState>
    );
  }

  return (
    <Page
      title="Upload documents"
      description="Each file is read, split into passages and indexed in the background. You can leave this page while that happens."
      actions={
        <Button asChild variant="secondary">
          <Link href="/documents">Back to documents</Link>
        </Button>
      }
    >
      <div className="max-w-3xl space-y-6">
        <Field
          id="collection"
          label="Collection"
          hint="The collection decides who can read these documents."
        >
          {collections ? (
            <Select
              id="collection"
              value={collectionId}
              onChange={(event) => setChosen(event.target.value)}
              className="max-w-sm"
            >
              {writable.map((collection) => (
                <option key={collection.id} value={collection.id}>
                  {collection.name}
                  {collection.visibility === "restricted" ? " (restricted)" : ""}
                </option>
              ))}
            </Select>
          ) : (
            <Skeleton className="h-9 max-w-sm" />
          )}
        </Field>

        <div
          onDragOver={(event) => {
            event.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={drop}
          className={cn(
            "rounded-xl border-2 border-dashed border-line-strong bg-surface px-6 py-14 text-center transition-colors",
            dragging && "border-accent bg-accent-soft",
          )}
        >
          <FileUp className="mx-auto size-7 text-accent" aria-hidden />
          <p className="mt-3 font-medium">Drop files here</p>
          <p className="mt-1 text-sm text-muted">
            PDF, DOCX, TXT or Markdown, up to {formatBytes(me.max_upload_bytes)} each
          </p>
          <Button
            variant="secondary"
            className="mt-5"
            disabled={!collectionId}
            onClick={() => picker.current?.click()}
          >
            Choose files
          </Button>
          <input
            ref={picker}
            type="file"
            multiple
            accept={ACCEPTED_EXTENSIONS.join(",")}
            aria-label="Files to upload"
            className="sr-only"
            tabIndex={-1}
            onChange={(event) => {
              void add(event.target.files);
              event.target.value = "";
            }}
          />
        </div>

        {items.length > 0 && (
          <Panel title="This upload">
            <ul className="divide-y">
              {items.map((item) => (
                <UploadRow
                  key={item.key}
                  item={item}
                  onDismiss={() =>
                    setItems((current) => current.filter(({ key }) => key !== item.key))
                  }
                />
              ))}
            </ul>
          </Panel>
        )}
      </div>
    </Page>
  );
}

function UploadRow({ item, onDismiss }: { item: Item; onDismiss: () => void }) {
  const percent = Math.round(item.progress * 100);
  return (
    <li className="px-5 py-3.5">
      <div className="flex items-center gap-4">
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium">{item.file.name}</p>
          <p className="text-[0.8125rem] text-muted">{formatBytes(item.file.size)}</p>
        </div>
        {item.state === "waiting" && <span className="text-sm text-muted">Waiting</span>}
        {item.state === "sending" && <span className="text-sm text-muted">{percent}%</span>}
        {item.state === "sent" && item.documentId && <IndexingStatus id={item.documentId} />}
        {item.state === "refused" && (
          <Button variant="ghost" size="icon" aria-label="Dismiss" onClick={onDismiss}>
            <X />
          </Button>
        )}
      </div>
      {item.state === "sending" && (
        <div
          role="progressbar"
          aria-label={`Uploading ${item.file.name}`}
          aria-valuenow={percent}
          aria-valuemin={0}
          aria-valuemax={100}
          className="mt-2.5 h-1 overflow-hidden rounded-full bg-sunken"
        >
          <div className="h-full bg-accent transition-[width]" style={{ width: `${percent}%` }} />
        </div>
      )}
      {item.error && (
        <p role="alert" className="mt-1.5 text-sm text-critical">
          {item.error}{" "}
          {item.documentId && (
            <Link href={`/documents/${item.documentId}`} className="underline">
              Open it
            </Link>
          )}
        </p>
      )}
    </li>
  );
}

function IndexingStatus({ id }: { id: string }) {
  const { data: document } = useDocument(id);
  if (!document) return <Skeleton className="h-5 w-20" />;
  return (
    <div className="flex items-center gap-3">
      {document.status === "failed" && (
        <span className="hidden max-w-xs text-right text-[0.8125rem] text-critical sm:block">
          {document.error_message}
        </span>
      )}
      <StatusBadge status={document.status} />
      <Link href={`/documents/${id}`} className="text-sm text-accent hover:underline">
        Open
      </Link>
    </div>
  );
}
