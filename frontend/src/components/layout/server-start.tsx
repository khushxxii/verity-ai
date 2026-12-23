"use client";

import { useEffect, useState } from "react";

import { ApiError } from "@/lib/api";

/**
 * For the first request of a page. A free host stops a server nobody uses, and starting it takes
 * about a minute, during which requests fail or hang.
 */
export const untilServerStarts = {
  retry: (failures: number, error: unknown) =>
    failures < 30 && !(error instanceof ApiError && error.status < 500),
  retryDelay: 3000,
};

/** Explains a long wait. Renders nothing for the first seconds, so a quick answer does not flash. */
export function ServerStarting() {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), 3000);
    return () => clearTimeout(timer);
  }, []);
  if (!slow) return null;
  return (
    <p role="status" className="max-w-sm text-sm text-muted">
      Starting the server. It sleeps when nobody uses it, and waking it takes about a minute. This
      page continues by itself.
    </p>
  );
}
