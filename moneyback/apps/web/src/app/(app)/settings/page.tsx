"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, idempotencyKey, unwrap } from "@/lib/api/client";
import { clearToken } from "@/lib/auth";
import { useMe } from "@/lib/hooks";
import { ErrorNote, Loading, PageTitle } from "@/components/ui";

type Prefs = { email_new_matches: boolean; email_deadlines: boolean; email_marketing: boolean; sms_enabled: boolean };

export default function Settings() {
  const router = useRouter();
  const qc = useQueryClient();
  const me = useMe();
  const prefs = useQuery({ queryKey: ["prefs"], queryFn: async () => unwrap(await api.GET("/v1/me/notification-prefs")) });
  const save = useMutation({
    mutationFn: async (p: Prefs) => unwrap(await api.PUT("/v1/me/notification-prefs", { body: p })),
    // Optimistic, and each toggle builds on the latest cached prefs, so quick successive toggles
    // don't overwrite each other with stale values.
    onMutate: (p) => qc.setQueryData(["prefs"], p),
    onError: () => void qc.invalidateQueries({ queryKey: ["prefs"] }),
  });
  const toggle = (k: keyof Prefs, v: boolean) => {
    const cur = qc.getQueryData<Prefs>(["prefs"]);
    if (cur) save.mutate({ ...cur, [k]: v });
  };
  const exp = useMutation({
    mutationFn: async () => unwrap(await api.POST("/v1/me/export", { headers: { "Idempotency-Key": idempotencyKey() } })),
  });
  const [confirmText, setConfirmText] = useState("");
  const del = useMutation({
    mutationFn: async () => unwrap(await api.POST("/v1/me/delete")),
    onSuccess: () => {
      clearToken();
      qc.clear();
      router.push("/?deleted=1");
    },
  });

  if (me.isLoading || prefs.isLoading) return <Loading />;
  const p = prefs.data;
  const toggles: [keyof Prefs, string][] = [
    ["email_new_matches", "Email me when new matches are found"],
    ["email_deadlines", "Email me about claim and settlement deadlines"],
    ["email_marketing", "Occasional product news"],
  ];
  return (
    <div className="max-w-2xl space-y-5">
      <PageTitle sub={me.data?.email}>Settings</PageTitle>
      <ErrorNote error={save.error ?? exp.error ?? del.error} />

      <section className="card space-y-2" aria-labelledby="profile-h">
        <h2 id="profile-h" className="font-semibold">
          Profile
        </h2>
        <p className="text-sm text-ink-700">Profile completeness: {me.data?.completeness_score}%</p>
        <Link href="/onboarding">Edit names and addresses</Link>
      </section>

      <section className="card space-y-2" aria-labelledby="plan-h">
        <h2 id="plan-h" className="font-semibold">
          Plan and verification
        </h2>
        <p className="text-sm">
          Plan: {me.data?.plan === "free" ? "Free" : "Plus"} · Identity: {me.data?.idv_status === "verified" ? "verified" : "not verified"}
        </p>
        <div className="flex gap-3">
          <Link href="/settings/billing">Plan and billing</Link>
          {me.data?.idv_status !== "verified" && <Link href="/verify">Verify identity</Link>}
        </div>
      </section>

      {p && (
        <section className="card space-y-2" aria-labelledby="notif-h">
          <h2 id="notif-h" className="font-semibold">
            Notifications
          </h2>
          {toggles.map(([k, label]) => (
            <label key={k} className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={p[k]} onChange={(e) => toggle(k, e.target.checked)} />
              {label}
            </label>
          ))}
        </section>
      )}

      <section className="card space-y-2" aria-labelledby="export-h">
        <h2 id="export-h" className="font-semibold">
          Download your data
        </h2>
        <p className="text-sm text-ink-700">We&apos;ll email you a link to download everything we hold about you. The link expires after 24 hours.</p>
        {exp.isSuccess ? (
          <p role="status" data-testid="export-status">
            Your export is being prepared. Check your email.
          </p>
        ) : (
          <button type="button" className="btn-secondary" onClick={() => exp.mutate()} disabled={exp.isPending}>
            Request my data
          </button>
        )}
      </section>

      <section className="card space-y-2 border-red-200" aria-labelledby="delete-h">
        <h2 id="delete-h" className="font-semibold text-red-800">
          Delete my account
        </h2>
        <p className="text-sm text-ink-700">
          This permanently deletes your profile, matches and claim tracking. Claims you filed with a state or settlement are not
          affected. Type DELETE to confirm.
        </p>
        <label htmlFor="confirm-delete" className="label">
          Confirmation
        </label>
        <input id="confirm-delete" className="input max-w-xs" value={confirmText} onChange={(e) => setConfirmText(e.target.value)} />
        <button type="button" className="btn bg-red-700 text-white hover:bg-red-800" disabled={confirmText !== "DELETE" || del.isPending} onClick={() => del.mutate()}>
          Delete my account
        </button>
      </section>
    </div>
  );
}
