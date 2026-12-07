"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { api, unwrap } from "@/lib/api/client";
import { claimStatusLabel, formatDate } from "@/lib/format";
import { ErrorNote, Loading, PageTitle } from "@/components/ui";

export default function ClaimsList() {
  const q = useQuery({ queryKey: ["claims"], queryFn: async () => unwrap(await api.GET("/v1/claims")) });
  return (
    <div className="space-y-4">
      <PageTitle sub="Track the claims you're filing on official sites.">Your claims</PageTitle>
      <ErrorNote error={q.error} />
      {q.isLoading && <Loading />}
      {q.data && q.data.items.length === 0 && (
        <p className="card">
          No claims yet. Start one from a <Link href="/matches">match</Link> or a <Link href="/settlements">settlement</Link>.
        </p>
      )}
      <ul className="space-y-3">
        {q.data?.items.map((c) => (
          <li key={c.id} className="card flex flex-wrap items-center justify-between gap-3" data-testid="claim-row">
            <div>
              <p className="font-semibold">{c.title}</p>
              <p className="text-sm text-ink-700">
                {claimStatusLabel(c.status)} · started {formatDate(c.created_at)}
              </p>
            </div>
            <Link href={`/claims/${c.id}`} className="btn-secondary">
              Open
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
