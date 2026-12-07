import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { FreeClaimDisclosure, freeClaimText } from "@/components/FreeClaimDisclosure";
import { Paywall } from "@/components/Paywall";
import { BANNED } from "./banned";

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

describe("FreeClaimDisclosure (R2)", () => {
  it("renders state-specific text", () => {
    render(<FreeClaimDisclosure state="CA" />);
    expect(screen.getByTestId("free-claim-disclosure")).toHaveTextContent(
      "If this is yours, you can claim it for free directly from the state of CA.",
    );
  });
  it("prefers API-supplied text and has a generic fallback", () => {
    const { rerender } = render(<FreeClaimDisclosure state="CA" text="Server text" />);
    expect(screen.getByRole("note")).toHaveTextContent("Server text");
    rerender(<FreeClaimDisclosure />);
    expect(screen.getByRole("note")).toHaveTextContent(/claim unclaimed property for free directly from the state/);
  });
  it("contains no banned phrases", () => {
    for (const p of BANNED) expect(freeClaimText("NY").toLowerCase()).not.toContain(p);
  });
});

describe("Paywall", () => {
  const base = { state: "CA", disclosureText: null, unlocking: false, onUnlock: () => undefined };
  it("always includes the free-claim disclosure", () => {
    render(<Paywall {...base} lockReason="plan_required" canUseFreeClaim={false} />);
    expect(screen.getByTestId("free-claim-disclosure")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "See Plus" })).toHaveAttribute("href", "/settings/billing");
  });
  it("routes to verification when IDV is required", () => {
    render(<Paywall {...base} lockReason="idv_required" canUseFreeClaim={false} />);
    expect(screen.getByRole("link", { name: "Verify my identity" })).toHaveAttribute("href", "/verify");
    expect(screen.queryByRole("button")).toBeNull();
  });
  it("offers the one free full claim", () => {
    const onUnlock = vi.fn();
    render(<Paywall {...base} onUnlock={onUnlock} lockReason="plan_required" canUseFreeClaim />);
    fireEvent.click(screen.getByRole("button", { name: "Use my free full claim" }));
    expect(onUnlock).toHaveBeenCalledOnce();
  });
});
