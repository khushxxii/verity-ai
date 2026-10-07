import type { Metadata } from "next";

import { DashboardView } from "@/components/layout/dashboard-view";

export const metadata: Metadata = { title: "Dashboard" };

export default function DashboardPage() {
  return <DashboardView />;
}
