"use client";

import type { FormEvent } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/input";
import { Panel } from "@/components/ui/panel";
import { api, errorMessage } from "@/lib/api";
import { formatBytes } from "@/lib/format";
import { useAction, useMe } from "@/lib/queries";

export function OrganisationSettings() {
  const { organisation, assistant, max_upload_bytes } = useMe();
  const rename = useAction((name: string) => api.patch("/organisation", { name }), ["me"]);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    rename.mutate(String(new FormData(event.currentTarget).get("name")), {
      onSuccess: () => toast.success("Name saved"),
    });
  }

  return (
    <div className="max-w-2xl space-y-6">
      <Panel title="Name">
        <form onSubmit={submit} className="flex items-end gap-3 p-5">
          <div className="flex-1">
            <Field
              id="name"
              label="Organisation name"
              error={rename.error ? errorMessage(rename.error) : undefined}
            >
              <Input
                key={organisation?.id}
                id="name"
                name="name"
                defaultValue={organisation?.name}
                maxLength={120}
                required
              />
            </Field>
          </div>
          <Button type="submit" loading={rename.isPending}>
            Save
          </Button>
        </form>
      </Panel>
      <Panel title="Assistant" description="Set by the operator of this installation">
        <dl className="space-y-2 p-5 text-sm">
          {[
            [
              "Answers by",
              assistant.provider === "extractive"
                ? "Quotes from documents, no language model"
                : assistant.model,
            ],
            ["Status", assistant.ready ? "Ready" : "API key missing"],
            ["Largest file", formatBytes(max_upload_bytes)],
          ].map(([label, value]) => (
            <div key={label} className="flex gap-4">
              <dt className="w-28 text-muted">{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      </Panel>
    </div>
  );
}
