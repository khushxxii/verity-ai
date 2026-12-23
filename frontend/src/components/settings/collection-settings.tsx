"use client";

import { Lock, Pencil, Plus, Trash2, UsersRound } from "lucide-react";
import Link from "next/link";
import { type FormEvent, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Dialog } from "@/components/ui/dialog";
import { ErrorState, SkeletonRows } from "@/components/ui/feedback";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { Panel } from "@/components/ui/panel";
import { api, errorMessage } from "@/lib/api";
import { plural } from "@/lib/format";
import { useAction, useCollections, useGrants, useMembers } from "@/lib/queries";
import type { AccessLevel, Collection, Visibility } from "@/lib/types";

const REFRESHES = ["collections", "documents", "document"];

export function CollectionSettings() {
  const { data: collections, error, refetch } = useCollections();
  const [editing, setEditing] = useState<Collection | "new" | null>(null);
  const [sharing, setSharing] = useState<Collection | null>(null);
  const [deleting, setDeleting] = useState<Collection | null>(null);
  const remove = useAction((id: string) => api.delete(`/collections/${id}`), REFRESHES);

  return (
    <Panel
      title="Collections"
      description="Each document is in one collection, and the collection decides who can read it."
      action={
        <Button size="small" onClick={() => setEditing("new")}>
          <Plus aria-hidden /> New collection
        </Button>
      }
    >
      {error ? (
        <ErrorState error={error} onRetry={() => void refetch()} />
      ) : !collections ? (
        <SkeletonRows />
      ) : (
        <ul aria-label="Collections" className="divide-y">
          {collections.map((collection) => {
            const restricted = collection.visibility === "restricted";
            const Icon = restricted ? Lock : UsersRound;
            return (
              <li key={collection.id} className="flex flex-wrap items-center gap-3 px-5 py-3.5">
                <Icon className="size-4 shrink-0 text-muted" aria-hidden />
                <div className="min-w-48 flex-1">
                  <p className="font-medium">{collection.name}</p>
                  <p className="text-sm text-muted">
                    {collection.description ||
                      (restricted ? "Only people you choose" : "Everyone in the organisation")}
                  </p>
                </div>
                <Link
                  href={`/documents?collection=${collection.id}`}
                  className="text-sm text-muted hover:text-ink hover:underline"
                >
                  {plural(collection.document_count, "document")}
                </Link>
                {restricted && (
                  <Button variant="secondary" size="small" onClick={() => setSharing(collection)}>
                    Manage access
                  </Button>
                )}
                <div className="flex">
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={`Edit ${collection.name}`}
                    onClick={() => setEditing(collection)}
                  >
                    <Pencil />
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={`Delete ${collection.name}`}
                    onClick={() => setDeleting(collection)}
                  >
                    <Trash2 />
                  </Button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
      {editing && (
        <CollectionForm
          collection={editing === "new" ? undefined : editing}
          onClose={() => setEditing(null)}
        />
      )}
      {sharing && <AccessDialog collection={sharing} onClose={() => setSharing(null)} />}
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={() => setDeleting(null)}
        title={`Delete “${deleting?.name}”?`}
        description="Only an empty collection can be deleted."
        action="Delete collection"
        onConfirm={async () => {
          if (deleting) await remove.mutateAsync(deleting.id);
          toast.success("Collection deleted");
        }}
      />
    </Panel>
  );
}

function CollectionForm({ collection, onClose }: { collection?: Collection; onClose: () => void }) {
  const save = useAction(
    (body: { name: string; description: string; visibility: Visibility }) =>
      collection
        ? api.patch(`/collections/${collection.id}`, body)
        : api.post("/collections", body),
    REFRESHES,
  );

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    save.mutate(
      {
        name: String(form.get("name")),
        description: String(form.get("description")),
        visibility: form.get("visibility") as Visibility,
      },
      { onSuccess: onClose },
    );
  }

  return (
    <Dialog open onOpenChange={onClose} title={collection ? "Edit collection" : "New collection"}>
      <form onSubmit={submit} className="space-y-4">
        <Field id="name" label="Name" error={save.error ? errorMessage(save.error) : undefined}>
          <Input id="name" name="name" defaultValue={collection?.name} maxLength={120} required />
        </Field>
        <Field id="description" label="Description (optional)">
          <Textarea
            id="description"
            name="description"
            rows={2}
            maxLength={500}
            defaultValue={collection?.description}
          />
        </Field>
        <Field id="visibility" label="Who can read it">
          <Select
            id="visibility"
            name="visibility"
            defaultValue={collection?.visibility ?? "organisation"}
          >
            <option value="organisation">Everyone in the organisation</option>
            <option value="restricted">Only admins and people I choose</option>
          </Select>
        </Field>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" loading={save.isPending}>
            Save
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function AccessDialog({ collection, onClose }: { collection: Collection; onClose: () => void }) {
  const members = useMembers();
  const grants = useGrants(collection.id);
  const change = useAction(
    ({ userId, access }: { userId: string; access: AccessLevel | "" }) => {
      const path = `/collections/${collection.id}/grants/${userId}`;
      return access ? api.put(path, { access }) : api.delete(path);
    },
    ["collections"],
  );
  const access = new Map(grants.data?.map((grant) => [grant.user_id, grant.access]));
  const people = members.data?.filter((member) => member.role !== "admin");
  const error = members.error ?? grants.error;

  return (
    <Dialog
      open
      onOpenChange={onClose}
      title={`Access to “${collection.name}”`}
      description="Admins can always read it. Changes apply at once, also to earlier answers."
    >
      {error ? (
        <ErrorState error={error} />
      ) : !people || !grants.data ? (
        <SkeletonRows rows={3} />
      ) : people.length === 0 ? (
        <p className="text-sm text-muted">Everyone in the organisation is an admin.</p>
      ) : (
        <ul className="divide-y border-y">
          {people.map(({ user, role }) => (
            <li key={user.id} className="flex items-center gap-3 py-2.5">
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium">{user.name}</p>
                <p className="text-[0.8125rem] text-muted capitalize">{role}</p>
              </div>
              <Select
                aria-label={`Access for ${user.name}`}
                value={access.get(user.id) ?? ""}
                disabled={change.isPending}
                onChange={(event) =>
                  change.mutate(
                    { userId: user.id, access: event.target.value as AccessLevel | "" },
                    { onError: (reason) => toast.error(errorMessage(reason)) },
                  )
                }
                className="w-auto"
              >
                <option value="">No access</option>
                <option value="read">Can read</option>
                {role === "editor" && <option value="write">Can read and edit</option>}
              </Select>
            </li>
          ))}
        </ul>
      )}
    </Dialog>
  );
}
