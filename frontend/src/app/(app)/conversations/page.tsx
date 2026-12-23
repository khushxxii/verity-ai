import type { Metadata } from "next";

import { ConversationHistory } from "@/components/assistant/conversation-history";

export const metadata: Metadata = { title: "Conversations" };

export default function ConversationsPage() {
  return <ConversationHistory />;
}
