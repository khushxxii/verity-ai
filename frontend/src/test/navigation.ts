import { vi } from "vitest";

/** Stands in for the Next.js router, which only exists inside a running application. */
export const navigation = {
  router: { push: vi.fn(), replace: vi.fn(), refresh: vi.fn(), prefetch: vi.fn() },
  pathname: "/",
  searchParams: new URLSearchParams(),
  reset() {
    Object.values(this.router).forEach((method) => method.mockReset());
    this.pathname = "/";
    this.searchParams = new URLSearchParams();
  },
};
