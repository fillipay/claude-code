"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { api, idempotencyKey, unwrap, type Match } from "@/lib/api/client";
import { formatCents, propertyLabel } from "@/lib/format";
import { ErrorNote, Loading, PageTitle, TierBadge } from "@/components/ui";
import { FreeClaimDisclosure } from "@/components/FreeClaimDisclosure";
import { Paywall } from "@/components/Paywall";

export default function MatchDetail() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const qc = useQueryClient();
  const key = ["match", id];
  const q = useQuery({
    queryKey: key,
    queryFn: async () => unwrap(await api.GET("/v1/matches/{match_id}", { params: { path: { match_id: id } } })),
  });
  const setMatch = (m: Match) => {
    qc.setQueryData(key, m);
    void qc.invalidateQueries({ queryKey: ["matches"] });
    void qc.invalidateQueries({ queryKey: ["summary"] });
  };
  const verdict = useMutation({
    mutationFn: async (v: "mine" | "not_mine" | "unsure") =>
      unwrap(await api.POST("/v1/matches/{match_id}/verdict", { params: { path: { match_id: id } }, body: { verdict: v } })),
    onSuccess: setMatch,
  });
  const unlock = useMutation({
    mutationFn: async () => unwrap(await api.POST("/v1/matches/{match_id}/unlock", { params: { path: { match_id: id } } })),
    onSuccess: (m) => {
      setMatch(m);
      void qc.invalidateQueries({ queryKey: ["me"] });
    },
  });
  const startClaim = useMutation({
    mutationFn: async () =>
      unwrap(
        await api.POST("/v1/claims", {
          body: { kind: "property", match_id: id },
          headers: { "Idempotency-Key": idempotencyKey() },
        }),
      ),
    onSuccess: (c) => {
      void qc.invalidateQueries({ queryKey: key });
      void qc.invalidateQueries({ queryKey: ["claims"] });
      router.push(`/claims/${c.id}`);
    },
  });

  if (q.isLoading) return <Loading />;
  if (!q.data) return <ErrorNote error={q.error} />;
  const m = q.data;
  const explain = (m.evidence.explain as string[] | undefined) ?? [];

  return (
    <div className="max-w-3xl space-y-5">
      <Link href="/matches" className="text-sm">
        ← All matches
      </Link>
      <PageTitle>
        {propertyLabel(m.property_type)} in {m.state}
      </PageTitle>
      <FreeClaimDisclosure state={m.state} text={m.disclosure_text} />
      <ErrorNote error={verdict.error ?? unlock.error ?? startClaim.error} />

      <section className="card space-y-2" aria-labelledby="why-h">
        <div className="flex items-center gap-2">
          <TierBadge tier={m.tier} />
          {m.status_note && <span className="text-sm text-ink-700">{m.status_note}</span>}
        </div>
        <h2 id="why-h" className="font-semibold">
          Why we think this could be yours
        </h2>
        <ul className="list-disc pl-5 text-sm text-ink-700">
          {explain.map((e) => (
            <li key={e}>{e}</li>
          ))}
        </ul>
        <p className="text-sm text-ink-500">Only you can confirm whether this is yours.</p>
      </section>

      <section className="card" aria-labelledby="details-h">
        <h2 id="details-h" className="mb-2 font-semibold">
          Record details
        </h2>
        <dl className="grid grid-cols-1 gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
          <dt className="text-ink-500">Amount</dt>
          <dd data-testid="match-amount">{m.locked ? m.value_display : formatCents(m.amount_cents)}</dd>
          <dt className="text-ink-500">Reported by</dt>
          <dd>{m.holder_name ?? "Hidden"}</dd>
          <dt className="text-ink-500">Name on record</dt>
          <dd>{m.owner_name ?? "Hidden"}</dd>
          <dt className="text-ink-500">State property ID</dt>
          <dd data-testid="property-id">{m.source_property_id ?? "Hidden"}</dd>
        </dl>
        {m.record_url && (
          <p className="mt-3 text-sm">
            <a href={m.record_url} target="_blank" rel="noopener noreferrer">
              View this record on the official state site
            </a>
          </p>
        )}
      </section>

      {m.locked && (
        <Paywall
          state={m.state}
          disclosureText={m.disclosure_text}
          lockReason={m.lock_reason}
          canUseFreeClaim={m.can_unlock_with_free_claim}
          onUnlock={() => unlock.mutate()}
          unlocking={unlock.isPending}
        />
      )}

      <section className="card space-y-3" aria-labelledby="verdict-h">
        <h2 id="verdict-h" className="font-semibold">
          Is this yours?
        </h2>
        <div className="flex flex-wrap gap-2" role="group" aria-label="Your answer">
          {(
            [
              ["mine", "Yes, it's mine"],
              ["unsure", "Not sure"],
              ["not_mine", "Not mine"],
            ] as const
          ).map(([v, label]) => (
            <button
              key={v}
              type="button"
              aria-pressed={m.user_verdict === v}
              className={m.user_verdict === v ? "btn-primary" : "btn-secondary"}
              onClick={() => verdict.mutate(v)}
              disabled={verdict.isPending}
            >
              {label}
            </button>
          ))}
        </div>
      </section>

      {!m.locked && m.status === "active" && (
        <section className="card space-y-3" aria-labelledby="claim-h">
          <h2 id="claim-h" className="font-semibold">
            Claim it yourself
          </h2>
          <p className="text-sm text-ink-700">
            We&apos;ll give you a checklist and the details to copy into the official {m.state} claim form. You file it
            yourself on the state&apos;s site; we never submit anything for you.
          </p>
          {m.claim_id ? (
            <Link href={`/claims/${m.claim_id}`} className="btn-primary">
              Open my claim
            </Link>
          ) : (
            <button type="button" className="btn-primary" onClick={() => startClaim.mutate()} disabled={startClaim.isPending}>
              Start my claim
            </button>
          )}
        </section>
      )}
    </div>
  );
}
