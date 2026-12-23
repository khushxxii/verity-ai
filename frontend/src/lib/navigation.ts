/** Accepts only a path inside this application, so a crafted link cannot send people elsewhere. */
export function safePath(path: string | undefined, fallback = "/dashboard"): string {
  if (!path?.startsWith("/")) return fallback;
  const url = new URL(path, "http://verity.invalid");
  return url.host === "verity.invalid" ? url.pathname + url.search : fallback;
}
