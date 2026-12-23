"use client";

import { useQuery } from "@tanstack/react-query";
import { Menu as MenuIcon } from "lucide-react";
import { useRouter } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { ErrorState } from "@/components/ui/feedback";
import { ApiError } from "@/lib/api";
import { meQuery } from "@/lib/queries";

import { Logo } from "./logo";
import { ServerStarting, untilServerStarts } from "./server-start";
import { Sidebar } from "./sidebar";

/**
 * Frame of the signed-in area. It decides what to show, not what is allowed: the API checks
 * every request by itself.
 */
export function AppShell({ children }: { children: ReactNode }) {
  const router = useRouter();
  const { data: me, error, refetch } = useQuery({ ...meQuery, ...untilServerStarts });
  const [menuOpen, setMenuOpen] = useState(false);
  const needsOrganisation = me !== undefined && me.organisation === null;

  useEffect(() => {
    if (needsOrganisation) router.replace("/onboarding");
  }, [needsOrganisation, router]);

  if (error && !(error instanceof ApiError && error.status === 401)) {
    return <ErrorState error={error} onRetry={() => void refetch()} />;
  }
  if (!me || needsOrganisation) {
    return (
      <div className="grid min-h-dvh place-content-center justify-items-center gap-6 px-6 text-center">
        <span role="status">
          <Logo className="animate-pulse" />
          <span className="sr-only">Loading</span>
        </span>
        <ServerStarting />
      </div>
    );
  }
  return (
    <div className="min-h-dvh lg:pl-60">
      <a
        href="#content"
        className="sr-only z-50 rounded-md bg-surface px-3 py-2 focus:not-sr-only focus:fixed focus:top-3 focus:left-3"
      >
        Skip to content
      </a>
      <aside className="fixed inset-y-0 left-0 hidden w-60 border-r bg-surface lg:block">
        <Sidebar />
      </aside>
      <header className="sticky top-0 z-30 flex h-14 items-center gap-2 border-b bg-surface px-3 lg:hidden">
        <Button
          variant="ghost"
          size="icon"
          aria-label="Open navigation"
          onClick={() => setMenuOpen(true)}
        >
          <MenuIcon />
        </Button>
        <Logo />
      </header>
      <Dialog open={menuOpen} onOpenChange={setMenuOpen} title="Navigation" placement="left">
        <Sidebar onNavigate={() => setMenuOpen(false)} />
      </Dialog>
      <main id="content" tabIndex={-1} className="outline-none">
        {children}
      </main>
    </div>
  );
}
