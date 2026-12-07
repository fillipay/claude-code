"use client";

import Link from "next/link";
import { lockReasonText } from "@/lib/format";
import { FreeClaimDisclosure } from "./FreeClaimDisclosure";

type Props = {
  state: string;
  disclosureText?: string | null;
  lockReason: string | null | undefined;
  canUseFreeClaim: boolean;
  onUnlock: () => void;
  unlocking: boolean;
};

/** Lock panel for a match. Always paired with the free-claim disclosure (R2). */
export function Paywall({ state, disclosureText, lockReason, canUseFreeClaim, onUnlock, unlocking }: Props) {
  return (
    <section aria-labelledby="locked-h" className="card space-y-3">
      <h2 id="locked-h" className="text-lg font-semibold">
        Full details are hidden
      </h2>
      <p className="text-ink-700">{lockReasonText(lockReason)}</p>
      <FreeClaimDisclosure state={state} text={disclosureText} />
      <div className="flex flex-wrap gap-3">
        {lockReason === "idv_required" && (
          <Link href="/verify" className="btn-primary">
            Verify my identity
          </Link>
        )}
        {canUseFreeClaim && (
          <button type="button" className="btn-primary" onClick={onUnlock} disabled={unlocking}>
            {unlocking ? "Unlocking…" : "Use my free full claim"}
          </button>
        )}
        {lockReason === "plan_required" && (
          <Link href="/settings/billing" className="btn-secondary">
            See Plus
          </Link>
        )}
      </div>
    </section>
  );
}
