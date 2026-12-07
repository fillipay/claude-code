"use client";

import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { ApiError } from "@/lib/api/client";
import { clearToken, getToken } from "@/lib/auth";

/** An expired or revoked session anywhere sends the user back to sign in (keeping where they were). */
function onAuthError(error: unknown, client: () => QueryClient) {
  if (!(error instanceof ApiError) || error.problem.status !== 401) return;
  if (window.location.pathname.startsWith("/login")) return;
  // No token means the user just signed out or deleted their account and the app is already
  // navigating away; only a *rejected* session should bounce to sign-in.
  if (!getToken()) return;
  clearToken();
  client().clear();
  const here = window.location.pathname + window.location.search;
  window.location.assign(`/login?next=${encodeURIComponent(here)}`);
}

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(() => {
    const qc: QueryClient = new QueryClient({
      queryCache: new QueryCache({ onError: (e) => onAuthError(e, () => qc) }),
      mutationCache: new MutationCache({ onError: (e) => onAuthError(e, () => qc) }),
      defaultOptions: {
        queries: {
          refetchOnWindowFocus: false,
          retry: (n, e) => !(e instanceof ApiError && e.problem.status < 500) && n < 1,
        },
      },
    });
    return qc;
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}
