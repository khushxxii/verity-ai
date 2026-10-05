"use client";

import { Download, Ellipsis, Pencil, RefreshCw, Trash2 } from "lucide-react";
import { type FormEvent, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input, Select } from "@/components/ui/input";
import { Menu, MenuItem, MenuSeparator } from "@/components/ui/menu";
import { api, documentFileUrl, errorMessage } from "@/lib/api";
import { useAction, useCollections } from "@/lib/queries";
import type { DocumentItem } from "@/lib/types";

const REFRESHES = ["documents", "document", "dashboard", "collections", "analytics"];

interface DocumentActionsProps {
  document: DocumentItem;
  canEdit: boolean;
  onDeleted?: () => void;
}

export function DocumentActions({ document, canEdit, onDeleted }: DocumentActionsProps) {
  const [open, setOpen] = useState<"edit" | "delete" | null>(null);
  const reindex = useAction(() => api.post(`/documents/${document.id}/reindex`), REFRESHES);
  const remove = useAction(() => api.delete(`/documents/${document.id}`), REFRESHES);

  return (
    <>
      <Menu
        trigger={
          <Button variant="ghost" size="icon" aria-label={`Actions for ${document.title}`}>
            <Ellipsis />
          </Button>
        }
      >
        <MenuItem asChild>
          <a href={documentFileUrl(document.id)} download>
            <Download /> Download original
          </a>
        </MenuItem>
        {canEdit && (
          <>
            <MenuItem onSelect={() => setOpen("edit")}>
              <Pencil /> Rename or move
            </MenuItem>
            <MenuItem
              onSelect={() =>
                reindex.mutate(undefined, {
                  onSuccess: () => toast.success("Re-indexing has started"),
                  onError: (error) => toast.error(errorMessage(error)),
                })
              }
            >
              <RefreshCw /> Re-index
            </MenuItem>
            <MenuSeparator />
            <MenuItem danger onSelect={() => setOpen("delete")}>
              <Trash2 /> Delete
            </MenuItem>
          </>
        )}
      </Menu>
      {open === "edit" && <EditDocument document={document} onClose={() => setOpen(null)} />}
      <ConfirmDialog
        open={open === "delete"}
        onOpenChange={(value) => setOpen(value ? "delete" : null)}
        title={`Delete “${document.title}”?`}
        description="The file and its index are removed for everyone. Earlier answers keep their text but lose this source."
        action="Delete document"
        onConfirm={async () => {
          await remove.mutateAsync(undefined);
          toast.success("Document deleted");
          onDeleted?.();
        }}
      />
    </>
  );
}

function EditDocument({ document, onClose }: { document: DocumentItem; onClose: () => void }) {
  const { data: collections = [] } = useCollections();
  const update = useAction(
    (body: { title: string; collection_id: string }) =>
      api.patch(`/documents/${document.id}`, body),
    REFRESHES,
  );

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    update.mutate(
      { title: String(form.get("title")), collection_id: String(form.get("collection")) },
      {
        onSuccess: () => {
          toast.success("Document updated");
          onClose();
        },
      },
    );
  }

  return (
    <Dialog open onOpenChange={onClose} title="Rename or move">
      <form onSubmit={submit} className="space-y-4">
        <Field id="title" label="Title">
          <Input id="title" name="title" defaultValue={document.title} maxLength={300} required />
        </Field>
        <Field
          id="collection"
          label="Collection"
          hint="The collection decides who can read the document."
          error={update.error ? errorMessage(update.error) : undefined}
        >
          <Select
            // The options arrive after the first render, so the default is applied again then.
            key={collections.length}
            id="collection"
            name="collection"
            defaultValue={document.collection.id}
          >
            {collections
              .filter((collection) => collection.can_write)
              .map((collection) => (
                <option key={collection.id} value={collection.id}>
                  {collection.name}
                </option>
              ))}
          </Select>
        </Field>
        <div className="flex justify-end gap-2 pt-2">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" loading={update.isPending}>
            Save
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
