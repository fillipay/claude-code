"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState, type FormEvent } from "react";
import { setToken } from "@/lib/auth";
import { devLogin } from "@/lib/dev";
import { api, unwrap } from "@/lib/api/client";
import { ErrorNote } from "@/components/ui";
import { safeNext } from "@/lib/nav";
import { useQueryClient } from "@tanstack/react-query";

function LoginForm() {
  const router = useRouter();
  const next = safeNext(useSearchParams().get("next"));
  const qc = useQueryClient();
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const email = String(new FormData(e.currentTarget as HTMLFormElement).get("email") ?? "");
      const { token } = await devLogin(email.trim().toLowerCase());
      qc.clear();
      setToken(token);
      const me = unwrap(await api.GET("/v1/me"));
      router.push(next ?? (me.profile_complete ? "/dashboard" : "/onboarding"));
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="card mt-6 space-y-4" noValidate>
      <div>
        <label htmlFor="email" className="label">
          Email
        </label>
        <input
          id="email"
          name="email"
          type="email"
          autoComplete="email"
          required
          className="input"
        />
        <p className="mt-1 text-xs text-ink-500">Local development sign-in. Use an @example.com address.</p>
      </div>
      <ErrorNote error={error} />
      <button type="submit" className="btn-primary" disabled={busy}>
        {busy ? "Signing in…" : "Continue"}
      </button>
    </form>
  );
}

export default function LoginPage() {
  return (
    <main id="main" className="mx-auto max-w-md px-6 py-16">
      <h1 className="text-2xl font-bold">Sign in to MoneyBack</h1>
      <Suspense>
        <LoginForm />
      </Suspense>
    </main>
  );
}
