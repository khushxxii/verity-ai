import type { Metadata } from "next";

import { AuthFrame } from "@/components/layout/auth-frame";
import { AcceptInvitation } from "@/components/layout/accept-invitation";

export const metadata: Metadata = { title: "Invitation" };

export default async function InvitePage({ params }: PageProps<"/invite/[token]">) {
  const { token } = await params;
  return (
    <AuthFrame>
      <AcceptInvitation token={token} />
    </AuthFrame>
  );
}
