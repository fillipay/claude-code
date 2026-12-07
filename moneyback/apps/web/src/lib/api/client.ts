import createClient, { type Middleware } from "openapi-fetch";
import type { paths } from "./schema";
import { getToken } from "../auth";

export const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

const auth: Middleware = {
  onRequest({ request }) {
    const token = getToken();
    if (token) request.headers.set("Authorization", `Bearer ${token}`);
    return request;
  },
};

/** The ONLY way the web app talks to the API (generated from the FastAPI OpenAPI schema). */
export const api = createClient<paths>({ baseUrl: API_BASE });
api.use(auth);

export type FieldError = { loc?: (string | number)[]; msg?: string };
export type Problem = { title: string; status: number; detail?: string; lock_reason?: string; errors?: FieldError[] };

export class ApiError extends Error {
  constructor(public problem: Problem) {
    super(problem.detail ? `${problem.title}: ${problem.detail}` : problem.title);
  }

  /** Human-readable field messages from a 422 (e.g. "amount_paid_cents: must be >= 0"). */
  get fieldMessages(): string[] {
    return (this.problem.errors ?? []).map((e) => {
      const field = (e.loc ?? []).filter((x) => x !== "body").join(".");
      return field ? `${field}: ${e.msg ?? "invalid"}` : (e.msg ?? "invalid");
    });
  }
}

/** Unwraps an openapi-fetch result, throwing ApiError (RFC 9457 problem) on failure. */
export function unwrap<T>(res: { data?: T; error?: unknown; response: Response }): T {
  if (res.error !== undefined || !res.response.ok) {
    const e = (res.error ?? {}) as Partial<Problem>;
    throw new ApiError({
      title: e.title ?? "Request failed",
      status: res.response.status,
      detail: e.detail,
      lock_reason: e.lock_reason,
      errors: Array.isArray(e.errors) ? e.errors : undefined,
    });
  }
  return res.data as T;
}

export function idempotencyKey(): string {
  return typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`;
}

export type Schemas = import("./schema").components["schemas"];
export type Match = Schemas["MatchOut"];
export type Claim = Schemas["ClaimOut"];
export type Settlement = Schemas["SettlementOut"];
export type SettlementDetail = Schemas["SettlementDetailOut"];
export type Me = Schemas["UserOut"];
export type Profile = Schemas["ProfileOut"];
