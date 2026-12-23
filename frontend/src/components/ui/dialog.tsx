"use client";

import { X } from "lucide-react";
import { Dialog as Primitive } from "radix-ui";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

interface DialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: ReactNode;
  children: ReactNode;
  /** `side` slides in from the edge, for navigation and sources on small screens. */
  placement?: "center" | "left" | "right";
  className?: string;
}

const placements = {
  center:
    "top-1/2 left-1/2 max-h-[calc(100dvh-2rem)] w-[calc(100vw-2rem)] max-w-lg -translate-x-1/2 -translate-y-1/2 rounded-xl p-6",
  left: "inset-y-0 left-0 w-72 p-0",
  right: "inset-y-0 right-0 w-full max-w-md p-0",
};

export function Dialog({
  open,
  onOpenChange,
  title,
  description,
  children,
  placement = "center",
  className,
}: DialogProps) {
  const side = placement !== "center";
  return (
    <Primitive.Root open={open} onOpenChange={onOpenChange}>
      <Primitive.Portal>
        <Primitive.Overlay className="fixed inset-0 z-40 bg-ink/35 transition-opacity duration-200 starting:opacity-0" />
        <Primitive.Content
          {...(description ? {} : { "aria-describedby": undefined })}
          className={cn(
            "fixed z-50 overflow-y-auto bg-surface shadow-overlay transition duration-200 starting:opacity-0",
            placements[placement],
            className,
          )}
        >
          <Primitive.Title className={side ? "sr-only" : "pr-8 text-lg font-semibold"}>
            {title}
          </Primitive.Title>
          {description && (
            <Primitive.Description className="mt-1.5 text-sm text-muted">
              {description}
            </Primitive.Description>
          )}
          <div className={side ? "h-full" : "mt-5"}>{children}</div>
          {!side && (
            <Primitive.Close
              aria-label="Close"
              className="absolute top-5 right-5 rounded p-1 text-muted hover:bg-sunken hover:text-ink"
            >
              <X className="size-4" />
            </Primitive.Close>
          )}
        </Primitive.Content>
      </Primitive.Portal>
    </Primitive.Root>
  );
}
