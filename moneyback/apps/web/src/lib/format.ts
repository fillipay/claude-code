export function formatCents(cents: number | null | undefined): string {
  if (cents === null || cents === undefined) return "Amount not listed";
  return (cents / 100).toLocaleString("en-US", { style: "currency", currency: "USD" });
}

/** Times are stored in UTC; display in the user's timezone (the browser's, unless a specific zone
 * is given — settlement deadlines are shown in the zone the court set). */
export function formatDate(iso: string | null | undefined, timeZone?: string): string {
  if (!iso) return "";
  return new Date(iso).toLocaleDateString("en-US", { year: "numeric", month: "long", day: "numeric", timeZone });
}

export function daysUntil(iso: string | null | undefined, now: Date = new Date()): number | null {
  if (!iso) return null;
  return Math.ceil((new Date(iso).getTime() - now.getTime()) / 86_400_000);
}

const PROPERTY_LABELS: Record<string, string> = {
  bank_account: "Bank account",
  uncashed_check: "Uncashed check",
  payroll: "Paycheck",
  securities: "Stocks or securities",
  dividends: "Dividends",
  insurance: "Insurance",
  utility_deposit: "Utility deposit",
  refund_credit: "Refund or credit",
  safe_deposit_box: "Safe deposit box",
  gift_card: "Gift card",
  court_deposit: "Court deposit",
  estate: "Estate",
  other: "Other property",
};

export function propertyLabel(t: string): string {
  return PROPERTY_LABELS[t] ?? "Other property";
}

const STATUS_LABELS: Record<string, string> = {
  started: "Started",
  preparing: "Gathering documents",
  ready: "Ready to file",
  submitted_by_user: "You submitted it",
  info_requested: "More info requested",
  approved: "Approved",
  paid: "Paid",
  denied: "Denied",
  abandoned: "Paused",
  expired: "Deadline passed",
};

export function claimStatusLabel(s: string): string {
  return STATUS_LABELS[s] ?? s;
}

const LOCK_REASONS: Record<string, string> = {
  idv_required: "Verify your identity to see full details.",
  plan_required: "Upgrade to Plus, or use your one free full claim, to see full details.",
  idv_name_mismatch: "The name on your ID doesn't match this record's name. Our support team can help.",
  name_needs_support_review: "This matched a former name. Our support team needs to confirm it before showing details.",
  business_not_supported: "Business records can't be unlocked yet.",
  match_not_active: "This record is no longer active.",
};

export function lockReasonText(r: string | null | undefined): string {
  return (r && LOCK_REASONS[r]) || "Details are hidden.";
}

/** "1,234.5" / "$120" / "120.00" → integer cents; null if not a plain non-negative amount.
 * String arithmetic only: no float rounding (e.g. "1.005" is rejected, not rounded). */
export function dollarsToCents(input: string): number | null {
  const t = input.trim().replace(/^\$/, "").replace(/,/g, "");
  const m = /^(\d{1,9})(?:\.(\d{1,2}))?$/.exec(t);
  if (!m) return null;
  return Number(m[1]) * 100 + Number((m[2] ?? "").padEnd(2, "0"));
}
