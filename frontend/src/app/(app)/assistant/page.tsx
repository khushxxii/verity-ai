import type { Metadata } from "next";

import { Chat } from "@/components/assistant/chat";

export const metadata: Metadata = { title: "Assistant" };

export default async function AssistantPage({ searchParams }: PageProps<"/assistant">) {
  const { q } = await searchParams;
  return <Chat initialQuestion={typeof q === "string" ? q : undefined} />;
}
