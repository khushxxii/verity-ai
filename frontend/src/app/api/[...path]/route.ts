import type { NextRequest } from "next/server";

/**
 * Forwards /api to the backend, so that the browser sees one origin and the session cookie can be
 * HttpOnly and SameSite. The address is read at run time, which lets one image serve every
 * environment. In production the load balancer can route /api straight to the backend instead.
 */
const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";

/** Set where the backend has a public address: it accepts only requests with this value. */
const PROXY_SECRET = process.env.PROXY_SECRET;

const REQUEST_HEADERS = [
  "accept",
  "content-type",
  "cookie",
  "origin",
  "user-agent",
  "x-forwarded-for",
];
// Node's fetch has already decoded the body, and the connection headers belong to this hop.
const DROPPED_RESPONSE_HEADERS = [
  "connection",
  "content-encoding",
  "keep-alive",
  "transfer-encoding",
];

async function forward(request: NextRequest): Promise<Response> {
  const headers = new Headers();
  for (const name of REQUEST_HEADERS) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  if (PROXY_SECRET) {
    headers.set("x-proxy-secret", PROXY_SECRET);
    // Netlify sets this header itself, so a visitor cannot choose its value.
    headers.set("x-client-address", request.headers.get("x-nf-client-connection-ip") ?? "unknown");
  }
  const hasBody = request.method !== "GET" && request.method !== "HEAD";
  const target = new URL(request.nextUrl.pathname + request.nextUrl.search, BACKEND_URL);
  try {
    const response = await fetch(target, {
      method: request.method,
      headers,
      body: hasBody ? request.body : undefined,
      redirect: "manual",
      cache: "no-store",
      signal: request.signal,
      // Required by Node for a streamed request body.
      duplex: "half",
    } as RequestInit);
    const responseHeaders = new Headers(response.headers);
    for (const name of DROPPED_RESPONSE_HEADERS) responseHeaders.delete(name);
    return new Response(response.body, { status: response.status, headers: responseHeaders });
  } catch (error) {
    if (request.signal.aborted) return new Response(null, { status: 499 });
    console.error("Backend unreachable", error instanceof Error ? error.name : "unknown error");
    return Response.json(
      {
        error: {
          code: "backend_unreachable",
          message: "The server is unavailable. Try again shortly.",
        },
      },
      { status: 502 },
    );
  }
}

export const dynamic = "force-dynamic";
export { forward as DELETE, forward as GET, forward as PATCH, forward as POST, forward as PUT };
