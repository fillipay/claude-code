"use client";

import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { clearToken, getToken } from "@/lib/auth";

const NAV = [
  ["/dashboard", "Dashboard"],
  ["/matches", "Matches"],
  ["/settlements", "Settlements"],
  ["/claims", "Claims"],
  ["/other-places", "Other places"],
  ["/settings", "Settings"],
] as const;

export function AppShell({ children }: { children: ReactNode }) {
  const router = useRouter();
  const path = usePathname();
  const qc = useQueryClient();
  const [ready, setReady] = useState(false);

  useEffect(() => {
    if (!getToken()) {
      // Keep the query string (e.g. /verify?fake_session=…) through sign-in.
      router.replace(`/login?next=${encodeURIComponent(path + window.location.search)}`);
    } else setReady(true);
  }, [router, path]);

  if (!ready) return <p className="p-6 text-ink-500">Loading…</p>;
  return (
    <div className="min-h-screen">
      <header className="border-b border-ink-200">
        <nav aria-label="Main" className="mx-auto flex max-w-5xl flex-wrap items-center gap-4 px-6 py-3">
          <Link href="/dashboard" className="font-bold text-brand-700 no-underline">
            MoneyBack
          </Link>
          {NAV.map(([href, label]) => (
            <Link
              key={href}
              href={href}
              aria-current={path.startsWith(href) ? "page" : undefined}
              className={path.startsWith(href) ? "font-semibold text-ink-900" : "text-ink-700"}
            >
              {label}
            </Link>
          ))}
          <button
            type="button"
            className="ml-auto text-sm text-ink-700 underline"
            onClick={() => {
              clearToken();
              qc.clear(); // the next person on this device must not see cached data
              router.push("/");
            }}
          >
            Sign out
          </button>
        </nav>
      </header>
      <main id="main" className="mx-auto max-w-5xl px-6 py-8">
        {children}
      </main>
    </div>
  );
}
