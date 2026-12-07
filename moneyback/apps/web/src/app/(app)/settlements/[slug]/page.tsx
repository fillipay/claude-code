"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { api, idempotencyKey, unwrap } from "@/lib/api/client";
import { formatDate } from "@/lib/format";
import { ErrorNote, Loading, PageTitle } from "@/components/ui";

type Answer = "yes" | "no" | "not_sure";
type Criterion = { id: string; question: string; required: boolean; proof_hint?: string | null; prefill?: "yes" | "no" | null };

const RESULT_COPY: Record<string, string> = {
  eligible: "Based on your answers, you may qualify. Only the settlement administrator decides.",
  likely_proof_needed: "Based on your answers, you may qualify. You'll likely need proof, such as a receipt or statement.",
  not_eligible: "Based on your answers, this settlement doesn't look like a fit.",
  incomplete: "Answer the remaining questions to see whether you may qualify.",
};

export default function SettlementDetail() {
  const { slug } = useParams<{ slug: string }>();
  const router = useRouter();
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["settlement", slug],
    queryFn: async () => unwrap(await api.GET("/v1/settlements/{slug}", { params: { path: { slug } } })),
  });
  const [answers, setAnswers] = useState<Record<string, Answer>>({});
  const submit = useMutation({
    mutationFn: async (a: Record<string, Answer>) =>
      unwrap(await api.POST("/v1/settlements/{slug}/answers", { params: { path: { slug } }, body: { answers: a } })),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["settlements"] }),
  });
  const track = useMutation({
    mutationFn: async () =>
      unwrap(await api.POST("/v1/claims", { body: { kind: "settlement", settlement_slug: slug }, headers: { "Idempotency-Key": idempotencyKey() } })),
    onSuccess: (c) => {
      void qc.invalidateQueries({ queryKey: ["claims"] });
      router.push(`/claims/${c.id}`);
    },
  });

  if (q.isLoading) return <Loading />;
  if (!q.data) return <ErrorNote error={q.error} />;
  const s = q.data;
  const criteria = s.criteria as Criterion[];
  const value = (c: Criterion): Answer | undefined => answers[c.id] ?? c.prefill ?? undefined;
  const result = submit.data;

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    const filled = { ...answers };
    for (const c of criteria) if (!filled[c.id] && c.prefill) filled[c.id] = c.prefill;
    setAnswers(filled);
    submit.mutate(filled);
  }

  return (
    <div className="max-w-3xl space-y-5">
      <Link href="/settlements" className="text-sm">
        ← All settlements
      </Link>
      <PageTitle sub={`${s.defendant}${s.administrator ? ` · Administered by ${s.administrator}` : ""}`}>{s.title}</PageTitle>
      <div className="card text-sm">
        <p>{s.claim_deadline ? `Claim deadline: ${formatDate(s.claim_deadline, s.deadline_tz ?? undefined)}` : "No deadline listed."}</p>
        {s.payout_estimate_text && <p>Estimated payment: {s.payout_estimate_text}</p>}
        <p className="mt-2 text-ink-500">Filing a settlement claim is free on the official settlement site.</p>
      </div>
      <ErrorNote error={submit.error ?? track.error} />
      <form onSubmit={onSubmit} className="card space-y-4" aria-labelledby="q-h">
        <h2 id="q-h" className="font-semibold">
          Do you qualify?
        </h2>
        {criteria.map((c) => (
          <fieldset key={c.id} className="space-y-1">
            <legend className="text-sm font-medium">
              {c.question}
              {!c.required && <span className="text-ink-500"> (optional)</span>}
            </legend>
            <div className="flex gap-4 text-sm">
              {(
                [
                  ["yes", "Yes"],
                  ["no", "No"],
                  ["not_sure", "Not sure"],
                ] as const
              ).map(([v, label]) => (
                <label key={v} className="flex items-center gap-1">
                  <input type="radio" name={c.id} value={v} checked={value(c) === v} onChange={() => setAnswers((a) => ({ ...a, [c.id]: v }))} />
                  {label}
                </label>
              ))}
            </div>
            {c.proof_hint && <p className="text-xs text-ink-500">{c.proof_hint}</p>}
          </fieldset>
        ))}
        <button type="submit" className="btn-primary" disabled={submit.isPending}>
          Check my answers
        </button>
      </form>
      <div role="status" aria-live="polite">
      {result && (
        <section className="card space-y-3">
          <p data-testid="eligibility-result" data-result={result.result}>
            {RESULT_COPY[result.result] ?? result.result}
          </p>
          {result.proof_hints.length > 0 && (
            <ul className="list-disc pl-5 text-sm">
              {result.proof_hints.map((h) => (
                <li key={h}>{h}</li>
              ))}
            </ul>
          )}
          {(result.result === "eligible" || result.result === "likely_proof_needed") && (
            <div className="flex flex-wrap gap-3">
              {result.claim_url && (
                <a href={result.claim_url} target="_blank" rel="noopener noreferrer" className="btn-primary">
                  File on the official site
                </a>
              )}
              <button type="button" className="btn-secondary" onClick={() => track.mutate()} disabled={track.isPending}>
                Track this claim
              </button>
            </div>
          )}
        </section>
      )}
      </div>
    </div>
  );
}
