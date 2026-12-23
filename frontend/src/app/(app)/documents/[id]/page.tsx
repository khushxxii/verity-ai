import type { Metadata } from "next";

import { DocumentView } from "@/components/documents/document-view";

export const metadata: Metadata = { title: "Document" };

export default async function DocumentPage({ params, searchParams }: PageProps<"/documents/[id]">) {
  const { id } = await params;
  const { passage } = await searchParams;
  return <DocumentView id={id} passageId={typeof passage === "string" ? passage : undefined} />;
}
