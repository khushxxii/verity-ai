import type { Metadata } from "next";

import { OrganisationSettings } from "@/components/settings/organisation-settings";

export const metadata: Metadata = { title: "Organisation" };

export default function OrganisationPage() {
  return <OrganisationSettings />;
}
