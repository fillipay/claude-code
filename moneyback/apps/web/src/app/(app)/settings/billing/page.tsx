"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { api, unwrap } from "@/lib/api/client";
import { useMe } from "@/lib/hooks";
import { ErrorNote, Loading, PageTitle } from "@/components/ui";
import { FreeClaimDisclosure } from "@/components/FreeClaimDisclosure";

function Billing() {
  const qc = useQueryClient();
  const status = useSearchParams().get("status");
  const me = useMe();
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    if (status !== "success") return;
    // The webhook may land a moment after the redirect: refetch a few times.
    void qc.invalidateQueries({ queryKey: ["me"] });
    const t = setInterval(() => void qc.invalidateQueries({ queryKey: ["me"] }), 2000);
    const stop = setTimeout(() => clearInterval(t), 20_000);
    return () => {
      clearInterval(t);
      clearTimeout(stop);
    };
  }, [status, qc]);

  async function go(fn: () => Promise<{ url: string }>) {
    setError(null);
    try {
      window.location.assign((await fn()).url);
    } catch (e) {
      setError(e);
    }
  }

  if (me.isLoading) return <Loading />;
  const plan = me.data?.plan ?? "free";
  return (
    <div className="max-w-2xl space-y-4">
      <PageTitle>Plan and billing</PageTitle>
      {status === "success" && (
        <p role="status" className="card">
          {me.data?.plan === "free" ? "Payment received — your plan will update in a moment." : "Thanks — your plan is updated."}
        </p>
      )}
      <FreeClaimDisclosure />
      <ErrorNote error={error} />
      <div className="card space-y-3">
        <p>
          Current plan: <strong data-testid="plan">{plan === "free" ? "Free" : "Plus"}</strong>
        </p>
        <p className="text-sm text-ink-700">
          Plus shows full details for every match, adds deadline reminders and ongoing monitoring. Your first full claim is
          free on any plan. Cancel any time.
        </p>
        {plan === "free" ? (
          <div className="flex gap-3">
            <button type="button" className="btn-primary" onClick={() => go(async () => unwrap(await api.POST("/v1/billing/checkout", { body: { plan: "plus_monthly" } })))}>
              Get Plus monthly
            </button>
            <button type="button" className="btn-secondary" onClick={() => go(async () => unwrap(await api.POST("/v1/billing/checkout", { body: { plan: "plus_annual" } })))}>
              Get Plus yearly
            </button>
          </div>
        ) : (
          <button type="button" className="btn-secondary" onClick={() => go(async () => unwrap(await api.POST("/v1/billing/portal")))}>
            Manage or cancel
          </button>
        )}
      </div>
    </div>
  );
}

export default function BillingPage() {
  return (
    <Suspense>
      <Billing />
    </Suspense>
  );
}
