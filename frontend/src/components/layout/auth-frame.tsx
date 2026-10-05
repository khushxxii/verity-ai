import type { ReactNode } from "react";

import { Logo } from "./logo";

/** Sign-in pages. The right side shows what the product does: a claim tied to its source. */
export function AuthFrame({ children }: { children: ReactNode }) {
  return (
    <div className="grid min-h-dvh lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      <main className="flex flex-col px-6 py-8 sm:px-12">
        <Logo />
        <div className="mx-auto my-auto w-full max-w-sm py-12">{children}</div>
      </main>
      <aside className="hidden flex-col justify-center border-l bg-accent-strong px-14 text-white lg:flex xl:px-20">
        <h2 className="max-w-md text-3xl leading-tight font-semibold">
          Your organisation’s knowledge, intelligently connected.
        </h2>
        <figure className="mt-10 max-w-lg rounded-xl bg-surface p-6 text-ink shadow-overlay">
          <p>
            You can carry over up to five days, and they must be taken by 31 March.{" "}
            <span className="rounded bg-marker px-1.5 py-0.5 text-xs font-semibold">1</span>
          </p>
          <blockquote className="mt-5 border-t pt-4 font-source text-[1.0625rem] leading-relaxed">
            <span className="marker">
              Up to 5 unused days can be moved into the next leave year. Moved days must be taken by
              31 March,
            </span>{" "}
            after which they are lost.
          </blockquote>
          <figcaption className="mt-3 text-sm text-muted">
            Example: an answer with the passage it came from
          </figcaption>
        </figure>
      </aside>
    </div>
  );
}
