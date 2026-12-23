"use client";

import type { FormEvent } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/input";
import { Panel } from "@/components/ui/panel";
import { ApiError, api, errorMessage } from "@/lib/api";
import { useAction, useMe } from "@/lib/queries";

export function AccountSettings() {
  const { user, demo } = useMe();
  const change = useAction(
    (body: { current_password: string; new_password: string }) => api.post("/auth/password", body),
    [],
  );
  const wrongPassword = change.error instanceof ApiError && change.error.code === "bad_password";

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const element = event.currentTarget;
    const form = new FormData(element);
    change.mutate(
      {
        current_password: String(form.get("current")),
        new_password: String(form.get("new")),
      },
      {
        onSuccess: () => {
          element.reset();
          toast.success("Password changed. Other devices have been signed out.");
        },
      },
    );
  }

  return (
    <div className="max-w-2xl space-y-6">
      <Panel title="Profile">
        <dl className="space-y-2 p-5 text-sm">
          <div className="flex gap-4">
            <dt className="w-16 text-muted">Name</dt>
            <dd>{user.name}</dd>
          </div>
          <div className="flex gap-4">
            <dt className="w-16 text-muted">Email</dt>
            <dd>{user.email}</dd>
          </div>
        </dl>
      </Panel>
      {!demo && (
        <Panel title="Password" description="Changing it signs you out on every other device">
          <form onSubmit={submit} className="max-w-sm space-y-4 p-5">
            <Field
              id="current"
              label="Current password"
              error={wrongPassword ? errorMessage(change.error) : undefined}
            >
              <Input
                id="current"
                name="current"
                type="password"
                autoComplete="current-password"
                required
              />
            </Field>
            <Field
              id="new"
              label="New password"
              hint="At least 12 characters"
              error={change.error && !wrongPassword ? errorMessage(change.error) : undefined}
            >
              <Input
                id="new"
                name="new"
                type="password"
                autoComplete="new-password"
                minLength={12}
                maxLength={200}
                required
              />
            </Field>
            <Button type="submit" loading={change.isPending}>
              Change password
            </Button>
          </form>
        </Panel>
      )}
    </div>
  );
}
