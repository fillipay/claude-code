/**
 * Local/dev-only helpers that stand in for Clerk/Stripe hosted pages (ADR-0005).
 * The API only mounts /v1/dev in local/test environments.
 */
import { API_BASE, ApiError } from "./api/client";
import { getToken } from "./auth";

async function post<T>(path: string, body: unknown): Promise<T> {
  const token = getToken();
  const res = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: JSON.stringify(body),
  });
  const data = (await res.json().catch(() => ({}))) as Record<string, unknown>;
  if (!res.ok) throw new ApiError({ title: String(data.title ?? "Request failed"), status: res.status, detail: data.detail as string | undefined });
  return data as T;
}

export const devLogin = (email: string, role = "user", mfa = false) =>
  post<{ token: string; user_id: string }>("/v1/dev/login", { email, role, mfa });

export const devCompleteIdv = (session_id: string, verified_name?: string) =>
  post<{ result: string }>("/v1/dev/idv/complete", { session_id, outcome: "verified", verified_name });

export const devCompleteCheckout = (session_id: string, plan: string) =>
  post<{ result: string }>("/v1/dev/checkout/complete", { session_id, plan });
