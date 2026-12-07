import type { ReactNode } from "react";
import { ApiError } from "@/lib/api/client";

export function ErrorNote({ error }: { error: unknown }) {
  if (!error) return null;
  const msg = error instanceof ApiError ? error.message : "Something went wrong. Please try again.";
  const fields = error instanceof ApiError ? error.fieldMessages : [];
  return (
    <div role="alert" className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-800">
      <p>{msg}</p>
      {fields.length > 0 && (
        <ul className="mt-1 list-disc pl-5">
          {fields.map((f) => (
            <li key={f}>{f}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function TierBadge({ tier }: { tier: string }) {
  const cls = tier === "likely" ? "bg-brand-100 text-brand-900" : "bg-amber-100 text-amber-900";
  return <span className={`badge ${cls}`}>{tier === "likely" ? "Likely match" : "Possible match"}</span>;
}

export function PageTitle({ children, sub }: { children: ReactNode; sub?: ReactNode }) {
  return (
    <div className="mb-6">
      <h1 className="text-2xl font-bold">{children}</h1>
      {sub && <p className="mt-1 text-ink-700">{sub}</p>}
    </div>
  );
}

export function Loading() {
  return (
    <p role="status" className="text-ink-500">
      Loading…
    </p>
  );
}
