import type { ReactNode } from "react";

import { AssistantFrame } from "@/components/assistant/assistant-frame";

export default function AssistantLayout({ children }: { children: ReactNode }) {
  return <AssistantFrame>{children}</AssistantFrame>;
}
