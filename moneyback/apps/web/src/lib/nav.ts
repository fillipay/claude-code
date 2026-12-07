/** Only same-origin app paths are allowed as post-login destinations (no open redirect). */
export function safeNext(next: string | null | undefined): string | null {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.startsWith("/\\")) return null;
  try {
    const u = new URL(next, "https://app.invalid");
    if (u.origin !== "https://app.invalid") return null;
    return u.pathname + u.search + u.hash;
  } catch {
    return null;
  }
}
