import { describe, expect, it } from "vitest";
import { addressSchema, emptyToNull, nameSchema } from "@/lib/schemas";

describe("form schemas", () => {
  it("requires first and last name", () => {
    expect(nameSchema.safeParse({ first_name: "", last_name: "Quillfeather" }).success).toBe(false);
    expect(nameSchema.safeParse({ first_name: "Maya", last_name: "Quillfeather" }).success).toBe(true);
  });
  it("validates state and ZIP and year order", () => {
    expect(addressSchema.safeParse({ city: "Oakland", state: "ca", postal_code: "94601" }).success).toBe(true);
    expect(addressSchema.safeParse({ city: "Oakland", state: "California" }).success).toBe(false);
    expect(addressSchema.safeParse({ city: "Oakland", state: "CA", postal_code: "946" }).success).toBe(false);
    expect(addressSchema.safeParse({ city: "Oakland", state: "CA", from_year: 2017, to_year: 2014 }).success).toBe(false);
  });
  it("uppercases state", () => {
    const r = addressSchema.parse({ city: "Oakland", state: "ca" });
    expect(r.state).toBe("CA");
  });
  it("maps empty strings and NaN to null", () => {
    expect(emptyToNull({ a: "", b: Number.NaN, c: "x", d: 3 })).toEqual({ a: null, b: null, c: "x", d: 3 });
  });
});
