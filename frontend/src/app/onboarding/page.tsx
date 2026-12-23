import type { Metadata } from "next";

import { AuthFrame } from "@/components/layout/auth-frame";
import { CreateOrganisation } from "@/components/layout/create-organisation";

export const metadata: Metadata = { title: "Create an organisation" };

export default function OnboardingPage() {
  return (
    <AuthFrame>
      <CreateOrganisation />
    </AuthFrame>
  );
}
