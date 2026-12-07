"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { api, unwrap, type Claim } from "@/lib/api/client";
import { claimStatusLabel, dollarsToCents, formatCents, formatDate } from "@/lib/format";
import { ErrorNote, Loading, PageTitle } from "@/components/ui";
import { FreeClaimDisclosure } from "@/components/FreeClaimDisclosure";

type Checklist = { item: string; label: string; done: boolean };
type CopyField = { label: string; value: string };
type Event = Claim["events"][number];
type TransitionBody = import("@/lib/api/schema").components["schemas"]["TransitionIn"];

function CopyRow({ f }: { f: CopyField }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="flex items-center justify-between gap-3 border-b border-ink-100 py-2 last:border-0">
      <div>
        <p className="text-xs text-ink-500">{f.label}</p>
        <p className="font-mono text-sm">{f.value}</p>
      </div>
      <button
        type="button"
        className="btn-secondary px-2 py-1 text-xs"
        aria-label={`Copy ${f.label}`}
        onClick={async () => {
          await navigator.clipboard?.writeText(f.value).catch(() => undefined);
          setCopied(true);
          setTimeout(() => setCopied(false), 1500);
        }}
      >
        {copied ? "Copied" : "Copy"}
      </button>
    </div>
  );
}

export default function ClaimDetail() {
  const { id } = useParams<{ id: string }>();
  const qc = useQueryClient();
  const key = ["claim", id];
  const q = useQuery({
    queryKey: key,
    queryFn: async () => unwrap(await api.GET("/v1/claims/{claim_id}", { params: { path: { claim_id: id } } })),
  });
  const onClaim = (c: Claim) => {
    qc.setQueryData(key, c);
    void qc.invalidateQueries({ queryKey: ["claims"] });
  };
  const check = useMutation({
    mutationFn: async (b: { item: string; done: boolean }) =>
      unwrap(await api.POST("/v1/claims/{claim_id}/checklist", { params: { path: { claim_id: id } }, body: b })),
    onMutate: (b) => {
      // Optimistic: tick the box immediately; the server response (or a refetch on error) reconciles.
      const prev = qc.getQueryData<Claim>(key);
      if (prev) {
        const list = (prev.checklist as Checklist[]).map((i) => (i.item === b.item ? { ...i, done: b.done } : i));
        qc.setQueryData<Claim>(key, { ...prev, checklist: list });
      }
    },
    onError: () => void qc.invalidateQueries({ queryKey: key }),
    onSuccess: onClaim,
  });
  const transition = useMutation({
    mutationFn: async (b: TransitionBody) =>
      unwrap(await api.POST("/v1/claims/{claim_id}/transition", { params: { path: { claim_id: id } }, body: b })),
    onSuccess: onClaim,
  });
  const [ref, setRef] = useState("");
  const [paid, setPaid] = useState("");
  const [confirming, setConfirming] = useState(false);
  const paidCents = dollarsToCents(paid);

  if (q.isLoading) return <Loading />;
  if (!q.data) return <ErrorNote error={q.error} />;
  const c = q.data;
  const checklist = c.checklist as Checklist[];
  const copyFields = c.copy_fields as CopyField[];
  const preSubmit = ["started", "preparing", "ready", "expired", "info_requested"].includes(c.status);

  return (
    <div className="max-w-3xl space-y-5">
      <Link href="/claims" className="text-sm">
        ← All claims
      </Link>
      <PageTitle sub={<span data-testid="claim-status">Status: {claimStatusLabel(c.status)}</span>}>{c.title}</PageTitle>
      {c.kind === "property" && <FreeClaimDisclosure state={c.state} text={c.disclosure_text} />}
      <ErrorNote error={check.error ?? transition.error} />

      {c.next_actions.length > 0 && (
        <section className="card" aria-labelledby="next-h">
          <h2 id="next-h" className="mb-2 font-semibold">
            What to do next
          </h2>
          <ul className="list-disc pl-5 text-sm">
            {(c.next_actions as string[]).map((a) => (
              <li key={a}>{a}</li>
            ))}
          </ul>
        </section>
      )}

      {checklist.length > 0 && (
        <section className="card" aria-labelledby="check-h">
          <h2 id="check-h" className="mb-2 font-semibold">
            Documents you may need
          </h2>
          <ul className="space-y-2">
            {checklist.map((i) => (
              <li key={i.item}>
                <label className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={i.done}
                    disabled={!preSubmit}
                    onChange={(e) => check.mutate({ item: i.item, done: e.target.checked })}
                  />
                  {i.label}
                </label>
              </li>
            ))}
          </ul>
        </section>
      )}

      {copyFields.length > 0 && (
        <section className="card" aria-labelledby="copy-h">
          <h2 id="copy-h" className="mb-2 font-semibold">
            Details to copy into the official form
          </h2>
          {copyFields.map((f) => (
            <CopyRow key={f.label} f={f} />
          ))}
        </section>
      )}

      {c.official_url && (
        <p>
          <a href={c.official_url} target="_blank" rel="noopener noreferrer" className="btn-primary">
            Open the official claim site
          </a>
        </p>
      )}

      {preSubmit && (
        <section className="card space-y-3" aria-labelledby="submit-h">
          <h2 id="submit-h" className="font-semibold">
            Did you submit your claim?
          </h2>
          <p className="text-sm text-ink-700">
            Tell us once you&apos;ve filed on the official site so we can remind you to check on it. MoneyBack never files for you.
          </p>
          <label htmlFor="ref" className="label">
            Claim or confirmation number from the official site (optional)
          </label>
          <input id="ref" className="input" maxLength={64} value={ref} onChange={(e) => setRef(e.target.value)} />
          {!confirming ? (
            <button type="button" className="btn-primary" onClick={() => setConfirming(true)}>
              I submitted it
            </button>
          ) : (
            <div className="flex flex-wrap items-center gap-3" role="group" aria-label="Confirm submission">
              <span className="text-sm">Confirm you submitted this claim yourself on the official site?</span>
              <button
                type="button"
                className="btn-primary"
                disabled={transition.isPending}
                onClick={() => transition.mutate({ to_status: "submitted_by_user", external_claim_ref: ref || null })}
              >
                Yes, I submitted it
              </button>
              <button type="button" className="btn-secondary" onClick={() => setConfirming(false)}>
                Cancel
              </button>
            </div>
          )}
        </section>
      )}

      {["submitted_by_user", "approved"].includes(c.status) && (
        <section className="card space-y-3" aria-labelledby="update-h">
          <h2 id="update-h" className="font-semibold">
            Any update from the official site?
          </h2>
          <div className="flex flex-wrap gap-2">
            {c.status === "submitted_by_user" && (
              <>
                <button type="button" className="btn-secondary" disabled={transition.isPending} onClick={() => transition.mutate({ to_status: "info_requested" })}>
                  They asked for more info
                </button>
                <button type="button" className="btn-secondary" disabled={transition.isPending} onClick={() => transition.mutate({ to_status: "approved" })}>
                  It was approved
                </button>
              </>
            )}
            <button type="button" className="btn-secondary" disabled={transition.isPending} onClick={() => transition.mutate({ to_status: "denied" })}>
              It was denied
            </button>
          </div>
          <div className="flex flex-wrap items-end gap-2">
            <div>
              <label htmlFor="paid" className="label">
                Amount received ($)
              </label>
              <input
                id="paid"
                className="input"
                inputMode="decimal"
                value={paid}
                aria-invalid={paid !== "" && paidCents === null}
                aria-describedby="paid-hint"
                onChange={(e) => setPaid(e.target.value)}
              />
              <p id="paid-hint" className={paid !== "" && paidCents === null ? "error" : "mt-1 text-xs text-ink-500"}>
                {paid !== "" && paidCents === null ? "Enter an amount like 120 or 120.50" : "As shown on the payment you received"}
              </p>
            </div>
            <button
              type="button"
              className="btn-primary"
              disabled={paidCents === null || transition.isPending}
              onClick={() => paidCents !== null && transition.mutate({ to_status: "paid", amount_paid_cents: paidCents })}
            >
              I got paid
            </button>
          </div>
        </section>
      )}

      {c.amount_paid_cents != null && <p className="card">Paid: {formatCents(c.amount_paid_cents)}</p>}

      <section className="card" aria-labelledby="hist-h">
        <h2 id="hist-h" className="mb-2 font-semibold">
          History
        </h2>
        <ol className="space-y-1 text-sm">
          {(c.events as Event[]).map((e, i) => (
            <li key={i}>
              {formatDate(e.created_at)} — {claimStatusLabel(e.to_status)}
              {e.actor === "user" ? " (you)" : ""}
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}
