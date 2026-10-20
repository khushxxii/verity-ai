"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import { Notice, Skeleton } from "@/components/ui/feedback";
import { api, errorMessage } from "@/lib/api";
import type { AuthOptions } from "@/lib/types";

import { LoginForm } from "./login-form";
import { ServerStarting, untilServerStarts } from "./server-start";

/** The sign-in form, or one button on an installation that is a public demo. */
export function SignIn({ next }: { next?: string }) {
  const options = useQuery({
    queryKey: ["auth-options"],
    queryFn: () => api.get<AuthOptions>("/auth/options"),
    ...untilServerStarts,
  });
  if (options.isPending) {
    return (
      <div className="space-y-5">
        <Skeleton className="h-48" />
        <ServerStarting />
      </div>
    );
  }
  if (options.data?.demo) return <StartDemo />;
  return <LoginForm next={next} registration={options.data?.registration} />;
}

function StartDemo() {
  const router = useRouter();
  const client = useQueryClient();
  const start = useMutation({
    mutationFn: () => api.post("/auth/demo"),
    onSuccess: () => {
      client.clear();
      router.replace("/dashboard");
    },
  });
  return (
    <>
      <h1 className="text-2xl font-semibold">Try Verity</h1>
      <p className="mt-3 text-muted">
        You get your own workspace with the documents of a fictional company. Ask about them, check
        the sources behind each answer, or add a document of your own. No account needed.
      </p>
      {start.error && (
        <Notice tone="critical" className="mt-5">
          <span role="alert">{errorMessage(start.error)}</span>
        </Notice>
      )}
      <Button
        size="large"
        className="mt-6 w-full"
        loading={start.isPending}
        onClick={() => start.mutate()}
      >
        Open the demo
      </Button>
      <p className="mt-6 text-sm text-muted">
        Nobody else can see your workspace, and it is deleted within a day. Passages that match your
        questions are sent to an outside AI provider to write the answer, so do not upload anything
        confidential.
      </p>
    </>
  );
}
