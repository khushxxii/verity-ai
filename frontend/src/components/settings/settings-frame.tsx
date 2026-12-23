"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

import { Page } from "@/components/layout/page";
import { EmptyState } from "@/components/ui/feedback";
import { useMe } from "@/lib/queries";
import { cn } from "@/lib/utils";

const TABS = [
  { href: "/settings", label: "Organisation", adminOnly: true },
  { href: "/settings/members", label: "Members", adminOnly: true },
  { href: "/settings/collections", label: "Collections and access", adminOnly: true },
  { href: "/settings/account", label: "Your account", adminOnly: false },
];

export function SettingsFrame({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { role } = useMe();
  const tabs = TABS.filter((tab) => !tab.adminOnly || role === "admin");
  const allowed = tabs.some((tab) => tab.href === pathname);
  return (
    <Page title="Settings">
      <nav aria-label="Settings" className="mb-7 flex gap-6 overflow-x-auto border-b">
        {tabs.map(({ href, label }) => (
          <Link
            key={href}
            href={href}
            aria-current={href === pathname ? "page" : undefined}
            className={cn(
              "-mb-px border-b-2 border-transparent pb-2.5 text-sm whitespace-nowrap text-muted hover:text-ink",
              href === pathname && "border-accent font-medium text-ink",
            )}
          >
            {label}
          </Link>
        ))}
      </nav>
      {allowed ? (
        children
      ) : (
        <EmptyState title="Only admins can change this">
          Ask an admin of your organisation.
        </EmptyState>
      )}
    </Page>
  );
}
