import { CircleAlert, LoaderCircle } from "lucide-react";

import { Button } from "@/components/ui/button";
import { formatDuration, formatNumber, plural } from "@/lib/format";
import type { Message, Source, Trace } from "@/lib/types";
import { cn } from "@/lib/utils";

import { AnswerText } from "./answer-text";
import type { PendingTurn } from "./use-ask";

/** Below this share of matching terms, a citation is shown as weak. Matches the backend. */
const WEAK_SUPPORT = 0.35;

export const isWeak = (source: Source) => source.support !== null && source.support < WEAK_SUPPORT;

export function QuestionMessage({ text }: { text: string }) {
  return (
    <h2 className="mt-10 text-xl leading-snug font-semibold wrap-anywhere whitespace-pre-line first:mt-0">
      {text}
    </h2>
  );
}

interface AnswerMessageProps {
  message: Message;
  selected: Source | null;
  onSelect: (source: Source) => void;
}

export function AnswerMessage({ message, selected, onSelect }: AnswerMessageProps) {
  if (message.status === "failed" || message.withheld) {
    return (
      <p className="mt-4 flex items-start gap-2.5 text-muted">
        <CircleAlert className="mt-1 size-4 shrink-0" aria-hidden />
        {message.content}
      </p>
    );
  }
  const cited = message.sources.filter((source) => source.cited);
  const others = message.sources.filter((source) => !source.cited);
  return (
    <article aria-label="Answer" className="mt-4">
      <AnswerText text={message.content} sources={cited} selected={selected} onSelect={onSelect} />
      {message.status === "unsupported" && (
        <p className="mt-4 flex items-start gap-2.5 text-sm text-warning">
          <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
          This answer cites no passage, so nothing here has been confirmed by your documents.
        </p>
      )}
      {cited.length > 0 && (
        <ul aria-label="Cited sources" className="mt-5 grid gap-2 sm:grid-cols-2">
          {cited.map((source) => (
            <SourceCard
              key={source.marker}
              source={source}
              selected={selected?.chunk_id === source.chunk_id && source.chunk_id !== null}
              onSelect={onSelect}
            />
          ))}
        </ul>
      )}
      {message.trace && <TraceDetails trace={message.trace} others={others} onSelect={onSelect} />}
    </article>
  );
}

function SourceCard({
  source,
  selected,
  onSelect,
}: {
  source: Source;
  selected: boolean;
  onSelect: (source: Source) => void;
}) {
  const excerpt = source.content?.slice(source.excerpt_start, source.excerpt_end);
  return (
    <li>
      <button
        type="button"
        onClick={() => onSelect(source)}
        aria-pressed={selected}
        className={cn(
          "h-full w-full rounded-lg border bg-surface p-3.5 text-left transition-colors hover:border-line-strong",
          selected && "border-accent hover:border-accent",
        )}
      >
        <span className="flex items-center gap-2 text-[0.8125rem]">
          <span className="grid h-[1.15rem] min-w-[1.15rem] place-items-center rounded bg-marker px-1 text-[0.6875rem] font-semibold">
            {source.marker}
          </span>
          <span className="truncate font-medium">{source.document_title}</span>
          {source.page_number && (
            <span className="ml-auto shrink-0 text-muted">Page {source.page_number}</span>
          )}
        </span>
        <span className="mt-2 line-clamp-2 font-source text-[0.9375rem] leading-snug text-muted">
          {excerpt ?? "This passage is no longer available."}
        </span>
        {isWeak(source) && (
          <span className="mt-2 block text-[0.8125rem] text-warning">
            Weak match. Check the passage.
          </span>
        )}
      </button>
    </li>
  );
}

function TraceDetails({
  trace,
  others,
  onSelect,
}: {
  trace: Trace;
  others: Source[];
  onSelect: (source: Source) => void;
}) {
  const method = {
    hybrid: "Meaning and exact words",
    semantic: "Meaning only",
    lexical: "Exact words only",
  }[trace.mode];
  const rows: [string, string][] = [
    ["Searched for", trace.searched_for],
    ["Search method", method ?? trace.mode],
    [
      "Passages",
      `${formatNumber(trace.passages)} used, chosen from ${formatNumber(trace.candidates)} candidates`,
    ],
    [
      "Time",
      `${formatDuration(trace.retrieval_ms)} searching, ${formatDuration(trace.generation_ms)} writing`,
    ],
    [
      "Written by",
      trace.provider === "extractive" ? "Quoted directly, no language model" : trace.model,
    ],
  ];
  if (trace.input_tokens > 0) {
    rows.push([
      "Tokens",
      `${formatNumber(trace.input_tokens)} in, ${formatNumber(trace.output_tokens)} out`,
    ]);
  }
  if (trace.removed_citations > 0) {
    rows.push([
      "Removed",
      `${plural(trace.removed_citations, "reference")} to passages that do not exist`,
    ]);
  }
  return (
    <details className="group mt-4 text-sm">
      <summary className="w-fit cursor-pointer text-muted hover:text-ink">
        How this answer was made
      </summary>
      <dl className="mt-3 space-y-1.5 border-l-2 pl-4">
        {rows.map(([label, value]) => (
          <div key={label} className="flex gap-3">
            <dt className="w-28 shrink-0 text-muted">{label}</dt>
            <dd className="min-w-0 wrap-anywhere">{value}</dd>
          </div>
        ))}
        {others.length > 0 && (
          <div className="flex gap-3">
            <dt className="w-28 shrink-0 text-muted">Read, not cited</dt>
            <dd>
              <ul className="space-y-1">
                {others.map((source) => (
                  <li key={source.marker}>
                    <button
                      type="button"
                      onClick={() => onSelect(source)}
                      className="text-left text-accent hover:underline"
                    >
                      {source.document_title}
                      {source.page_number ? `, page ${source.page_number}` : ""}
                      {source.heading ? `, ${source.heading.split(" > ").at(-1)}` : ""}
                    </button>
                  </li>
                ))}
              </ul>
            </dd>
          </div>
        )}
      </dl>
    </details>
  );
}

interface PendingAnswerProps {
  turn: PendingTurn;
  onSelect: (source: Source) => void;
  onRetry: () => void;
}

export function PendingAnswer({ turn, onSelect, onRetry }: PendingAnswerProps) {
  if (turn.error) {
    return (
      <div role="alert" className="mt-4 space-y-3">
        <p className="flex items-start gap-2.5">
          <CircleAlert className="mt-1 size-4 shrink-0 text-critical" aria-hidden />
          {turn.error}
        </p>
        <Button variant="secondary" size="small" onClick={onRetry}>
          Ask again
        </Button>
      </div>
    );
  }
  return (
    <div className="mt-4" aria-busy>
      {turn.text ? (
        <AnswerText text={turn.text} sources={turn.sources ?? []} onSelect={onSelect} />
      ) : (
        <p role="status" className="flex items-center gap-2.5 text-muted">
          <LoaderCircle className="size-4 animate-spin" aria-hidden />
          {turn.sources
            ? `Reading ${turn.sources.length} ${turn.sources.length === 1 ? "passage" : "passages"}`
            : "Searching your documents"}
        </p>
      )}
    </div>
  );
}
