import { describe, expect, it } from "vitest";
import { claimStatusLabel, daysUntil, formatCents, formatDate, lockReasonText, propertyLabel } from "@/lib/format";

describe("format", () => {
  it("formats integer cents as dollars", () => {
    expect(formatCents(123456)).toBe("$1,234.56");
    expect(formatCents(0)).toBe("$0.00");
    expect(formatCents(null)).toBe("Amount not listed");
  });
  it("formats UTC timestamps in the given timezone", () => {
    expect(formatDate("2026-03-01T03:00:00Z", "America/Los_Angeles")).toBe("February 28, 2026");
    expect(formatDate(null)).toBe("");
  });
  it("counts days until a deadline", () => {
    expect(daysUntil("2026-01-11T00:00:00Z", new Date("2026-01-01T00:00:00Z"))).toBe(10);
    expect(daysUntil(undefined)).toBeNull();
  });
  it("labels types, statuses and lock reasons with safe fallbacks", () => {
    expect(propertyLabel("uncashed_check")).toBe("Uncashed check");
    expect(propertyLabel("weird")).toBe("Other property");
    expect(claimStatusLabel("submitted_by_user")).toBe("You submitted it");
    expect(lockReasonText("idv_required")).toMatch(/Verify your identity/);
    expect(lockReasonText(undefined)).toBe("Details are hidden.");
  });
});
