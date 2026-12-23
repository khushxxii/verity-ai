const BASE = "/api/v1";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = "ApiError";
  }

  /** Validation messages by field name, for showing next to inputs. */
  get fields(): Record<string, string> {
    return (this.details.fields as Record<string, string> | undefined) ?? {};
  }
}

export function toApiError(status: number, body: string): ApiError {
  try {
    const { error } = JSON.parse(body) as {
      error: { code: string; message: string; details?: Record<string, unknown> };
    };
    return new ApiError(status, error.code, error.message, error.details);
  } catch {
    return new ApiError(status, "unexpected_response", "The server gave an unexpected response.");
  }
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  return "Could not reach the server. Check your connection and try again.";
}

type Query = Record<string, string | number | undefined>;

async function request<T>(method: string, path: string, body?: unknown, query?: Query): Promise<T> {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value !== undefined && value !== "") params.set(key, String(value));
  }
  const search = params.size ? `?${params}` : "";
  const response = await fetch(`${BASE}${path}${search}`, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await response.text();
  if (!response.ok) throw toApiError(response.status, text);
  return (text ? JSON.parse(text) : undefined) as T;
}

export const api = {
  get: <T>(path: string, query?: Query) => request<T>("GET", path, undefined, query),
  post: <T = void>(path: string, body?: unknown) => request<T>("POST", path, body ?? {}),
  put: <T = void>(path: string, body: unknown) => request<T>("PUT", path, body),
  patch: <T = void>(path: string, body: unknown) => request<T>("PATCH", path, body),
  delete: (path: string) => request<void>("DELETE", path),
};

export function documentFileUrl(
  id: string,
  options: { inline?: boolean; page?: number | null } = {},
) {
  const page = options.page ? `#page=${options.page}` : "";
  return `${BASE}/documents/${id}/file${options.inline ? "?inline=true" : ""}${page}`;
}
