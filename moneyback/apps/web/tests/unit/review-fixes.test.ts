import { describe, expect, it } from "vitest";
import { ApiError, unwrap } from "@/lib/api/client";
import { dollarsToCents } from "@/lib/format";
import { safeNext } from "@/lib/nav";
import { addressSchema } from "@/lib/schemas";

describe("address years (review: blank years blocked onboarding)", () => {
  it("accepts blank or whitespace years as not given", () => {
    const r = addressSchema.safeParse({ city: "Oakland", state: "CA", from_year: "", to_year: "  " });
    expect(r.success).toBe(true);
    if (r.success) expect([r.data.from_year, r.data.to_year]).toEqual([undefined, undefined]);
  });
  it("parses typed years and rejects junk with a clear message", () => {
    expect(addressSchema.parse({ city: "Oakland", state: "CA", from_year: "2014", to_year: "2017" }).from_year).toBe(2014);
    const bad = addressSchema.safeParse({ city: "Oakland", state: "CA", from_year: "abc" });
    expect(bad.success).toBe(false);
    if (!bad.success) expect(bad.error.issues[0]?.message).toBe("Use a 4-digit year");
    expect(addressSchema.safeParse({ city: "Oakland", state: "CA", from_year: "2017", to_year: "2014" }).success).toBe(false);
  });
});

describe("safeNext (review: open redirect after login)", () => {
  it.each(["//evil.example", "/\\evil.example", "https://evil.example", "javascript:alert(1)", "", null])(
    "rejects %s",
    (v) => expect(safeNext(v as string | null)).toBeNull(),
  );
  it("keeps same-origin paths with query", () => {
    expect(safeNext("/verify?fake_session=vs_1")).toBe("/verify?fake_session=vs_1");
    expect(safeNext("/matches")).toBe("/matches");
  });
});

describe("dollarsToCents (review: float rounding and junk input)", () => {
  it.each([
    ["120", 12000],
    ["120.5", 12050],
    ["$1,200.05", 120005],
    ["0.07", 7],
  ])("%s → %d", (input, cents) => expect(dollarsToCents(input)).toBe(cents));
  it.each([" ", "", "-5", "1.005", "1e3", "abc", "12.3.4"])("rejects %j", (input) =>
    expect(dollarsToCents(input)).toBeNull(),
  );
});

describe("ApiError keeps 422 field details (review: messages were lost)", () => {
  it("exposes readable field messages", () => {
    try {
      unwrap({
        error: { title: "Validation failed", errors: [{ loc: ["body", "amount_paid_cents"], msg: "must be >= 0" }] },
        response: new Response(null, { status: 422 }),
      });
    } catch (e) {
      expect((e as ApiError).fieldMessages).toEqual(["amount_paid_cents: must be >= 0"]);
      return;
    }
    throw new Error("expected ApiError");
  });
});
