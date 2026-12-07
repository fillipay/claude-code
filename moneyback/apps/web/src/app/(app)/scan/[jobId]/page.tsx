"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api, unwrap } from "@/lib/api/client";
import { ErrorNote, PageTitle } from "@/components/ui";

const POLL_MS = 1500;
const MAX_MS = 60_000;

export default function ScanProgress() {
  const { jobId } = useParams<{ jobId: string }>();
  const [started] = useState(() => Date.now());
  const [timedOut, setTimedOut] = useState(false);
  const scan = useQuery({
    queryKey: ["scan", jobId],
    queryFn: async () => unwrap(await api.GET("/v1/scans/{scan_id}", { params: { path: { scan_id: jobId } } })),
    refetchInterval: (q) => {
      const st = q.state.data?.status;
      if (st === "done" || st === "failed" || timedOut) return false;
      return POLL_MS;
    },
  });

  useEffect(() => {
    const t = setTimeout(() => setTimedOut(true), MAX_MS - (Date.now() - started));
    return () => clearTimeout(t);
  }, [started]);

  const s = scan.data;
  const summary = (s?.summary ?? {}) as { likely?: number; possible?: number; states?: string[] };
  return (
    <div className="max-w-2xl">
      <PageTitle>Searching official lists</PageTitle>
      <ErrorNote error={scan.error} />
      {(!s || s.status === "queued" || s.status === "running") && !timedOut && (
        <p role="status" aria-live="polite" className="card">
          Searching state unclaimed-property lists… this usually takes a few seconds.
        </p>
      )}
      {timedOut && s?.status !== "done" && s?.status !== "failed" && (
        <p role="status" className="card">
          This is taking longer than usual. We&apos;ll email you when it finishes. <Link href="/dashboard">Go to your dashboard</Link>
        </p>
      )}
      {s?.status === "failed" && <p role="alert" className="card">The search hit a problem. Please try again from your dashboard.</p>}
      {/* Live region exists before its content arrives so screen readers announce the result. */}
      <div role="status" aria-live="polite">
        {s?.status === "done" && (
          <div className="card space-y-3">
            <h2 className="text-lg font-semibold">Search complete</h2>
            <p data-testid="scan-summary">
              {summary.likely ?? 0} likely and {summary.possible ?? 0} possible matches
              {summary.states?.length ? ` in ${summary.states.join(", ")}` : ""}.
            </p>
            <Link href="/matches" className="btn-primary">
              See my matches
            </Link>
          </div>
        )}
      </div>
    </div>
  );
}
