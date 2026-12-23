import Markdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";

import type { Source } from "@/lib/types";
import { cn } from "@/lib/utils";

interface AnswerTextProps {
  text: string;
  sources: Source[];
  selected?: Source | null;
  onSelect: (source: Source) => void;
}

/**
 * Renders an answer. "[2]" becomes a button only when source 2 exists, so a number that the
 * server has not confirmed is never clickable. Links, images and HTML are not rendered at all.
 */
export function AnswerText({ text, sources, selected, onSelect }: AnswerTextProps) {
  // Written as links to a private scheme, because Markdown would otherwise leave them as text.
  const linked = text.replace(/\s?\[(\d{1,3})\]/g, (whole, number: string) =>
    sources.some((source) => source.marker === Number(number))
      ? `[${number}](#source-${number})`
      : whole,
  );
  const components: Components = {
    a: ({ href, children }) => {
      const source = sources.find(({ marker }) => href === `#source-${marker}`);
      if (!source) return <>{children}</>;
      return (
        <button
          type="button"
          onClick={() => onSelect(source)}
          aria-label={`Source ${source.marker}: ${source.document_title}`}
          className={cn(
            "mx-0.5 inline-grid h-[1.15rem] min-w-[1.15rem] -translate-y-px place-items-center rounded bg-marker px-1 align-middle text-[0.6875rem] leading-none font-semibold text-ink hover:bg-marker-line",
            selected?.chunk_id === source.chunk_id && "ring-2 ring-accent",
          )}
        >
          {source.marker}
        </button>
      );
    },
  };
  return (
    <div className="answer">
      <Markdown
        remarkPlugins={[remarkGfm]}
        components={components}
        disallowedElements={["img"]}
        skipHtml
      >
        {linked}
      </Markdown>
    </div>
  );
}
