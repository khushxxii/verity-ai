const DATE = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric" });
const DATE_TIME = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
});
const RELATIVE = new Intl.RelativeTimeFormat("en-GB", { numeric: "auto" });
const NUMBER = new Intl.NumberFormat("en-GB");

export function formatDate(value: string): string {
  return DATE.format(new Date(value));
}

/** In the reader's own time zone. */
export function formatDateTime(value: string): string {
  return DATE_TIME.format(new Date(value));
}

export function formatRelative(value: string, now = Date.now()): string {
  const seconds = Math.round((new Date(value).getTime() - now) / 1000);
  const age = Math.abs(seconds);
  if (age < 45) return "just now";
  if (age < 3600) return RELATIVE.format(Math.round(seconds / 60), "minute");
  if (age < 86_400) return RELATIVE.format(Math.round(seconds / 3600), "hour");
  if (age < 7 * 86_400) return RELATIVE.format(Math.round(seconds / 86_400), "day");
  return formatDate(value);
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${Number((bytes / 1024 / 1024).toFixed(1))} MB`;
}

export function formatNumber(value: number): string {
  return NUMBER.format(value);
}

export function formatDuration(milliseconds: number | null): string {
  if (milliseconds === null) return "–";
  if (milliseconds < 1000) return `${Math.round(milliseconds)} ms`;
  return `${(milliseconds / 1000).toFixed(1)} s`;
}

export function formatCost(value: string | number): string {
  const amount = Number(value);
  if (amount === 0) return "$0.00";
  return amount < 0.01 ? "< $0.01" : `$${amount.toFixed(2)}`;
}

export function formatShare(part: number, whole: number): string {
  return whole === 0 ? "–" : `${Math.round((part / whole) * 100)}%`;
}

export function plural(count: number, singular: string, many = `${singular}s`): string {
  return `${formatNumber(count)} ${count === 1 ? singular : many}`;
}
