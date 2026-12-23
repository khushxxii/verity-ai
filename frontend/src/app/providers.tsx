"use client";

import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import { Toaster } from "sonner";

import { ApiError } from "@/lib/api";

const PUBLIC_PATHS = ["/login", "/register", "/invite"];

/** A session can end while a page is open. Any request may be the first to notice. */
function handleError(error: unknown) {
  if (!(error instanceof ApiError) || error.status !== 401) return;
  const { pathname } = window.location;
  if (PUBLIC_PATHS.some((path) => pathname.startsWith(path))) return;
  // A full load is wanted here: it drops the old session's data from memory.
  // eslint-disable-next-line @next/next/no-location-assign-relative-destination
  window.location.assign(`/login?next=${encodeURIComponent(pathname)}`);
}

function createClient() {
  return new QueryClient({
    queryCache: new QueryCache({ onError: handleError }),
    mutationCache: new MutationCache({ onError: handleError }),
    defaultOptions: {
      queries: {
        staleTime: 5000,
        // Only a network fault or a server error can be cured by trying again.
        retry: (failures, error) =>
          failures < 2 && !(error instanceof ApiError && error.status < 500),
      },
    },
  });
}

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(createClient);
  return (
    <QueryClientProvider client={client}>
      {children}
      <Toaster position="bottom-right" toastOptions={{ className: "font-sans" }} />
    </QueryClientProvider>
  );
}
