import type { FileType } from "@/lib/types";
import { cn } from "@/lib/utils";

const STYLES: Record<FileType, string> = {
  pdf: "bg-critical-soft text-critical",
  docx: "bg-[#e6eefb] text-[#1f4f9c]",
  md: "bg-accent-soft text-accent-strong",
  txt: "bg-sunken text-muted",
};

export function FileIcon({ type, className }: { type: FileType; className?: string }) {
  return (
    <span
      className={cn(
        "grid h-9 w-10 shrink-0 place-items-center rounded-md text-[0.6875rem] font-semibold uppercase",
        STYLES[type],
        className,
      )}
    >
      {type}
    </span>
  );
}
