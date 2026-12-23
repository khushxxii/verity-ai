"use client";

import { Copy, Trash2, UserPlus } from "lucide-react";
import { type FormEvent, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Dialog } from "@/components/ui/dialog";
import { ErrorState, SkeletonRows } from "@/components/ui/feedback";
import { Field, Input, Select } from "@/components/ui/input";
import { Panel } from "@/components/ui/panel";
import { api, errorMessage } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useAction, useInvitations, useMe, useMembers } from "@/lib/queries";
import type { Invitation, Member, Role } from "@/lib/types";

const ROLES: Record<Role, { label: string; description: string }> = {
  admin: { label: "Admin", description: "Manages members, access and every document" },
  editor: { label: "Editor", description: "Uploads and manages documents" },
  viewer: { label: "Viewer", description: "Reads documents and asks questions" },
};

export function MemberSettings() {
  const me = useMe();
  const { data: members, error, refetch } = useMembers();
  const { data: invitations } = useInvitations();
  const [inviting, setInviting] = useState(false);
  const [removing, setRemoving] = useState<Member | null>(null);
  const changeRole = useAction(
    ({ id, role }: { id: string; role: Role }) => api.patch(`/members/${id}`, { role }),
    ["members", "me"],
  );
  const remove = useAction((id: string) => api.delete(`/members/${id}`), ["members", "me"]);
  const revoke = useAction((id: string) => api.delete(`/invitations/${id}`), ["invitations"]);

  return (
    <div className="space-y-6">
      <Panel
        title="Members"
        description="A role sets what someone can do. Collections set what they can read."
        action={
          me.demo ? (
            <span className="text-sm text-muted">Invitations are off in the demo</span>
          ) : (
            <Button size="small" onClick={() => setInviting(true)}>
              <UserPlus aria-hidden /> Invite
            </Button>
          )
        }
      >
        {error ? (
          <ErrorState error={error} onRetry={() => void refetch()} />
        ) : !members ? (
          <SkeletonRows />
        ) : (
          <ul aria-label="Members" className="divide-y">
            {members.map((member) => (
              <li key={member.user.id} className="flex items-center gap-3 px-5 py-3">
                <div className="min-w-0 flex-1">
                  <p className="font-medium">
                    {member.user.name}
                    {member.user.id === me.user.id && (
                      <span className="font-normal text-muted"> (you)</span>
                    )}
                  </p>
                  <p className="truncate text-sm text-muted">{member.user.email}</p>
                </div>
                <span className="hidden text-sm text-muted md:block">
                  Joined {formatDate(member.joined_at)}
                </span>
                <Select
                  aria-label={`Role of ${member.user.name}`}
                  value={member.role}
                  disabled={changeRole.isPending}
                  onChange={(event) =>
                    changeRole.mutate(
                      { id: member.user.id, role: event.target.value as Role },
                      {
                        onSuccess: () => toast.success("Role changed"),
                        onError: (reason) => toast.error(errorMessage(reason)),
                      },
                    )
                  }
                  className="w-auto"
                >
                  {Object.entries(ROLES).map(([role, { label }]) => (
                    <option key={role} value={role}>
                      {label}
                    </option>
                  ))}
                </Select>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={`Remove ${member.user.name}`}
                  onClick={() => setRemoving(member)}
                >
                  <Trash2 />
                </Button>
              </li>
            ))}
          </ul>
        )}
      </Panel>

      {invitations && invitations.length > 0 && (
        <Panel title="Open invitations">
          <ul className="divide-y">
            {invitations.map((invitation) => (
              <li key={invitation.id} className="flex items-center gap-3 px-5 py-3">
                <div className="min-w-0 flex-1">
                  <p className="truncate">{invitation.email}</p>
                  <p className="text-sm text-muted">
                    {ROLES[invitation.role].label}, valid until {formatDate(invitation.expires_at)}
                  </p>
                </div>
                <Button
                  variant="secondary"
                  size="small"
                  onClick={() =>
                    revoke.mutate(invitation.id, {
                      onSuccess: () => toast.success("Invitation withdrawn"),
                      onError: (reason) => toast.error(errorMessage(reason)),
                    })
                  }
                >
                  Withdraw
                </Button>
              </li>
            ))}
          </ul>
        </Panel>
      )}

      {inviting && <InviteDialog onClose={() => setInviting(false)} />}
      <ConfirmDialog
        open={removing !== null}
        onOpenChange={() => setRemoving(null)}
        title={`Remove ${removing?.user.name}?`}
        description="They lose access at once. Documents they uploaded stay."
        action="Remove member"
        onConfirm={async () => {
          if (removing) await remove.mutateAsync(removing.user.id);
          toast.success("Member removed");
        }}
      />
    </div>
  );
}

function InviteDialog({ onClose }: { onClose: () => void }) {
  const invite = useAction(
    (body: { email: string; role: string }) =>
      api.post<Invitation & { link: string }>("/invitations", body),
    ["invitations"],
  );

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    invite.mutate({ email: String(form.get("email")), role: String(form.get("role")) });
  }

  if (invite.data) {
    const { link, email, expires_at } = invite.data;
    return (
      <Dialog
        open
        onOpenChange={onClose}
        title="Send this link"
        description={`Only ${email} can use it, once, until ${formatDate(expires_at)}. Verity does not send emails, and the link is not shown again.`}
      >
        <div className="flex gap-2">
          <Input
            readOnly
            value={link}
            aria-label="Invitation link"
            onFocus={(event) => event.target.select()}
          />
          <Button
            onClick={() =>
              navigator.clipboard.writeText(link).then(
                () => toast.success("Link copied"),
                () => toast.error("Copying failed. Select the link and copy it yourself."),
              )
            }
          >
            <Copy aria-hidden /> Copy
          </Button>
        </div>
      </Dialog>
    );
  }
  return (
    <Dialog open onOpenChange={onClose} title="Invite someone">
      <form onSubmit={submit} className="space-y-4">
        <Field
          id="email"
          label="Email"
          error={invite.error ? errorMessage(invite.error) : undefined}
        >
          <Input id="email" name="email" type="email" required />
        </Field>
        <fieldset>
          <legend className="mb-2 text-sm font-medium">Role</legend>
          <div className="space-y-2">
            {Object.entries(ROLES).map(([role, { label, description }]) => (
              <label
                key={role}
                className="flex cursor-pointer items-start gap-3 rounded-lg border p-3 has-checked:border-accent has-checked:bg-accent-soft"
              >
                <input
                  type="radio"
                  name="role"
                  value={role}
                  defaultChecked={role === "viewer"}
                  className="mt-1 accent-accent"
                />
                <span>
                  <span className="block text-sm font-medium">{label}</span>
                  <span className="block text-sm text-muted">{description}</span>
                </span>
              </label>
            ))}
          </div>
        </fieldset>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" loading={invite.isPending}>
            Create invitation
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
