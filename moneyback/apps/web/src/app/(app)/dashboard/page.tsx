"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api, idempotencyKey, unwrap } from "@/lib/api/client";
import { useMe } from "@/lib/hooks";
import { formatDate } from "@/lib/format";
import { ErrorNote, Loading, PageTitle } from "@/components/ui";
import { FreeClaimDisclosure } from "@/components/FreeClaimDisclosure";

export default function Dashboard() {
  const router = useRouter();
  const me = useMe();
  const summary = useQuery({ queryKey: ["summary"], queryFn: async () => unwrap(await api.GET("/v1/matches/summary")) });
  const latest = useQuery({ queryKey: ["scan", "latest"], queryFn: async () => unwrap(await api.GET("/v1/scans/latest")) });
  const claims = useQuery({ queryKey: ["claims"], queryFn: async () => unwrap(await api.GET("/v1/claims")) });
  const rescan = useMutation({
    mutationFn: async () => unwrap(await api.POST("/v1/scans", { headers: { "Idempotency-Key": idempotencyKey() } })),
    onSuccess: (s) => router.push(`/scan/${s.id}`),
  });

  if (me.isLoading) return <Loading />;
  if (me.data && !me.data.profile_complete) {
    return (
      <div className="card">
        <p>Finish setting up your profile to start searching.</p>
        <Link href="/onboarding" className="btn-primary mt-3">
          Continue setup
        </Link>
      </div>
    );
  }
  const sm = summary.data;
  const open = claims.data?.items.filter((c) => !["paid", "denied", "abandoned"].includes(c.status)) ?? [];
  return (
    <div className="space-y-6">
      <PageTitle sub={latest.data ? `Last searched ${formatDate(latest.data.created_at, me.data?.timezone)}` : undefined}>
        Your dashboard
      </PageTitle>
      <ErrorNote error={summary.error ?? rescan.error} />
      <section className="grid gap-4 sm:grid-cols-3" aria-label="Summary">
        <div className="card">
          <p className="text-sm text-ink-500">Matches to review</p>
          <p className="text-3xl font-bold" data-testid="match-total">
            {sm?.total ?? "–"}
          </p>
          <p className="text-sm text-ink-700">
            {sm ? `${sm.likely} likely · ${sm.possible} possible` : ""}
          </p>
        </div>
        <div className="card">
          <p className="text-sm text-ink-500">Listed amounts total at least</p>
          <p className="text-3xl font-bold">{sm?.at_least_display ?? "–"}</p>
          <p className="text-sm text-ink-700">Amounts are what the state lists; some are not shown.</p>
        </div>
        <div className="card">
          <p className="text-sm text-ink-500">Open claims</p>
          <p className="text-3xl font-bold">{open.length}</p>
          <Link href="/claims" className="text-sm">
            Track claims
          </Link>
        </div>
      </section>
      <FreeClaimDisclosure />
      <div className="flex flex-wrap gap-3">
        <Link href="/matches" className="btn-primary">
          Review matches
        </Link>
        <Link href="/settlements" className="btn-secondary">
          Check settlements
        </Link>
        <button type="button" className="btn-secondary" onClick={() => rescan.mutate()} disabled={rescan.isPending}>
          Search again
        </button>
      </div>
    </div>
  );
}
