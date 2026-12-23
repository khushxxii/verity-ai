import { Check, CircleDashed, LoaderCircle, TriangleAlert } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import type { DocumentStatus } from "@/lib/types";

export const STATUS_LABELS: Record<DocumentStatus, string> = {
  uploaded: "Uploaded",
  processing: "Processing",
  indexed: "Indexed",
  failed: "Failed",
};

export function StatusBadge({ status }: { status: DocumentStatus }) {
  const label = STATUS_LABELS[status];
  switch (status) {
    case "uploaded":
      return (
        <Badge>
          <CircleDashed aria-hidden /> {label}
        </Badge>
      );
    case "processing":
      return (
        <Badge tone="warning">
          <LoaderCircle className="animate-spin" aria-hidden /> {label}
        </Badge>
      );
    case "indexed":
      return (
        <Badge tone="good">
          <Check aria-hidden /> {label}
        </Badge>
      );
    case "failed":
      return (
        <Badge tone="critical">
          <TriangleAlert aria-hidden /> {label}
        </Badge>
      );
  }
}
