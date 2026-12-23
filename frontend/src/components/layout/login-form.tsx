"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import type { FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/feedback";
import { Field, Input } from "@/components/ui/input";
import { api, errorMessage } from "@/lib/api";
import { safePath } from "@/lib/navigation";

interface LoginFormProps {
  next?: string;
  email?: string;
  registration?: boolean;
}

export function LoginForm({ next, email, registration = true }: LoginFormProps) {
  const router = useRouter();
  const client = useQueryClient();
  const login = useMutation({
    mutationFn: (body: { email: string; password: string }) => api.post("/auth/login", body),
    onSuccess: () => {
      client.clear();
      router.replace(safePath(next));
    },
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    login.mutate({ email: String(form.get("email")), password: String(form.get("password")) });
  }

  return (
    <>
      <h1 className="text-2xl font-semibold">Sign in</h1>
      <form onSubmit={submit} className="mt-7 space-y-4">
        {login.error && (
          <Notice tone="critical">
            <span role="alert">{errorMessage(login.error)}</span>
          </Notice>
        )}
        <Field id="email" label="Work email">
          <Input
            id="email"
            name="email"
            type="email"
            autoComplete="email"
            defaultValue={email}
            required
            autoFocus={!email}
          />
        </Field>
        <Field id="password" label="Password">
          <Input
            id="password"
            name="password"
            type="password"
            autoComplete="current-password"
            required
            autoFocus={Boolean(email)}
          />
        </Field>
        <Button type="submit" size="large" className="w-full" loading={login.isPending}>
          Sign in
        </Button>
      </form>
      {registration && (
        <p className="mt-6 text-sm text-muted">
          New to Verity?{" "}
          <Link href="/register" className="font-medium text-accent hover:underline">
            Create an account
          </Link>
        </p>
      )}
    </>
  );
}
