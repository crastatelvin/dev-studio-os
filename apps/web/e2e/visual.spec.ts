import { expect, test } from "@playwright/test";
import { mockStudio } from "./fixtures";

const SCREENS = [
  { name: "flow-board", path: "/", ready: ".lane" },
  { name: "review-cockpit", path: "/t/ticket-1", ready: ".cockpit .column" },
  { name: "escalation-inbox", path: "/inbox", ready: ".escalation" },
  { name: "team-eval-lab", path: "/team", ready: ".maker-checker" },
  { name: "trust-telemetry", path: "/metrics", ready: ".chain" },
] as const;

test.describe("visual regression", () => {
  for (const screen of SCREENS) {
    test(`${screen.name} snapshot`, async ({ page }) => {
      await mockStudio(page);
      await page.goto(screen.path);
      await expect(page.locator(screen.ready).first()).toBeVisible();
      await page.waitForTimeout(150);
      await expect(page).toHaveScreenshot(`${screen.name}.png`, {
        animations: "disabled",
        maxDiffPixelRatio: 0.02,
        mask: [page.locator(".live-pill")],
      });
    });
  }

  test("notification overlay snapshot", async ({ page }) => {
    await mockStudio(page);
    await page.goto("/");
    await page.getByRole("button", { name: /Notifications/ }).click();
    await expect(page.getByRole("dialog", { name: "Notifications" })).toBeVisible();
    await expect(page).toHaveScreenshot("notification-overlay.png", {
      animations: "disabled",
      maxDiffPixelRatio: 0.02,
      mask: [page.locator(".live-pill")],
    });
  });
});
