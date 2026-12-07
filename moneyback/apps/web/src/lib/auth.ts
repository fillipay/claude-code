/**
 * Session token storage.
 * Local/dev: token minted by POST /v1/dev/login (see ADR-0005).
 * Production: replace getToken() with Clerk's `useAuth().getToken()` — the API verifies Clerk JWTs.
 */
const KEY = "mb_session";

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.sessionStorage.getItem(KEY);
}

export function setToken(token: string): void {
  window.sessionStorage.setItem(KEY, token);
}

export function clearToken(): void {
  window.sessionStorage.removeItem(KEY);
}
