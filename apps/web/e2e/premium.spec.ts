import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { mockStudio } from "./fixtures";

async function withToken(page: Page): Promise<void> {
  await page.addInitScript(() => {
    window.localStorage.setItem("studio.humanToken", "e2e-operator-token");
  });
}

test.describe("premium foundation", () => {
  test("workspace menu switches the active repository", async ({ page }) => {
    await mockStudio(page);
    await page.goto("/");
    await expect(page.locator(".lane").first()).toBeVisible();

    const workspace = page.getByRole("button", { name: /Workspace All repositories/i });
    await workspace.click();
    await page.getByRole("menuitemradio", { name: /Atlas web/ }).click();

    await expect(page.getByRole("button", { name: /Workspace Atlas web/i })).toBeVisible();
    await expect(page.locator(".breadcrumbs")).toContainText("Atlas web");

    await page.reload();
    await expect(page.getByRole("button", { name: /Workspace Atlas web/i })).toBeVisible();
  });

  test("sign-in unlocks human controls and pause/resume", async ({ page }) => {
    await mockStudio(page);
    await page.goto("/settings");
    await expect(page.locator(".settings-card").first()).toBeVisible();
    await expect(page.locator("main")).toContainText("Read-only viewer");

    await page.getByRole("button", { name: "Sign in to act" }).click();
    const authDialog = page.getByRole("dialog", { name: "Sign in to act" });
    await expect(authDialog).toBeVisible();
    await authDialog.locator("input[type='password']").fill("operator-token");
    await authDialog.getByRole("button", { name: "Sign in" }).click();
    await expect(authDialog).toBeHidden();
    await expect(page.locator("main")).toContainText("Dev Crasta");

    const hold = page.getByRole("button", { name: "Hold to halt" });
    await hold.focus();
    await page.keyboard.press("Enter");
    const haltDialog = page.getByRole("dialog", { name: "Pause the studio" });
    await expect(haltDialog).toBeVisible();
    await haltDialog.locator("textarea").fill("Cost review before the next batch");
    await haltDialog.getByRole("button", { name: "Pause studio" }).click();
    await expect(haltDialog).toBeHidden();
    await expect(page.locator(".halt-banner")).toContainText("Studio paused.");
    await expect(page.locator(".halt-banner")).toContainText("Cost review before the next batch");

    await page.getByRole("button", { name: "Resume studio" }).first().click();
    const resumeDialog = page.getByRole("dialog", { name: "Resume the studio" });
    await expect(resumeDialog).toBeVisible();
    await resumeDialog.locator("textarea").fill("Budget reviewed");
    await resumeDialog.getByRole("button", { name: "Resume studio" }).click();
    await expect(resumeDialog).toBeHidden();
    await expect(page.locator(".halt-banner")).toHaveCount(0);
  });

  test("new ticket dialog creates a ticket and starts it", async ({ page }) => {
    await withToken(page);
    await mockStudio(page);
    await page.goto("/");
    await expect(page.locator(".lane").first()).toBeVisible();

    await page.getByRole("button", { name: "New ticket" }).click();
    const dialog = page.getByRole("dialog", { name: "New ticket" });
    await expect(dialog).toBeVisible();
    await dialog.locator("select").first().selectOption("repo-2");
    await dialog.getByPlaceholder(/e.g. Add a dark-mode/).fill("Add an export button");
    await dialog.getByPlaceholder(/What does done look like/).fill("Export the current board as CSV.");

    const createRequest = page.waitForRequest((request) =>
      request.url().endsWith("/api/v1/tickets") && request.method() === "POST",
    );
    const transitionRequest = page.waitForRequest((request) =>
      request.url().endsWith("/transition") && request.method() === "POST",
    );
    await dialog.getByRole("button", { name: "Create & start" }).click();
    const created = await createRequest;
    expect(created.headers()["idempotency-key"]).toBeTruthy();
    expect(created.postDataJSON()).toMatchObject({
      repo_id: "repo-2",
      title: "Add an export button",
    });
    expect((await transitionRequest).postDataJSON()).toMatchObject({ to: "SPEC_DRAFTING" });
    await expect(dialog).toBeHidden();
  });

  test("API failure surfaces an honest banner", async ({ page }) => {
    await mockStudio(page, { healthFail: true });
    await page.goto("/");
    await expect(page.locator(".global-banner.error-banner")).toContainText("Studio API unreachable.");
  });

  test("preferences survive reload and reset cleanly", async ({ page }) => {
    await mockStudio(page);
    await page.goto("/settings");
    await expect(page.locator(".settings-card").first()).toBeVisible();

    await page.getByRole("button", { name: "Compact" }).click();
    await page.getByRole("button", { name: "Reduce motion" }).click();
    await page.getByRole("button", { name: "Collapse sidebar" }).click();
    await page.reload();
    await expect(page.locator(".settings-card").first()).toBeVisible();
    await expect(page.locator("html")).toHaveAttribute("data-density", "compact");
    await expect(page.locator("html")).toHaveAttribute("data-motion", "reduced");
    await expect(page.locator(".app-shell")).toHaveClass(/is-collapsed/);

    await page.getByRole("button", { name: "Reset preferences" }).click();
    await page.reload();
    await expect(page.locator("html")).toHaveAttribute("data-density", "comfortable");
    await expect(page.locator(".app-shell")).not.toHaveClass(/is-collapsed/);
  });

  test("empty workspace redirects to onboarding without a dead end", async ({ page }) => {
    await mockStudio(page, { emptyRepos: true });
    await page.goto("/");
    await expect(page).toHaveURL(/\/onboarding$/);
    await expect(page.getByRole("heading", { name: "Set up the studio" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Add repository" })).toBeVisible();
  });

  test("a forbidden action opens the sign-in gate", async ({ page }) => {
    await withToken(page);
    await mockStudio(page);
    await page.route("**/api/v1/repositories/repo-1", (route) =>
      route.fulfill({
        status: 403,
        contentType: "application/json",
        body: JSON.stringify({ code: "studio.forbidden", message: "Human approval required" }),
      }),
    );
    await page.goto("/repositories");
    await expect(page.locator(".repo-card").first()).toBeVisible();
    await page.getByRole("button", { name: "Limits" }).first().click();
    const limits = page.getByRole("dialog", { name: /Repository limits/ });
    await limits.getByRole("button", { name: "Save limits" }).click();
    await expect(page.getByRole("dialog", { name: "Sign in to act" })).toBeVisible();
  });

  test("repositories, settings, and onboarding have no blocking axe issues", async ({ page }) => {
    await mockStudio(page);
    for (const path of ["/repositories", "/settings", "/onboarding"]) {
      await page.goto(path);
      await expect(page.locator(".screen").first()).toBeVisible();
      const results = await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
        .analyze();
      const blocking = results.violations.filter(
        (v) => v.impact === "critical" || v.impact === "serious",
      );
      expect(
        blocking.map((v) => ({
          id: v.id,
          impact: v.impact,
          nodes: v.nodes.map((node) => node.target.join(" ")),
        })),
        path,
      ).toEqual([]);
    }
  });

  test("new screens do not overflow at 1440 or 390", async ({ page }) => {
    await mockStudio(page);
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 900 });
      for (const path of ["/repositories", "/settings", "/onboarding"]) {
        await page.goto(path);
        await expect(page.locator(".screen").first()).toBeVisible();
        const overflow = await page.evaluate(
          () => document.documentElement.scrollWidth - window.innerWidth,
        );
        expect(overflow, path + " at " + width + "px").toBeLessThanOrEqual(0);
      }
    }
  });
});
