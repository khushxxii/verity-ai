import type { Metadata } from "next";

import { CollectionSettings } from "@/components/settings/collection-settings";

export const metadata: Metadata = { title: "Collections" };

export default function CollectionsPage() {
  return <CollectionSettings />;
}
