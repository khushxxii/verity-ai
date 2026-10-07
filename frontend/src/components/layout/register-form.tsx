"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import type { FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/feedback";
import { Field, Input } from "@/components/ui/input";
import { ApiError, api, errorMessage } from "@/lib/api";

interface RegisterFormProps {
  /** Set when the person arrives through an invitation, which fixes the email address. */
  invitation?: { token: string; email: string };
}

export function RegisterForm({ invitation }: RegisterFormProps) {
  const router = useRouter();
  const client = useQueryClient();
  const register = useMutation({
    mutationFn: (body: Record<string, string>) => api.post("/auth/register", body),
    onSuccess: () => {
      client.clear();
      router.replace(invitation ? "/dashboard" : "/onboarding");
    },
  });
  const fields = register.error instanceof ApiError ? register.error.fields : {};
  const showSummary = register.error && Object.keys(fields).length === 0;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    register.mutate({
      name: String(form.get("name")),
      email: invitation?.email ?? String(form.get("email")),
      password: String(form.get("password")),
      ...(invitation && { invitation_token: invitation.token }),
    });
  }

  return (
    <>
      {!invitation && <h1 className="text-2xl font-semibold">Create an account</h1>}
      <form onSubmit={submit} className="mt-7 space-y-4">
        {showSummary && (
          <Notice tone="critical">
            <span role="alert">{errorMessage(register.error)}</span>
          </Notice>
        )}
        <Field id="name" label="Full name" error={fields.name}>
          <Input id="name" name="name" autoComplete="name" maxLength={120} required autoFocus />
        </Field>
        <Field id="email" label="Work email" error={fields.email}>
          <Input
            id="email"
            name="email"
            type="email"
            autoComplete="email"
            defaultValue={invitation?.email}
            disabled={Boolean(invitation)}
            required
          />
        </Field>
        <Field
          id="password"
          label="Password"
          hint="At least 12 characters. A few unrelated words work well."
          error={fields.password}
        >
          <Input
            id="password"
            name="password"
            type="password"
            autoComplete="new-password"
            minLength={12}
            maxLength={200}
            aria-describedby="password-message"
            required
          />
        </Field>
        <Button type="submit" size="large" className="w-full" loading={register.isPending}>
          Create account
        </Button>
      </form>
      {!invitation && (
        <p className="mt-6 text-sm text-muted">
          Already have an account?{" "}
          <Link href="/login" className="font-medium text-accent hover:underline">
            Sign in
          </Link>
        </p>
      )}
    </>
  );
}
