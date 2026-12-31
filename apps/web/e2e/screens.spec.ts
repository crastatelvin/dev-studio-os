import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { mockStudio } from "./fixtures";

const SCREENS = [
  { name: "Flow Board", path: "/", ready: ".lane" },
  { name: "Review Cockpit", path: "/t/ticket-1", ready: ".cockpit .column" },
  { name: "Escalation Inbox", path: "/inbox", ready: ".escalation" },
  { name: "Team & Eval Lab", path: "/team", ready: ".maker-checker" },
  { name: "DORA & Audit Metrics", path: "/metrics", ready: ".chain" },
] as const;

async function open(page: Page, path: string, ready: string): Promise<void> {
  await mockStudio(page);
  await page.goto(path);
  await expect(page.locator(ready).first()).toBeVisible();
}

test.describe("five flagship screens", () => {
  test("Flow Board renders lanes, WIP meter and ticket cards", async ({ page }) => {
    await open(page, "/", ".lane");
    await expect(page.locator(".lane")).toHaveCount(7);
    await expect(page.locator(".wip-meter")).toHaveText("WIP review load: 1 / 5");
    await expect(page.locator(".wip-meter")).toHaveAttribute("data-wip", "1");
    await expect(page.locator(".card")).toHaveCount(3);
    await expect(page.locator(".card a", { hasText: "Add pagination helper" })).toBeVisible();
    await expect(page.locator(".lock", { hasText: "branch studio/ticket-1-pagination" })).toBeVisible();
  });

  test("Review Cockpit renders spec, locked tests, evidence and trace", async ({ page }) => {
    await open(page, "/t/ticket-1", ".cockpit .column");
    await expect(page.locator(".column.spec")).toContainText("Add pagination helper");
    await expect(page.locator(".column.spec")).toContainText("Add pagination helper to the pager module");
    await expect(page.locator(".diff-text")).toContainText("return rows // page_size");
    await expect(page.locator(".gate-checks")).toContainText("pytest-acceptance: pass (exit 0)");
    await expect(page.locator(".decision[data-decision='approve']")).toBeVisible();
    await expect(page.locator(".pr-link")).toHaveAttribute("href", "https://github.com/acme/demo/pull/7");
    await expect(page.locator(".column.diff")).toContainText("tests/acceptance/ is read-only");
    await expect(page.locator(".column.evidence")).toContainText("Spend: $0.4213 / $2.50");
    await expect(page.locator(".trace-drawer")).toContainText("in 4200 / out 1800 tok");
    await expect(page.locator(".visual-diff")).toBeVisible();
    await expect(page.locator(".visual-diff img")).toHaveCount(2);
    await expect(page.locator(".visual-diff figcaption")).toContainText("4.25% pixels changed");
    const slider = page.locator(".visual-slider");
    await expect(slider).toBeVisible();
    await slider.evaluate((el) => {
      const input = el as HTMLInputElement;
      input.value = "80";
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await expect(page.locator(".visual-after")).toHaveAttribute("style", /80%/);
  });

  test("Review Cockpit renders the diff-tamper warning banner", async ({ page }) => {
    await open(page, "/t/ticket-1", ".cockpit .column");
    const banner = page.locator(".tamper-banner");
    await expect(banner).toBeVisible();
    await expect(banner).toHaveAttribute("role", "alert");
    await expect(banner).toContainText("Tamper detected — sealed test integrity breach");
    await expect(banner).toContainText("Sealed acceptance test was modified during the build.");
    await expect(banner.locator(".tamper-line")).toContainText("assertion removed");
  });

  test("Escalation Inbox lists open questions with option pills", async ({ page }) => {
    await open(page, "/inbox", ".escalation");
    await expect(page.locator(".escalation")).toHaveCount(2);
    await expect(page.locator(".escalation").first()).toContainText("AI recommendation: Reject zero with ValueError");
    await expect(page.locator(".escalation button")).toHaveCount(3);
    await expect(page.locator(".escalation button").first()).toHaveText("1. Reject zero with ValueError");
  });

  test("Team screen shows the cross-family lock, roles and lanes", async ({ page }) => {
    await open(page, "/team", ".maker-checker");
    await expect(page.locator(".maker-checker")).toHaveAttribute("data-ok", "true");
    await expect(page.locator(".roles li")).toHaveCount(5);
    await expect(page.locator(".lane-row")).toHaveCount(2);
    await expect(page.locator(".eval-profile")).toHaveCount(2);
    await expect(page.locator(".eval-profile[data-profile='mock-strong@v1']")).toContainText("Pareto");
    await expect(page.locator(".pareto-chart")).toBeVisible();
  });

  test("Metrics screen shows DORA totals and verified audit chain", async ({ page }) => {
    await open(page, "/metrics", ".chain");
    await expect(page.locator("main")).toContainText("Tickets: 3");
    await expect(page.locator(".chain")).toHaveAttribute("data-ok", "true");
    await expect(page.locator(".chain")).toHaveText("Audit chain verified");
  });
});

test.describe("accessibility gate", () => {
  for (const screen of SCREENS) {
    test(`${screen.name} has zero critical or serious axe violations`, async ({ page }) => {
      await open(page, screen.path, screen.ready);
      const results = await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
        .analyze();
      const blocking = results.violations.filter(
        (v) => v.impact === "critical" || v.impact === "serious",
      );
      expect(
        blocking.map((v) => ({ id: v.id, impact: v.impact, nodes: v.nodes.length })),
      ).toEqual([]);
    });
  }
});

test.describe("visual stability gate", () => {
  test("CLS is exactly 0 on every screen", async ({ page }) => {
    await page.addInitScript(() => {
      (window as unknown as { __cls: number }).__cls = 0;
      new PerformanceObserver((list) => {
        for (const entry of list.getEntries()) {
          const shift = entry as PerformanceEntry & { hadRecentInput?: boolean; value?: number };
          if (!shift.hadRecentInput) {
            (window as unknown as { __cls: number }).__cls += shift.value ?? 0;
          }
        }
      }).observe({ type: "layout-shift", buffered: true });
    });
    await mockStudio(page);
    for (const screen of SCREENS) {
      await page.goto(screen.path);
      await expect(page.locator(screen.ready).first()).toBeVisible();
      await page.waitForTimeout(100);
      const cls = await page.evaluate(() => (window as unknown as { __cls: number }).__cls);
      expect(cls, `CLS on ${screen.path}`).toBe(0);
    }
  });

  test("no horizontal overflow at 1440, 1280 and 390px", async ({ page }) => {
    await mockStudio(page);
    for (const width of [1440, 1280, 390]) {
      await page.setViewportSize({ width, height: 900 });
      for (const screen of SCREENS) {
        await page.goto(screen.path);
        await expect(page.locator(screen.ready).first()).toBeVisible();
        const overflow = await page.evaluate(
          () => document.documentElement.scrollWidth - window.innerWidth,
        );
        expect(overflow, `${screen.path} at ${width}px`).toBeLessThanOrEqual(0);
      }
    }
  });
});

test.describe("Phase 3 exit gate", () => {
  test("timed ticket review flow completes well under 2 minutes", async ({ page }) => {
    const startedAt = Date.now();
    await mockStudio(page);
    await page.goto("/");
    await expect(page.locator(".wip-meter")).toBeVisible();
    await page.locator(".card a", { hasText: "Add pagination helper" }).click();
    await expect(page.locator(".column.spec")).toContainText("Add pagination helper");
    await expect(page.locator(".column.spec")).toContainText("Add pagination helper to the pager module");
    await expect(page.locator(".diff-text")).toContainText("return rows // page_size");
    await expect(page.locator(".gate-checks")).toContainText("pytest-acceptance: pass (exit 0)");
    await expect(page.locator(".decision[data-decision='approve']")).toBeVisible();
    await expect(page.locator(".pr-link")).toHaveAttribute("href", "https://github.com/acme/demo/pull/7");
    await expect(page.locator(".column.diff")).toContainText("tests/acceptance/ is read-only");
    await expect(page.locator(".tamper-banner")).toContainText("Tamper detected");
    await page.locator(".trace-drawer summary").click();
    await expect(page.locator(".trace-drawer")).toContainText("builder");
    const elapsed = Date.now() - startedAt;
    expect(elapsed).toBeLessThan(120_000);
  });
});
