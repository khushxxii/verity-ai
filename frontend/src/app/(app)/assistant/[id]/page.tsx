import type { Metadata } from "next";

import { Chat } from "@/components/assistant/chat";

export const metadata: Metadata = { title: "Assistant" };

export default async function ConversationPage({ params }: PageProps<"/assistant/[id]">) {
  const { id } = await params;
  return <Chat key={id} conversationId={id} />;
}
