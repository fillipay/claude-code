"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { api, unwrap } from "@/lib/api/client";
import { devCompleteIdv } from "@/lib/dev";
import { useMe } from "@/lib/hooks";
import { ErrorNote, Loading, PageTitle } from "@/components/ui";

function Verify() {
  const qc = useQueryClient();
  const fakeSession = useSearchParams().get("fake_session");
  const me = useMe();
  const profile = useQuery({ queryKey: ["profile"], queryFn: async () => unwrap(await api.GET("/v1/me/profile")) });
  const legal = profile.data?.names.find((n) => n.kind === "legal");
  const [name, setName] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function start() {
    setBusy(true);
    setError(null);
    try {
      const s = unwrap(await api.POST("/v1/idv/session"));
      window.location.assign(s.url);
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  }

  async function completeFake() {
    if (!fakeSession) return;
    setBusy(true);
    setError(null);
    try {
      const nm = name ?? [legal?.first_name, legal?.last_name].filter(Boolean).join(" ");
      await devCompleteIdv(fakeSession, nm);
      await qc.invalidateQueries({ queryKey: ["me"] });
    } catch (e) {
      setError(e);
    }
    setBusy(false);
  }

  if (me.isLoading) return <Loading />;
  const status = me.data?.idv_status;
  return (
    <div className="max-w-xl space-y-4">
      <PageTitle sub="Verification protects you: we only show full record details to the person they belong to.">
        Verify your identity
      </PageTitle>
      <ErrorNote error={error} />
      {status === "verified" ? (
        <div className="card space-y-3" role="status">
          <p data-testid="idv-status">You&apos;re verified.</p>
          <Link href="/matches" className="btn-primary">
            Back to my matches
          </Link>
        </div>
      ) : fakeSession ? (
        <div className="card space-y-3">
          <p className="text-sm text-ink-700">
            Development stand-in for the identity provider&apos;s hosted page. In production you would scan your ID with
            Stripe Identity; MoneyBack never receives or stores ID images or ID numbers.
          </p>
          <label htmlFor="idv-name" className="label">
            Name on ID (simulated)
          </label>
          <input
            id="idv-name"
            className="input"
            value={name ?? [legal?.first_name, legal?.last_name].filter(Boolean).join(" ")}
            onChange={(e) => setName(e.target.value)}
          />
          <button type="button" className="btn-primary" onClick={completeFake} disabled={busy}>
            Complete verification
          </button>
        </div>
      ) : (
        <div className="card space-y-3">
          <p className="text-sm text-ink-700">
            You&apos;ll take a photo of your ID on our identity partner&apos;s secure page. We only keep the result and the name
            on your ID — never the ID image or number.
          </p>
          {status === "failed" && <p className="text-sm text-red-700">Your last attempt didn&apos;t go through. You can try again.</p>}
          <button type="button" className="btn-primary" onClick={start} disabled={busy}>
            Start verification
          </button>
        </div>
      )}
    </div>
  );
}

export default function VerifyPage() {
  return (
    <Suspense>
      <Verify />
    </Suspense>
  );
}
