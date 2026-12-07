"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { devCompleteCheckout } from "@/lib/dev";
import { ErrorNote, PageTitle } from "@/components/ui";
import { FreeClaimDisclosure } from "@/components/FreeClaimDisclosure";

function Checkout() {
  const router = useRouter();
  const sp = useSearchParams();
  const session = sp.get("session") ?? "";
  const plan = sp.get("plan") ?? "plus_monthly";
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  return (
    <div className="max-w-xl space-y-4">
      <PageTitle sub="Development stand-in for the payment provider's hosted checkout page. No card is charged.">
        Checkout (test mode)
      </PageTitle>
      <FreeClaimDisclosure />
      <ErrorNote error={error} />
      <div className="card space-y-3">
        <p>Plan: {plan === "plus_annual" ? "Plus, yearly" : "Plus, monthly"}</p>
        <button
          type="button"
          className="btn-primary"
          disabled={busy || !session}
          onClick={async () => {
            setBusy(true);
            try {
              await devCompleteCheckout(session, plan);
              router.push("/settings/billing?status=success");
            } catch (e) {
              setError(e);
              setBusy(false);
            }
          }}
        >
          Complete test payment
        </button>
      </div>
    </div>
  );
}

export default function DevCheckout() {
  return (
    <Suspense>
      <Checkout />
    </Suspense>
  );
}
