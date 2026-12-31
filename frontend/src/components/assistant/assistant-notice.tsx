"use client";

import { Notice } from "@/components/ui/feedback";
import { useMe } from "@/lib/queries";

/** Says plainly when answers do not come from a language model, or cannot come at all. */
export function AssistantNotice({ className }: { className?: string }) {
  const { assistant, role } = useMe();
  if (!assistant.ready) {
    return (
      <Notice tone="warning" className={className}>
        <strong className="font-semibold">The assistant is not set up yet.</strong>{" "}
        {role === "admin"
          ? `Set ${assistant.provider === "groq" ? "GROQ_API_KEY" : "OPENAI_API_KEY"} for the backend and restart it. Uploading and searching already work.`
          : "Ask your administrator to finish the setup."}
      </Notice>
    );
  }
  if (assistant.provider === "extractive") {
    return (
      <Notice className={className}>
        <strong className="font-semibold">Quote mode.</strong> No language model is connected, so
        answers are sentences quoted from your documents.
      </Notice>
    );
  }
  return null;
}
