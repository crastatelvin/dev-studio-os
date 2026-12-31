import { expect, test } from "@playwright/test";
import { mockStudio } from "./fixtures";

test.beforeEach(async ({ page }) => {
  await mockStudio(page);
});

test("J/K moves inbox selection and 1/2/3 jump between screens", async ({ page }) => {
  await page.goto("/inbox");
  const cards = page.locator(".escalation");
  await expect(cards).toHaveCount(2);
  await expect(cards.nth(0)).toHaveAttribute("data-selected", "true");

  await page.keyboard.press("j");
  await expect(cards.nth(0)).toHaveAttribute("data-selected", "false");
  await expect(cards.nth(1)).toHaveAttribute("data-selected", "true");

  await page.keyboard.press("j");
  await expect(cards.nth(1)).toHaveAttribute("data-selected", "true");

  await page.keyboard.press("k");
  await expect(cards.nth(0)).toHaveAttribute("data-selected", "true");

  await page.keyboard.press("3");
  await expect(page).toHaveURL(/\/metrics$/);
  await expect(page.locator(".chain")).toBeVisible();

  await page.keyboard.press("2");
  await expect(page).toHaveURL(/\/inbox$/);
  await expect(page.locator(".escalation")).toHaveCount(2);

  await page.keyboard.press("1");
  await expect(page).toHaveURL(/\/$/);
  await expect(page.locator(".wip-meter")).toBeVisible();
});

test("clicking an inbox option answers the escalation", async ({ page }) => {
  await page.addInitScript(() => window.localStorage.setItem("studio.humanToken", "local-token"));
  let answered = false;
  await page.route("**/api/v1/escalations/*/answer", async (route) => {
    answered = true;
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ id: "esc-1", status: "answered" }),
    });
  });
  await page.goto("/inbox");
  await page.locator(".escalation button").first().click();
  await expect.poll(() => answered).toBe(true);
});

test("mod+K quick jump opens a ticket cockpit", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator(".wip-meter")).toBeVisible();
  await page.keyboard.press("Control+k");
  const dialog = page.getByRole("dialog", { name: "Quick jump" });
  await expect(dialog).toBeVisible();
  await page.getByPlaceholder("Jump to a ticket…").fill("pagination");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/t\/ticket-1$/);
  await expect(page.locator(".column.spec")).toContainText("Add pagination helper");
});
