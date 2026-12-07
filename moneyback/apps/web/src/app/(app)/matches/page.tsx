"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { api, unwrap } from "@/lib/api/client";
import { propertyLabel } from "@/lib/format";
import { ErrorNote, Loading, PageTitle, TierBadge } from "@/components/ui";
import { FreeClaimDisclosure } from "@/components/FreeClaimDisclosure";

export default function MatchesList() {
  const [tier, setTier] = useState<"" | "likely" | "possible">("");
  const q = useInfiniteQuery({
    queryKey: ["matches", tier],
    initialPageParam: undefined as string | undefined,
    queryFn: async ({ pageParam }) =>
      unwrap(await api.GET("/v1/matches", { params: { query: { cursor: pageParam, tier: tier || undefined } } })),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  const items = q.data?.pages.flatMap((p) => p.items) ?? [];
  const states = [...new Set(items.map((m) => m.state))];

  return (
    <div className="space-y-4">
      <PageTitle sub="Records from official state lists that may belong to you. Only you can confirm they're yours.">
        Your matches
      </PageTitle>
      {states.length ? states.map((s) => <FreeClaimDisclosure key={s} state={s} />) : <FreeClaimDisclosure />}
      <div>
        <label htmlFor="tier" className="label">
          Show
        </label>
        <select id="tier" className="input max-w-xs" value={tier} onChange={(e) => setTier(e.target.value as typeof tier)}>
          <option value="">All matches</option>
          <option value="likely">Likely matches</option>
          <option value="possible">Possible matches</option>
        </select>
      </div>
      <ErrorNote error={q.error} />
      {q.isLoading && <Loading />}
      {!q.isLoading && items.length === 0 && <p className="card">No matches right now. We&apos;ll keep checking as states publish new lists.</p>}
      <ul className="space-y-3" aria-label="Matches">
        {items.map((m) => (
          <li key={m.id} className="card flex flex-wrap items-center justify-between gap-3" data-testid="match-row">
            <div>
              <div className="flex items-center gap-2">
                <TierBadge tier={m.tier} />
                <span className="text-sm text-ink-500">{m.state}</span>
                {m.user_verdict === "mine" && <span className="badge bg-ink-100 text-ink-700">You said it&apos;s yours</span>}
              </div>
              <p className="mt-1 font-semibold">
                {propertyLabel(m.property_type)} · {m.value_display}
              </p>
              <p className="text-sm text-ink-700">{m.holder_name ?? "Holder hidden until unlocked"}</p>
            </div>
            <Link href={`/matches/${m.id}`} className="btn-secondary">
              View details
            </Link>
          </li>
        ))}
      </ul>
      {q.hasNextPage && (
        <button type="button" className="btn-secondary" onClick={() => q.fetchNextPage()} disabled={q.isFetchingNextPage}>
          Load more
        </button>
      )}
    </div>
  );
}
