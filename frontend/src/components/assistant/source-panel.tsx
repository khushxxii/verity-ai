import { ArrowUpRight, ExternalLink, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef } from "react";

import { Button } from "@/components/ui/button";
import { documentFileUrl } from "@/lib/api";
import type { Source } from "@/lib/types";

import { isWeak } from "./messages";

export function SourcePanel({ source, onClose }: { source: Source; onClose: () => void }) {
  const mark = useRef<HTMLElement>(null);
  const key = `${source.chunk_id}:${source.excerpt_start}`;
  useEffect(() => {
    mark.current?.scrollIntoView({ block: "nearest" });
  }, [key]);

  const { content, excerpt_start: start, excerpt_end: end } = source;
  const heading = source.heading?.split(" > ").at(-1);
  return (
    <div className="flex h-full flex-col">
      <header className="flex items-start gap-3 border-b p-5">
        <div className="min-w-0 flex-1">
          <h2 className="font-semibold wrap-anywhere">{source.document_title}</h2>
          <p className="mt-0.5 text-sm text-muted">
            {[source.page_number && `Page ${source.page_number}`, heading]
              .filter(Boolean)
              .join(", ") || "Passage"}
          </p>
        </div>
        <Button variant="ghost" size="icon" aria-label="Close source" onClick={onClose}>
          <X />
        </Button>
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto p-5">
        {content ? (
          <>
            <blockquote className="font-source text-[1.0625rem] leading-relaxed wrap-anywhere whitespace-pre-line">
              {content.slice(0, start)}
              {end > start && (
                <mark ref={mark} className="marker">
                  {content.slice(start, end)}
                </mark>
              )}
              {content.slice(end)}
            </blockquote>
            <p className="mt-5 text-sm text-muted">
              {source.cited
                ? isWeak(source)
                  ? "Few of the answer’s words appear in this passage. Check that it really says so."
                  : "The marked part matches the statement that cites it."
                : "The assistant read this passage but did not cite it."}
            </p>
          </>
        ) : (
          <p className="text-muted">
            This passage is no longer available. The document was deleted or indexed again.
          </p>
        )}
      </div>
      {source.document_id && (
        <footer className="flex gap-2 border-t p-4">
          <Button asChild className="flex-1">
            <Link
              href={`/documents/${source.document_id}${source.chunk_id ? `?passage=${source.chunk_id}` : ""}`}
            >
              Show in document <ArrowUpRight aria-hidden />
            </Link>
          </Button>
          <Button asChild variant="secondary">
            <a
              href={documentFileUrl(source.document_id, { inline: true, page: source.page_number })}
              target="_blank"
              rel="noreferrer"
            >
              Original <ExternalLink aria-hidden />
            </a>
          </Button>
        </footer>
      )}
    </div>
  );
}
