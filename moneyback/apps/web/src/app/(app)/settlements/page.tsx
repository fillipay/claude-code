"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { api, unwrap } from "@/lib/api/client";
import { daysUntil, formatDate } from "@/lib/format";
import { ErrorNote, Loading, PageTitle } from "@/components/ui";

const RESULT_LABEL: Record<string, string> = {
  eligible: "You may qualify",
  likely_proof_needed: "You may qualify (proof needed)",
  not_eligible: "Doesn't look like a fit",
  incomplete: "Questions unanswered",
};

export default function SettlementsFeed() {
  const q = useQuery({ queryKey: ["settlements"], queryFn: async () => unwrap(await api.GET("/v1/settlements")) });
  return (
    <div className="space-y-4">
      <PageTitle sub="Open class-action settlements. Filing is always free on the official settlement site.">
        Settlements
      </PageTitle>
      <ErrorNote error={q.error} />
      {q.isLoading && <Loading />}
      <ul className="space-y-3">
        {q.data?.items.map((s) => {
          const d = daysUntil(s.claim_deadline);
          return (
            <li key={s.slug} className="card space-y-1" data-testid="settlement-row">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="font-semibold">
                  <Link href={`/settlements/${s.slug}`}>{s.title}</Link>
                </h2>
                {s.my_result && <span className="badge bg-ink-100 text-ink-700">{RESULT_LABEL[s.my_result] ?? s.my_result}</span>}
              </div>
              <p className="text-sm text-ink-700">
                {s.claim_deadline ? `Deadline ${formatDate(s.claim_deadline, s.deadline_tz ?? undefined)}${d !== null && d <= 14 ? ` · ${d} days left` : ""}` : "No deadline listed"}
                {s.payout_estimate_text ? ` · ${s.payout_estimate_text}` : ""}
              </p>
              {(s.rank_reasons as string[]).length > 0 && <p className="text-xs text-ink-500">{(s.rank_reasons as string[]).join(" · ")}</p>}
            </li>
          );
        })}
      </ul>
      {q.data && q.data.hidden_count > 0 && (
        <p className="text-sm text-ink-500">{q.data.hidden_count} settlements hidden because you said they don&apos;t apply.</p>
      )}
    </div>
  );
}
