/**
 * R2: rendered on every match and paywall view. Text is supplied by the API
 * (mb_core.copy_rules.free_claim_disclosure) so copy stays single-sourced; the
 * fallback mirrors it for views rendered before data arrives.
 */
export function freeClaimText(state: string): string {
  return `If this is yours, you can claim it for free directly from the state of ${state}. MoneyBack helps you find and track it.`;
}

export function FreeClaimDisclosure({ state, text }: { state?: string | null; text?: string | null }) {
  const body = text || (state ? freeClaimText(state) : "You can always claim unclaimed property for free directly from the state. MoneyBack helps you find and track it.");
  return (
    <aside
      role="note"
      aria-label="Free claim disclosure"
      data-testid="free-claim-disclosure"
      className="rounded-md border border-brand-100 bg-brand-50 p-3 text-sm text-brand-900"
    >
      {body}
    </aside>
  );
}
