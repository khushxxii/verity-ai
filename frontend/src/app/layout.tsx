import "@fontsource-variable/schibsted-grotesk/wght.css";
import "@fontsource-variable/source-serif-4/wght.css";
import "@fontsource-variable/source-serif-4/wght-italic.css";
import "./globals.css";

import type { Metadata, Viewport } from "next";
import { connection } from "next/server";
import type { ReactNode } from "react";

import { Providers } from "./providers";

export const metadata: Metadata = {
  title: { default: "Verity AI", template: "%s · Verity AI" },
  description: "Your organisation's knowledge, intelligently connected.",
  robots: { index: false, follow: false },
};

export const viewport: Viewport = { themeColor: "#f6f8f7", colorScheme: "light" };

export default async function RootLayout({ children }: { children: ReactNode }) {
  // Pages are rendered per request, because each response carries its own CSP nonce.
  await connection();
  return (
    <html lang="en-GB">
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
