"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  ChartColumn,
  Check,
  ChevronsUpDown,
  FileText,
  History,
  LayoutDashboard,
  LogOut,
  type LucideIcon,
  MessageSquareText,
  Plus,
  Settings,
  UserRound,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { toast } from "sonner";

import { Menu, MenuItem, MenuLabel, MenuSeparator } from "@/components/ui/menu";
import { api, errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useMe } from "@/lib/queries";
import { cn } from "@/lib/utils";

import { Logo } from "./logo";

const LINKS: { href: string; label: string; icon: LucideIcon; adminOnly?: boolean }[] = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/assistant", label: "Assistant", icon: MessageSquareText },
  { href: "/documents", label: "Documents", icon: FileText },
  { href: "/conversations", label: "Conversations", icon: History },
  { href: "/analytics", label: "Analytics", icon: ChartColumn, adminOnly: true },
];

export function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const me = useMe();
  const pathname = usePathname();
  const router = useRouter();
  const client = useQueryClient();

  const logout = useMutation({
    mutationFn: () => api.post("/auth/logout"),
    onSuccess: () => {
      // A full load drops every cached answer and document from memory.
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination
      window.location.assign("/login");
    },
    onError: (error) => toast.error(errorMessage(error)),
  });
  const switchTo = useMutation({
    mutationFn: (id: string) => api.post(`/organisations/${id}/switch`),
    onSuccess: async () => {
      router.push("/dashboard");
      await client.resetQueries();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const linkClass = (href: string) =>
    cn(
      "flex h-9 items-center gap-3 rounded-md px-3 text-sm transition-colors [&_svg]:size-4",
      pathname.startsWith(href)
        ? "bg-accent-soft font-medium text-accent-strong"
        : "text-muted hover:bg-sunken hover:text-ink",
    );

  return (
    <div className="flex h-full flex-col">
      <div className="px-5 pt-5 pb-4">
        <Logo />
      </div>
      <div className="px-3">
        <Menu
          align="start"
          trigger={
            <button
              type="button"
              className="flex w-full items-center justify-between gap-2 rounded-md border px-3 py-2 text-left hover:border-line-strong hover:bg-page"
            >
              <span className="truncate text-sm font-medium">{me.organisation?.name}</span>
              <ChevronsUpDown className="size-4 shrink-0 text-muted" aria-hidden />
              <span className="sr-only">Switch organisation</span>
            </button>
          }
        >
          <MenuLabel>Organisations</MenuLabel>
          {me.organisations.map(({ organisation }) => (
            <MenuItem
              key={organisation.id}
              onSelect={() => {
                if (organisation.id !== me.organisation?.id) switchTo.mutate(organisation.id);
              }}
            >
              <span className="flex-1 truncate">{organisation.name}</span>
              {organisation.id === me.organisation?.id && <Check aria-label="Current" />}
            </MenuItem>
          ))}
          <MenuSeparator />
          <MenuItem onSelect={() => router.push("/onboarding")}>
            <Plus /> New organisation
          </MenuItem>
        </Menu>
      </div>
      <nav aria-label="Main" className="mt-4 flex-1 space-y-0.5 px-3">
        {LINKS.filter((link) => !link.adminOnly || me.role === "admin").map(
          ({ href, label, icon: Icon }) => (
            <Link
              key={href}
              href={href}
              onClick={onNavigate}
              aria-current={pathname.startsWith(href) ? "page" : undefined}
              className={linkClass(href)}
            >
              <Icon aria-hidden />
              {label}
            </Link>
          ),
        )}
      </nav>
      {me.demo && (
        <p className="mx-3 mb-3 rounded-lg bg-sunken px-3 py-2.5 text-[0.8125rem] text-muted">
          <span className="font-medium text-ink">Demo workspace.</span> Do not upload anything
          confidential. Deleted by {formatDateTime(me.demo.expires_at)}.
        </p>
      )}
      <div className="space-y-0.5 border-t p-3">
        <Link
          href={me.role === "admin" ? "/settings" : "/settings/account"}
          onClick={onNavigate}
          aria-current={pathname.startsWith("/settings") ? "page" : undefined}
          className={linkClass("/settings")}
        >
          <Settings aria-hidden />
          Settings
        </Link>
        <Menu
          align="start"
          side="top"
          trigger={
            <button
              type="button"
              className="flex w-full items-center gap-3 rounded-md px-3 py-2 text-left hover:bg-sunken"
            >
              <span className="grid size-7 shrink-0 place-items-center rounded-full bg-accent text-xs font-semibold text-white">
                {me.user.name.slice(0, 1).toUpperCase()}
              </span>
              <span className="min-w-0">
                <span className="block truncate text-sm font-medium">{me.user.name}</span>
                <span className="block text-[0.8125rem] text-muted capitalize">{me.role}</span>
              </span>
            </button>
          }
        >
          <MenuLabel>{me.user.email}</MenuLabel>
          <MenuItem onSelect={() => router.push("/settings/account")}>
            <UserRound /> Account
          </MenuItem>
          <MenuItem onSelect={() => logout.mutate()}>
            <LogOut /> Sign out
          </MenuItem>
        </Menu>
      </div>
    </div>
  );
}
