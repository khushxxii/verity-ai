import type { Metadata } from "next";

import { DocumentLibrary } from "@/components/documents/document-library";

export const metadata: Metadata = { title: "Documents" };

export default async function DocumentsPage({ searchParams }: PageProps<"/documents">) {
  const { status, collection } = await searchParams;
  return (
    <DocumentLibrary
      initialStatus={typeof status === "string" ? status : ""}
      initialCollection={typeof collection === "string" ? collection : ""}
    />
  );
}
