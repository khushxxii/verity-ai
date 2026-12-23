import { vi } from "vitest";

type Reply = Response | object | string | null;
type Handler = Reply | ((body: unknown, url: URL) => Reply | Promise<Reply>);

export interface RecordedRequest {
  route: string;
  body: unknown;
}

/** Answers fetch by "METHOD /path". A request nobody expected fails the test. */
export function stubServer(routes: Record<string, Handler>): RecordedRequest[] {
  const requests: RecordedRequest[] = [];
  vi.stubGlobal("fetch", async (input: string, init: RequestInit = {}) => {
    const url = new URL(input, "http://localhost");
    const route = `${init.method ?? "GET"} ${url.pathname.replace("/api/v1", "")}`;
    if (!(route in routes)) throw new Error(`Unexpected request: ${route}`);
    const body: unknown = init.body ? JSON.parse(init.body as string) : undefined;
    requests.push({ route, body });
    const handler = routes[route] as Handler;
    const reply = typeof handler === "function" ? await handler(body, url) : handler;
    if (reply instanceof Response) return reply;
    return new Response(reply === null ? null : JSON.stringify(reply), {
      status: reply === null ? 204 : 200,
    });
  });
  return requests;
}

export function apiError(
  status: number,
  code: string,
  message: string,
  details?: Record<string, unknown>,
) {
  return new Response(JSON.stringify({ error: { code, message, details } }), { status });
}
