import { describe, expect, it } from "vitest";
import { ApiError, idempotencyKey, unwrap } from "@/lib/api/client";
import { clearToken, getToken, setToken } from "@/lib/auth";

describe("api client helpers", () => {
  it("unwraps data on success", () => {
    expect(unwrap({ data: { a: 1 }, response: new Response(null, { status: 200 }) })).toEqual({ a: 1 });
  });
  it("throws ApiError carrying the problem details", () => {
    try {
      unwrap({ error: { title: "Locked", detail: "Verify first", lock_reason: "idv_required" }, response: new Response(null, { status: 403 }) });
      throw new Error("unreachable");
    } catch (e) {
      expect(e).toBeInstanceOf(ApiError);
      expect((e as ApiError).problem).toMatchObject({ status: 403, lock_reason: "idv_required" });
      expect((e as ApiError).message).toBe("Locked: Verify first");
    }
  });
  it("generates unique idempotency keys", () => {
    expect(idempotencyKey()).not.toBe(idempotencyKey());
  });
  it("stores the session token in sessionStorage only", () => {
    expect(getToken()).toBeNull();
    setToken("t1");
    expect(getToken()).toBe("t1");
    expect(window.localStorage.length).toBe(0);
    clearToken();
    expect(getToken()).toBeNull();
  });
});
