import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactElement } from "react";

import type { Me } from "@/lib/types";

export function renderApp(element: ReactElement, me?: Me) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  if (me) client.setQueryData(["me"], me);
  const wrap = (child: ReactElement) => (
    <QueryClientProvider client={client}>{child}</QueryClientProvider>
  );
  const view = render(wrap(element));
  return {
    // applyAccept off: the drop area accepts any file, so the checks must hold without it.
    user: userEvent.setup({ applyAccept: false }),
    client,
    rerender: (next: ReactElement) => view.rerender(wrap(next)),
  };
}
