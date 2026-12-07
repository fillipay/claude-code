import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

/**
 * End-to-end smoke: J1 onboarding+scan, J2 match → verify → unlock, J3 claim tracking,
 * J4 settlement questionnaire, billing upgrade, J6 export + delete.
 * Runs against a full local stack booted by scripts/smoke.sh (synthetic data only).
 */

const email = `smoke-${Date.now()}@example.com`;

test.describe.configure({ mode: "serial" });

async function a11y(page: Page, label: string) {
  const res = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
  const bad = res.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(bad.map((v) => `${label}: ${v.id} ${v.nodes.map((n) => `${n.target.join(" ")} ${n.failureSummary ?? ""}`).join(" | ")}`)).toEqual([]);
}

async function login(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page).not.toHaveURL(/\/login/);
}

test("landing page is accessible and states claiming is free", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.getByText("Claiming from the state is always free")).toBeVisible();
  await a11y(page, "landing");
});

test("J1: sign up, build a profile, scan, and see matches with the disclosure", async ({ page }) => {
  await login(page);
  await expect(page).toHaveURL(/\/onboarding/);
  await a11y(page, "onboarding");

  await page.getByLabel("First name").fill("Maya");
  await page.getByLabel("Middle name or initial (optional)").fill("R");
  await page.getByLabel("Last name").fill("Quillfeather");
  await page.getByLabel(/I agree to the Terms/).check();
  await page.getByRole("button", { name: "Continue" }).click();

  await expect(page.getByRole("heading", { name: "Other names you have used" })).toBeVisible();
  await page.getByRole("button", { name: "Continue" }).click();

  await expect(page.getByRole("heading", { name: "Where have you lived?" })).toBeVisible();
  await page.getByLabel("Street address").fill("742 Elm St");
  await page.getByLabel("City").fill("Oakland");
  await page.getByLabel("State (2 letters)").fill("CA");
  await page.getByLabel("ZIP code").fill("94601");
  await page.getByLabel("From year").fill("2014");
  await page.getByLabel("To year").fill("2017");
  await page.getByRole("button", { name: "Add address" }).click();
  await expect(page.getByTestId("address-list")).toContainText("Oakland");
  // Review fix: an address with blank years (and no street) must be accepted.
  await page.getByLabel("City").fill("Austin");
  await page.getByLabel("State (2 letters)").fill("TX");
  await page.getByRole("button", { name: "Add address" }).click();
  await expect(page.getByTestId("address-list")).toContainText("Austin");
  await page.getByRole("button", { name: "Continue" }).click();

  await page.getByLabel("Name").fill("Example Savings Bank");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByText("Example Savings Bank")).toBeVisible();
  await page.getByRole("button", { name: "Continue" }).click();

  await page.getByRole("button", { name: "Start my search" }).click();
  await expect(page).toHaveURL(/\/scan\//);
  await expect(page.getByTestId("scan-summary")).toBeVisible({ timeout: 45_000 });
  await expect(page.getByTestId("scan-summary")).toContainText(/[1-9]\d* likely/);
  await page.getByRole("link", { name: "See my matches" }).click();

  await expect(page).toHaveURL(/\/matches$/);
  await expect(page.getByTestId("free-claim-disclosure").first()).toContainText("claim it for free directly from the state of CA");
  const rows = page.getByTestId("match-row");
  await expect(rows.first()).toBeVisible();
  expect(await rows.count()).toBeGreaterThanOrEqual(2);
  // Locked list must not leak holder names (redaction happens server-side).
  await expect(page.getByText("Example Savings Bank")).toHaveCount(0);
  await a11y(page, "matches");
});

test("J2: open a likely match, verify identity, unlock with the free claim, mark it mine", async ({ page }) => {
  await login(page);
  await page.goto("/matches");
  await page.getByTestId("match-row").filter({ hasText: "Likely match" }).first().getByRole("link", { name: "View details" }).click();
  await expect(page).toHaveURL(/\/matches\/[0-9a-f-]+$/);
  const matchUrl = page.url();
  await expect(page.getByTestId("free-claim-disclosure").first()).toBeVisible();
  await expect(page.getByTestId("property-id")).toHaveText("Hidden");
  await expect(page.getByText("Verify your identity to see full details.")).toBeVisible();
  await a11y(page, "match-locked");

  await page.getByRole("link", { name: "Verify my identity" }).click();
  await page.getByRole("button", { name: "Start verification" }).click();
  await expect(page).toHaveURL(/fake_session=/);
  await expect(page.getByLabel("Name on ID (simulated)")).toHaveValue("Maya Quillfeather");
  await page.getByRole("button", { name: "Complete verification" }).click();
  await expect(page.getByTestId("idv-status")).toBeVisible();

  await page.goto(matchUrl);
  await page.getByRole("button", { name: "Use my free full claim" }).click();
  await expect(page.getByTestId("property-id")).toHaveText(/^CA-DEMO-000[12]$/);
  await expect(page.getByText("View this record on the official state site")).toBeVisible();

  await page.getByRole("button", { name: "Yes, it's mine" }).click();
  await expect(page.getByRole("button", { name: "Yes, it's mine" })).toHaveAttribute("aria-pressed", "true");
  await a11y(page, "match-unlocked");
});

test("J3: start a claim, work the checklist, and record that I submitted it myself", async ({ page }) => {
  await login(page);
  await page.goto("/matches");
  await page.getByTestId("match-row").filter({ hasText: "You said it's yours" }).getByRole("link", { name: "View details" }).click();
  await page.getByRole("button", { name: "Start my claim" }).click();
  await expect(page).toHaveURL(/\/claims\/[0-9a-f-]+$/);
  await expect(page.getByTestId("claim-status")).toContainText("Started");
  await expect(page.getByTestId("free-claim-disclosure")).toBeVisible();
  await expect(page.getByText("Details to copy into the official form")).toBeVisible();
  await expect(page.getByText(/CA-DEMO-000[12]/)).toBeVisible();

  const boxes = page.getByRole("checkbox");
  if ((await boxes.count()) > 0) {
    await boxes.first().click();
    await expect(boxes.first()).toBeChecked();
  }
  await a11y(page, "claim");

  await page.getByLabel(/Claim or confirmation number/).fill("SMOKE-REF-1");
  await page.getByRole("button", { name: "I submitted it" }).click();
  await page.getByRole("button", { name: "Yes, I submitted it" }).click();
  await expect(page.getByTestId("claim-status")).toContainText("You submitted it");
  await expect(page.getByText(/You submitted it \(you\)/)).toBeVisible();

  // Review fix: amounts are parsed exactly; junk is explained, not silently ignored.
  await page.getByLabel("Amount received ($)").fill("1.005");
  await expect(page.getByText("Enter an amount like 120 or 120.50")).toBeVisible();
  await expect(page.getByRole("button", { name: "I got paid" })).toBeDisabled();
  await page.getByLabel("Amount received ($)").fill("120.00");
  await page.getByRole("button", { name: "I got paid" }).click();
  await expect(page.getByTestId("claim-status")).toContainText("Paid");

  await page.goto("/claims");
  await expect(page.getByTestId("claim-row")).toHaveCount(1);
});

test("J4: answer a settlement questionnaire and get an eligibility result", async ({ page }) => {
  await login(page);
  await page.goto("/settlements");
  const first = page.getByTestId("settlement-row").first();
  await expect(first).toBeVisible();
  await first.getByRole("link").click();
  await expect(page).toHaveURL(/\/settlements\/[a-z0-9-]+$/);
  await a11y(page, "settlement");
  const groups = page.locator("fieldset");
  const n = await groups.count();
  expect(n).toBeGreaterThan(0);
  for (let i = 0; i < n; i++) await groups.nth(i).getByLabel("Yes").check();
  await page.getByRole("button", { name: "Check my answers" }).click();
  const result = page.getByTestId("eligibility-result");
  await expect(result).toBeVisible();
  await expect(result).toHaveAttribute("data-result", /eligible|likely_proof_needed/);
  await page.getByRole("button", { name: "Track this claim" }).click();
  await expect(page).toHaveURL(/\/claims\//);
  await expect(page.getByTestId("claim-status")).toContainText("Started");
});

test("billing: upgrade to Plus through the (fake) hosted checkout", async ({ page }) => {
  await login(page);
  await page.goto("/settings/billing");
  await expect(page.getByTestId("plan")).toHaveText("Free");
  await expect(page.getByTestId("free-claim-disclosure")).toBeVisible();
  await page.getByRole("button", { name: "Get Plus monthly" }).click();
  await expect(page).toHaveURL(/\/dev\/checkout/);
  await page.getByRole("button", { name: "Complete test payment" }).click();
  await expect(page).toHaveURL(/status=success/);
  await expect(page.getByTestId("plan")).toHaveText("Plus");

  await page.goto("/matches");
  const rows = page.getByTestId("match-row");
  await expect(rows.first()).toBeVisible();
  // Plus + verified: no paywall on the second likely match either.
  await rows.filter({ hasText: "Likely match" }).last().getByRole("link", { name: "View details" }).click();
  await expect(page.getByTestId("property-id")).not.toHaveText("Hidden");
});

test("J6: request a data export, then delete the account", async ({ page }) => {
  await login(page);
  await page.goto("/settings");
  await page.getByRole("button", { name: "Request my data" }).click();
  await expect(page.getByTestId("export-status")).toBeVisible();
  await a11y(page, "settings");

  await page.getByLabel("Confirmation").fill("DELETE");
  await page.getByRole("button", { name: "Delete my account" }).click();
  await expect(page).toHaveURL(/\/\?deleted=1$/);

  // Signing in again with the same email starts from scratch.
  await login(page);
  await expect(page).toHaveURL(/\/onboarding/);
  await expect(page.getByLabel("First name")).toHaveValue("");
});

test("sign-in ignores off-site next= targets", async ({ page }) => {
  await page.goto("/login?next=" + encodeURIComponent("//evil.example/steal"));
  await page.getByLabel("Email").fill(`redirect-${Date.now()}@example.com`);
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page).toHaveURL(/^http:\/\/localhost:\d+\/onboarding/);
});

test("signing out clears data before the next person signs in", async ({ page }) => {
  const first = `shared-a-${Date.now()}@example.com`;
  await page.goto("/login");
  await page.getByLabel("Email").fill(first);
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByLabel("First name").fill("Maya");
  await page.getByLabel("Last name").fill("Quillfeather");
  await page.getByLabel(/I agree to the Terms/).check();
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("heading", { name: "Other names you have used" })).toBeVisible();

  await page.getByRole("button", { name: "Sign out" }).click();
  await page.getByRole("link", { name: "Sign in" }).click(); // client-side navigation, same JS heap
  await page.getByLabel("Email").fill(`shared-b-${Date.now()}@example.com`);
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page).toHaveURL(/\/onboarding/);
  await expect(page.getByLabel("First name")).toHaveValue("");
  await expect(page.getByLabel(/I agree to the Terms/)).toBeVisible();
});

test("unauthenticated users are sent to sign in", async ({ page }) => {
  await page.goto("/settings/billing?status=success");
  await expect(page).toHaveURL(/\/login\?next=%2Fsettings%2Fbilling%3Fstatus%3Dsuccess/);
});
