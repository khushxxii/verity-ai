"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import { Notice, Skeleton } from "@/components/ui/feedback";
import { api, errorMessage } from "@/lib/api";
import { meQuery } from "@/lib/queries";
import type { InvitationPreview } from "@/lib/types";

import { LoginForm } from "./login-form";
import { RegisterForm } from "./register-form";

export function AcceptInvitation({ token }: { token: string }) {
  const router = useRouter();
  const client = useQueryClient();
  const invitation = useQuery({
    queryKey: ["invitation", token],
    queryFn: () => api.post<InvitationPreview>("/invitations/preview", { token }),
  });
  const me = useQuery({ ...meQuery, retry: false });
  const accept = useMutation({
    mutationFn: () => api.post("/invitations/accept", { token }),
    onSuccess: () => {
      client.clear();
      router.replace("/dashboard");
    },
  });

  if (invitation.isPending || me.isPending) return <Skeleton className="h-64" />;
  if (invitation.error) {
    return (
      <>
        <h1 className="text-2xl font-semibold">This invitation cannot be used</h1>
        <p className="mt-2 text-muted">{errorMessage(invitation.error)}</p>
        <p className="mt-2 text-muted">Ask the person who invited you for a new link.</p>
        <Button asChild variant="secondary" className="mt-6">
          <Link href="/login">Go to sign in</Link>
        </Button>
      </>
    );
  }

  const { organisation_name, email, role, has_account } = invitation.data;
  const heading = (
    <>
      <h1 className="text-2xl font-semibold">Join {organisation_name}</h1>
      <p className="mt-2 text-muted">
        {email} is invited as {role === "viewer" ? "a" : "an"} {role}.
      </p>
    </>
  );

  if (me.data) {
    return (
      <>
        {heading}
        {accept.error && (
          <Notice tone="critical" className="mt-5">
            <span role="alert">{errorMessage(accept.error)}</span>
          </Notice>
        )}
        <p className="mt-5 text-sm text-muted">You are signed in as {me.data.user.email}.</p>
        <Button
          size="large"
          className="mt-4 w-full"
          loading={accept.isPending}
          onClick={() => accept.mutate()}
        >
          Accept invitation
        </Button>
      </>
    );
  }
  return (
    <>
      {heading}
      {has_account ? (
        <div className="mt-7">
          <LoginForm next={`/invite/${token}`} email={email} />
        </div>
      ) : (
        <RegisterForm invitation={{ token, email }} />
      )}
    </>
  );
}
