import type { Metadata } from "next";

import { UploadView } from "@/components/documents/upload-view";

export const metadata: Metadata = { title: "Upload documents" };

export default function UploadPage() {
  return <UploadView />;
}
