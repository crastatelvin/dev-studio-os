import { expect, test, type Page } from "@playwright/test";
import { mockStudio } from "./fixtures";

async function withToken(page: Page): Promise<void> {
  await page.addInitScript(() => {
    window.localStorage.setItem("studio.humanToken", "e2e-operator-token");
  });
}

test.describe("enterprise Phase 4", () => {
  test("bulk move previews selected tickets and reports results", async ({ page }) => {
    await withToken(page);
    await mockStudio(page);
    await page.goto("/");
    await expect(page.locator(".lane").first()).toBeVisible();
    await page.getByRole("checkbox", { name: /Select Add pagination helper/ }).check();
    const bulk = page.getByRole("region", { name: "Bulk actions" });
    await expect(bulk).toBeVisible();
    await expect(bulk).toContainText("1 selected");
    await bulk.getByPlaceholder("Why these tickets move").fill("Reviewed on the floor");
    const request = page.waitForRequest((req) => req.url().endsWith("/api/v1/tickets/bulk") && req.method() === "POST");
    await bulk.getByRole("button", { name: "Preview and move" }).click();
    await request;
    await expect(page.getByRole("status")).toContainText("Applied 1, skipped 0");
  });

  test("reviewer claims the review and asks the cited evidence assistant", async ({ page }) => {
    await withToken(page);
    await mockStudio(page);
    await page.goto("/t/ticket-1");
    await expect(page.locator(".cockpit .column").first()).toBeVisible();

    const claimRequest = page.waitForRequest((req) => req.url().endsWith("/tickets/ticket-1/claim") && req.method() === "POST");
    await page.getByRole("button", { name: "Claim review" }).click();
    await claimRequest;

    await page.getByPlaceholder("What did the checks prove?").fill("Are the checks green?");
    const assistantRequest = page.waitForRequest((req) => req.url().endsWith("/tickets/ticket-1/assistant") && req.method() === "POST");
    await page.getByRole("button", { name: "Ask", exact: true }).click();
    await assistantRequest;
    await expect(page.locator(".assistant-answer")).toContainText("Evidence shows two passing checks.");
    await expect(page.locator(".assistant-answer")).toContainText("pytest-acceptance");
  });

  test("settings expose policy, routing, and governance controls", async ({ page }) => {
    await withToken(page);
    await mockStudio(page);
    await page.goto("/settings");
    await expect(page.getByRole("heading", { name: "Policy studio" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Notification routing" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Evidence governance" })).toBeVisible();

    await page.getByPlaceholder("Review waits to Slack").fill("Review waits to Slack");
    await page.getByPlaceholder("#studio-alerts").fill("#studio-alerts");
    await page.getByRole("button", { name: "Add routing rule" }).click();
    await expect(page.getByText("Routing rule saved.")).toBeVisible();
  });

  test("eval campaigns can be created and run explicitly", async ({ page }) => {
    await withToken(page);
    await mockStudio(page);
    await page.goto("/team");
    await expect(page.getByRole("heading", { name: "Eval campaigns" })).toBeVisible();
    await page.getByPlaceholder("Weekly frontier check").fill("Weekly frontier check");
    await page.getByRole("button", { name: "Create campaign" }).click();
    await expect(page.getByText("Weekly frontier check")).toBeVisible();
  });

  test("offline mode shows read-only reconnect banner", async ({ page }) => {
    await withToken(page);
    await mockStudio(page);
    await page.goto("/");
    await expect(page.locator(".lane").first()).toBeVisible();
    await page.evaluate(() => window.dispatchEvent(new Event("offline")));
    await expect(page.locator(".offline-banner")).toContainText("Offline — read-only.");
    await expect(page.locator(".offline-banner")).toContainText("Reconnect to act.");
  });
});
