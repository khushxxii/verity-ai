"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import type { FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/input";
import { api, errorMessage } from "@/lib/api";

export function CreateOrganisation() {
  const router = useRouter();
  const client = useQueryClient();
  const create = useMutation({
    mutationFn: (name: string) => api.post("/organisations", { name }),
    onSuccess: () => {
      // Everything cached belongs to the previous organisation.
      client.clear();
      router.replace("/dashboard");
    },
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    create.mutate(String(new FormData(event.currentTarget).get("name")));
  }

  return (
    <>
      <h1 className="text-2xl font-semibold">Create your organisation</h1>
      <p className="mt-2 text-muted">
        Documents, conversations and members stay inside it. You will be its first admin.
      </p>
      <form onSubmit={submit} className="mt-7 space-y-4">
        <Field
          id="name"
          label="Organisation name"
          error={create.error ? errorMessage(create.error) : undefined}
        >
          <Input
            id="name"
            name="name"
            autoComplete="organization"
            maxLength={120}
            required
            autoFocus
          />
        </Field>
        <Button type="submit" size="large" className="w-full" loading={create.isPending}>
          Create organisation
        </Button>
      </form>
      <p className="mt-6 text-sm text-muted">
        Expecting to join an existing one? Open the invitation link your admin sent you.
      </p>
    </>
  );
}
