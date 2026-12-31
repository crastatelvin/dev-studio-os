import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type WebSocketRoute } from "@playwright/test";
import { mockStudio, TICKET_DETAIL, TICKETS } from "./fixtures";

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

  test("board filters sync with the URL and survive reload", async ({ page }) => {
    await mockStudio(page);
    await page.goto("/");
    await expect(page.locator(".card")).toHaveCount(3);

    await page.locator('input[aria-label="Search tickets"]').fill("pagination");
    await expect(page.locator(".card")).toHaveCount(1);
    await expect(page).toHaveURL(/q=pagination/);

    await page.reload();
    await expect(page.locator('input[aria-label="Search tickets"]')).toHaveValue("pagination");
    await expect(page.locator(".card")).toHaveCount(1);

    await page.getByRole("button", { name: /Remove Search filter/i }).click();
    await expect(page.locator(".card")).toHaveCount(3);

    await page.getByRole("button", { name: "Needs human" }).click();
    await expect(page.locator(".card")).toHaveCount(1);
    await expect(page).toHaveURL(/view=needs-human/);
  });

  test("ticket inspector opens from a card and returns focus", async ({ page }) => {
    await mockStudio(page);
    await page.goto("/");
    const card = page.locator(".card", { hasText: "Add pagination helper" });
    await expect(card).toBeVisible();
    const inspect = card.getByRole("button", { name: "Inspect" });
    await inspect.click();

    const drawer = page.getByRole("dialog", { name: "Ticket preview" });
    await expect(drawer).toBeVisible();
    await expect(drawer).toContainText("Add pagination helper");
    await expect(drawer).toContainText("MERGING, BUILDING, REJECTED");

    await drawer.getByRole("button", { name: "Close drawer" }).click();
    await expect(drawer).toBeHidden();
    await expect(inspect).toBeFocused();
  });

  test("websocket events dedupe into a non-interrupting update pill", async ({ page }) => {
    await withToken(page);
    let resolveSocket: (socket: WebSocketRoute) => void = () => undefined;
    const socketReady = new Promise<WebSocketRoute>((resolve) => {
      resolveSocket = resolve;
    });
    await mockStudio(page, { onWebSocket: (socket) => resolveSocket(socket) });
    await page.goto("/");
    await expect(page.locator(".card").first()).toBeVisible();
    await expect(page.locator(".live-pill")).toContainText("Live");
    const socket = await socketReady;

    await page.locator('input[aria-label="Search tickets"]').focus();
    const frame = JSON.stringify({
      type: "events",
      events: [{ type: "ticket.updated", ticket_id: "ticket-1", status: "HUMAN_REVIEW" }],
    });
    socket.send(frame);
    socket.send(frame);
    await expect(page.locator(".updates-pill")).toContainText("1 update available");
    await page.locator(".updates-pill").click();
    await expect(page.locator(".updates-pill")).toHaveCount(0);
    await expect(page.locator(".card")).toHaveCount(3);
  });

  test("cockpit decision dialog requires a reason and records an audit seq", async ({ page }) => {
    await withToken(page);
    await mockStudio(page);
    await page.goto("/t/ticket-1");
    await expect(page.locator(".cockpit .column")).toHaveCount(3);

    await page.locator(".decision[data-decision='request-changes']").click();
    const dialog = page.getByRole("dialog", { name: "Request changes" });
    await expect(dialog).toBeVisible();
    await dialog.getByRole("button", { name: "Request changes" }).click();
    await expect(dialog.locator(".form-error")).toContainText("Write a short reason");

    await dialog.locator("textarea").fill("Fix the hunk boundary");
    const request = page.waitForRequest((req) => req.url().endsWith("/transition") && req.method() === "POST");
    await dialog.getByRole("button", { name: "Request changes" }).click();
    expect((await request).postDataJSON()).toMatchObject({ to: "BUILDING", reason: "Fix the hunk boundary" });
    await expect(dialog).toBeHidden();
    await expect(page.locator(".ticket-meta")).toContainText("Audit seq 42");
  });

  test("cockpit audit tab and evidence drawer expose supporting detail", async ({ page }) => {
    await mockStudio(page);
    await page.goto("/t/ticket-1");
    await expect(page.locator(".cockpit .column")).toHaveCount(3);

    await page.getByRole("tab", { name: /Audit/ }).click();
    const audit = page.locator(".audit-timeline");
    await expect(audit).toBeVisible();
    await expect(audit.locator(".audit-row")).toHaveCount(2);
    await audit.locator(".audit-row-toggle").first().click();
    await expect(audit.locator(".audit-detail")).toContainText("a".repeat(64));

    await page.getByRole("tab", { name: "Review" }).click();
    await page.getByRole("button", { name: "Open evidence drawer" }).click();
    const drawer = page.getByRole("dialog", { name: "Evidence" });
    await expect(drawer).toBeVisible();
    await drawer.getByRole("tab", { name: "Stages" }).click();
    await expect(drawer.locator(".stage-detail")).toHaveCount(2);
    await expect(drawer.locator(".stage-checks")).toContainText("pytest-acceptance");
    await drawer.locator(".stage-detail").nth(1).click();
    await expect(drawer.locator(".stage-checks")).toContainText("No checks recorded for this stage.");
    await drawer.getByRole("tab", { name: "Checks" }).click();
    await expect(drawer.locator(".gate-checks")).toContainText("pytest-acceptance");
    await drawer.getByRole("button", { name: "Close drawer" }).click();
    await expect(drawer).toBeHidden();
  });

  test("tamper re-seal requires a reason and names the affected sealed files", async ({ page }) => {
    await withToken(page);
    await mockStudio(page);
    await page.route(
      (url) => url.pathname === "/api/v1/tickets/ticket-1",
      (route) => route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ ...TICKET_DETAIL, status: "BLOCKED_TAMPER" }),
      }),
    );
    await page.route(
      (url) => url.pathname === "/api/v1/tickets/ticket-1/moves",
      (route) => route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ ticket_id: "ticket-1", status: "BLOCKED_TAMPER", actor: "human", moves: ["TEST_AUTHORING", "REJECTED"] }),
      }),
    );
    await page.goto("/t/ticket-1");
    await expect(page.locator(".cockpit .column")).toHaveCount(3);

    const reseal = page.locator(".decision[data-decision='reseal']");
    await expect(reseal).toBeVisible();
    await reseal.click();
    const dialog = page.getByRole("dialog", { name: "Re-seal the tests" });
    await expect(dialog).toContainText("Affected sealed files");
    await expect(dialog).toContainText("assertion removed");
    await dialog.getByRole("button", { name: "Confirm re-seal" }).click();
    await expect(dialog.locator(".form-error")).toContainText("Write a short reason");
    await dialog.locator("textarea").fill("Re-seal after replacing the reviewed test.");
    const request = page.waitForRequest((req) => req.url().endsWith("/transition") && req.method() === "POST");
    await dialog.getByRole("button", { name: "Confirm re-seal" }).click();
    expect((await request).postDataJSON()).toMatchObject({ to: "TEST_AUTHORING" });
    await expect(dialog).toBeHidden();
  });

  test("a stale decision explains the conflict and refreshes", async ({ page }) => {
    await withToken(page);
    await mockStudio(page);
    await page.route(
      (url) => url.pathname.endsWith("/transition"),
      (route) => route.fulfill({
        status: 409,
        contentType: "application/json",
        body: JSON.stringify({ code: "studio.conflict", message: "ticket changed from HUMAN_REVIEW to MERGING" }),
      }),
    );
    await page.goto("/t/ticket-1");
    await expect(page.locator(".cockpit .column")).toHaveCount(3);
    await page.locator(".decision[data-decision='approve']").click();
    const dialog = page.getByRole("dialog", { name: "Approve this merge" });
    await dialog.getByRole("button", { name: "Approve merge" }).click();
    await expect(dialog).toBeHidden();
    await expect(page.locator(".conflict-banner")).toContainText("ticket changed from HUMAN_REVIEW to MERGING");
  });

  test("inbox custom answer, history, and selection persistence", async ({ page }) => {
    await withToken(page);
    await mockStudio(page);
    await page.goto("/inbox");
    await expect(page.locator(".escalation")).toHaveCount(2);

    await page.locator(".escalation").first().focus();
    await page.keyboard.press("j");
    await expect(page).toHaveURL(/id=esc-2/);
    await page.reload();
    await expect(page.locator(".escalation[data-selected='true']")).toContainText("Sealed acceptance test was modified");

    await page.locator(".escalation").first().click();
    await page.getByLabel("Your own answer").fill("Reject zero and document the rule.");
    const answer = page.waitForRequest((req) => req.url().endsWith("/answer") && req.method() === "POST");
    await page.getByRole("button", { name: "Send answer" }).click();
    const request = await answer;
    expect(request.postDataJSON()).toMatchObject({
      answer: "Reject zero and document the rule.",
      answered_by: "Dev Crasta",
    });
    await expect(page.locator(".escalation")).toHaveCount(1);

    await page.getByRole("tab", { name: "Answered" }).click();
    await expect(page.locator(".escalation")).toHaveCount(1);
    await expect(page.locator(".escalation")).toContainText("Answered by Dev Crasta");
    await expect(page.locator(".escalation")).toContainText("Reject zero with ValueError");
    await expect(page.locator(".ticket-deep-link")).toHaveAttribute("href", "/t/ticket-3");
  });

  test("inbox option shortcut answers inside a focused card", async ({ page }) => {
    await withToken(page);
    await mockStudio(page);
    await page.goto("/inbox");
    await expect(page.locator(".escalation")).toHaveCount(2);
    await page.locator(".escalation").first().focus();
    const answer = page.waitForRequest((req) => req.url().endsWith("/answer") && req.method() === "POST");
    await page.keyboard.press("2");
    expect((await answer).postDataJSON()).toMatchObject({ answer: "Treat zero as default page size" });
    await expect(page).toHaveURL(/\/inbox/);
    await expect(page.locator(".escalation")).toHaveCount(1);
  });

  test("inbox answer rolls back on failure", async ({ page }) => {
    await withToken(page);
    await mockStudio(page);
    await page.route(
      (url) => url.pathname.endsWith("/answer"),
      (route) => route.fulfill({
        status: 503,
        contentType: "application/json",
        body: JSON.stringify({ code: "studio.busy", message: "The answer store is busy" }),
      }),
    );
    await page.goto("/inbox");
    await expect(page.locator(".escalation")).toHaveCount(2);
    await page.locator(".escalation").first().getByRole("button").first().click();
    await expect(page.locator(".escalation")).toHaveCount(2);
    await expect(page.getByText("Could not record answer")).toBeVisible();
  });

  test("cockpit shows diff summary, file anchors, and exact tamper paths", async ({ page }) => {
    await mockStudio(page);
    await page.goto("/t/ticket-1");
    await expect(page.locator(".cockpit .column")).toHaveCount(3);

    const summary = page.locator(".diff-summary");
    await expect(summary).toContainText("1 file");
    await expect(summary).toContainText("+1");
    await expect(summary).toContainText("-1");
    await expect(summary).toContainText("3 changed lines");

    const fileLink = page.locator(".diff-file-link");
    await expect(fileLink).toContainText("src/pager.py");
    await expect(fileLink).toHaveAttribute("href", "#diff-file-src-pager-py");
    await fileLink.click();
    await expect(page).toHaveURL(/#diff-file-src-pager-py$/);

    const tamper = page.locator(".tamper-banner");
    await expect(tamper.locator(".tamper-paths")).toContainText("tests/acceptance/test_pager_acceptance.py");
    await expect(tamper.locator(".tamper-seals")).toContainText("sha256:9f1c7d2e5b");
    await expect(tamper.locator(".tamper-seals")).toContainText("sha256:00000000ff");
  });

  test("a failed board read offers a retry that recovers", async ({ page }) => {
    await mockStudio(page);
    let failOnce = true;
    await page.route(
      (url) => url.pathname === "/api/v1/tickets",
      (route) => {
        if (route.request().method() !== "GET") return route.fallback();
        if (failOnce) {
          failOnce = false;
          return route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ code: "studio.busy", message: "Board query timed out" }) });
        }
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          headers: { "X-Total-Count": String(TICKETS.length) },
          body: JSON.stringify(TICKETS),
        });
      },
    );
    await page.goto("/");
    const state = page.locator(".state-error");
    await expect(state).toContainText("Board query timed out");
    await state.getByRole("button", { name: "Try again" }).click();
    await expect(page.locator(".card")).toHaveCount(3);
    await expect(state).toHaveCount(0);
  });

  test("repository detail shows trust trajectory and glob search", async ({ page }) => {
    await withToken(page);
    await mockStudio(page);
    await page.goto("/repositories");
    await page.locator(".repo-card").first().getByRole("button", { name: "Details" }).click();
    const drawer = page.getByRole("dialog", { name: "Repository detail · Atlas web" });
    await expect(drawer).toContainText("Repository detail · Atlas web");
    await expect(drawer).toContainText("SUGGEST mode");
    await expect(drawer.locator(".trust-glob")).toHaveCount(2);
    await expect(drawer).toContainText("L0 surfaces remain locked");
    await expect(drawer).toContainText("Suggestion only: L2");
    await expect(drawer.getByRole("button", { name: /promote/i })).toHaveCount(0);
    await drawer.getByRole("button", { name: "Find tickets for this glob" }).first().click();
    await expect(page).toHaveURL(/\/\?q=src/);
    await expect(page.locator(".card")).toHaveCount(0);
  });

  test("metrics window, health strip, and audit explorer filters", async ({ page }) => {
    await mockStudio(page);
    await page.goto("/metrics");
    await expect(page.locator(".chain")).toHaveText("Audit chain verified");
    await expect(page.locator(".chain")).toHaveAttribute("data-anchored", "true");
    await expect(page.locator("main")).toContainText("Tickets: 3");
    await expect(page.locator(".health-strip")).toContainText("Worker active");
    await expect(page.locator(".health-strip")).toContainText("Providers configured");
    await expect(page.locator(".audit-explorer-row")).toHaveCount(3);

    await page.getByRole("button", { name: "24h" }).click();
    await expect(page.locator("main")).toContainText("Tickets: 2");
    await expect(page.locator("main")).toContainText("24h window");

    await page.getByLabel("Ticket id").fill("ticket-1");
    await page.getByRole("button", { name: "Search" }).click();
    await expect(page.locator(".audit-explorer-row")).toHaveCount(2);
    await page.locator(".audit-explorer-row").first().getByRole("button", { name: /Expand row/ }).click();
    const detail = page.locator(".audit-explorer-detail");
    await expect(detail).toContainText("ready for review");
    await expect(detail.locator("a").first()).toHaveAttribute("href", "/t/ticket-1?tab=audit");
  });

  test("eval run selector, profile comparison, and regression cases", async ({ page }) => {
    await mockStudio(page);
    await page.goto("/team");
    await expect(page.locator(".eval-profile")).toHaveCount(2);
    await expect(page.locator(".eval-compare")).toContainText("Pass@1 delta");
    await expect(page.locator(".eval-regressions")).toContainText("Regression cases");
    const selector = page.locator(".eval-run-bar select");
    await expect(selector.locator("option")).toHaveCount(3);
    await selector.selectOption("run-1");
    await expect(page.locator(".eval-profile")).toHaveCount(1);
    await expect(page.locator(".eval-profile")).toContainText("mock-strong@v1");
    await page.locator(".eval-profile").first().click();
    await expect(page.locator(".eval-detail")).toContainText("4 / 4 passed");
  });

  test("notification centre groups signals and deep-links to the inbox", async ({ page }) => {
    await withToken(page);
    await mockStudio(page);
    await page.goto("/");
    await page.getByRole("button", { name: /Notifications, 3 unread/ }).click();
    const panel = page.getByRole("dialog", { name: "Notifications" });
    await expect(panel).toContainText("Needs you");
    await expect(panel).toContainText("Studio activity");
    await expect(panel).toContainText("System");
    await panel.getByRole("button", { name: "Mark all read" }).click();
    await expect(page.getByRole("button", { name: "Notifications" })).toBeVisible();
    await panel.getByRole("button", { name: /Blockers question needs an answer/ }).click();
    await expect(page).toHaveURL(/\/inbox\?id=esc-1/);
    await expect(page.locator(".escalation[data-selected='true']")).toContainText(
      "Should pagination accept a page size of zero?",
    );
  });

  test("command palette navigates, searches tickets, and runs safe actions", async ({ page }) => {
    await mockStudio(page);
    await page.goto("/");
    await page.getByRole("button", { name: /Jump to anything/ }).click();
    const palette = page.getByRole("dialog", { name: "Quick jump" });
    await expect(palette).toContainText("Navigate");
    await expect(palette).toContainText("Act");
    await expect(palette).toContainText("Repositories");
    await palette.getByText("Open shortcuts").click();
    const shortcuts = page.getByRole("dialog", { name: "Keyboard shortcuts" });
    await expect(shortcuts).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(shortcuts).toBeHidden();

    await page.getByRole("button", { name: /Jump to anything/ }).click();
    const input = page.getByPlaceholder("Jump to a ticket…");
    await input.fill("Pagination");
    await expect(palette).toContainText("Add pagination helper");
    await input.press("Enter");
    await expect(page).toHaveURL(/\/t\/ticket-1/);

    await page.getByRole("button", { name: /Jump to anything/ }).click();
    await palette.getByText("Trust & Telemetry").click();
    await expect(page).toHaveURL(/\/metrics/);
    await expect(page.locator(".chain")).toBeVisible();
  });

  test("shortcut sheet groups keys and ignores inputs", async ({ page }) => {
    await mockStudio(page);
    await page.goto("/");
    await page.keyboard.press("?");
    const sheet = page.getByRole("dialog", { name: "Keyboard shortcuts" });
    await expect(sheet).toContainText("Global");
    await expect(sheet).toContainText("Board");
    await expect(sheet).toContainText("Cockpit");
    await expect(sheet).toContainText("Inbox");
    await expect(sheet).toContainText("Palette");
    await page.keyboard.press("Escape");
    await expect(sheet).toBeHidden();

    await page.goto("/metrics");
    await page.getByLabel("Ticket id").focus();
    await page.keyboard.press("?");
    await expect(sheet).toHaveCount(0);
  });

  test("new Phase 2 panels and empty states have no critical axe violations", async ({ page }) => {
    await withToken(page);
    await mockStudio(page);
    await page.goto("/");
    await page.getByRole("button", { name: /Notifications, 3 unread/ }).click();
    await expect(page.getByRole("dialog", { name: "Notifications" })).toBeVisible();
    const panelResults = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .analyze();
    expect(
      panelResults.violations
        .filter((v) => v.impact === "critical" || v.impact === "serious")
        .map((v) => ({ id: v.id, impact: v.impact })),
    ).toEqual([]);

    await page.keyboard.press("Escape");
    await page.goto("/metrics");
    await expect(page.locator(".chain")).toBeVisible();
    await page.getByLabel("Ticket id").fill("missing-ticket");
    await page.getByRole("button", { name: "Search" }).click();
    await expect(page.locator(".audit-explorer-panel")).toContainText("No audit rows match");
    const explorerResults = await new AxeBuilder({ page })
      .include("#audit-explorer")
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .analyze();
    expect(
      explorerResults.violations
        .filter((v) => v.impact === "critical" || v.impact === "serious")
        .map((v) => ({ id: v.id, impact: v.impact })),
    ).toEqual([]);
  });

  test("scribe briefing, rich diff, and inline comments", async ({ page }) => {
    await withToken(page);
    await mockStudio(page);
    await page.goto("/t/ticket-1");
    await expect(page.locator(".scribe-briefing")).toContainText("Pagination helper with sealed acceptance proof");
    await expect(page.locator(".scribe-briefing")).toContainText("check-1");
    await expect(page.locator(".diff-file-section")).toHaveCount(1);
    await expect(page.locator(".diff-row-add")).toContainText("return (rows + page_size - 1) // page_size");
    await expect(page.locator(".diff-file-link")).toHaveAttribute("href", "#diff-file-src-pager-py");

    await page.getByRole("button", { name: "Wrap lines" }).click();
    await expect(page.locator(".diff-text")).not.toHaveClass(/is-wrapped/);
    await page.getByRole("button", { name: "Collapse src/pager.py" }).click();
    await expect(page.locator(".diff-row-add")).toHaveCount(0);
    await page.getByRole("button", { name: "Expand src/pager.py" }).click();
    await expect(page.locator(".diff-row-add")).toBeVisible();

    await expect(page.locator(".comment-card")).toContainText("Please confirm the zero-page behavior.");
    await page.locator(".diff-line-comment").last().click();
    const composer = page.locator(".diff-comment-composer");
    await composer.locator("textarea").fill("Please add a zero-page test.");
    await composer.getByRole("button", { name: "Post comment" }).click();
    const created = page.locator(".comment-card", { hasText: "Please add a zero-page test." });
    await expect(created).toBeVisible();
    await created.getByRole("button", { name: "Resolve" }).click();
    await expect(created).toHaveClass(/is-resolved/);
  });

  test("visual modes, sign-off checklist, and redacted export", async ({ page }) => {
    await withToken(page);
    await mockStudio(page);
    await page.goto("/t/ticket-1");
    const slider = page.locator(".visual-slider");
    await expect(slider).toBeVisible();
    await slider.focus();
    await page.keyboard.press("ArrowRight");
    await expect(slider).toHaveAttribute("aria-valuetext", "51% after");
    await page.getByRole("button", { name: "Side by side" }).click();
    await expect(page.locator(".visual-side-by-side")).toBeVisible();
    await expect(page.locator(".visual-side-by-side img")).toHaveCount(2);
    await page.getByRole("button", { name: "Difference" }).click();
    await expect(page.locator(".visual-difference")).toBeVisible();
    await page.getByRole("button", { name: "Zoom 1.5×" }).click();
    await expect(page.getByRole("button", { name: "Fit" })).toBeVisible();

    await page.locator(".decision[data-decision='approve']").click();
    const dialog = page.getByRole("dialog", { name: "Approve this merge" });
    await expect(dialog.locator(".signoff-checklist")).toContainText("Spec recorded");
    await expect(dialog.locator(".signoff-checklist li")).toHaveCount(5);
    await dialog.getByRole("button", { name: "Cancel" }).click();

    const downloadPromise = page.waitForEvent("download");
    await page.getByRole("button", { name: "Download evidence" }).click();
    const download = await downloadPromise;
    expect(download.suggestedFilename()).toMatch(/^evidence-.*\.json$/);
    const downloadPath = await download.path();
    const fs = await import("node:fs/promises");
    const text = await fs.readFile(downloadPath, "utf8");
    const packet = JSON.parse(text) as { packet_version: number; ticket: { id: string }; checks: unknown[] };
    expect(packet.packet_version).toBe(1);
    expect(packet.ticket.id).toBe("ticket-1");
    expect(packet.checks).toHaveLength(2);
    expect(text).not.toContain("/home/");
    await page.getByRole("button", { name: "Copy link" }).click();
  });

  test("settings persist theme, density, and provider state", async ({ page }) => {
    await mockStudio(page);
    await page.goto("/settings");
    await page.getByRole("button", { name: "Parchment" }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "parchment");
    await page.getByRole("button", { name: "Solid" }).click();
    await expect(page.locator("html")).toHaveAttribute("data-transparency", "solid");
    await page.getByRole("group", { name: "Density" }).getByRole("button", { name: "Compact" }).click();
    await expect(page.locator("html")).toHaveAttribute("data-density", "compact");
    await expect(page.locator("main")).toContainText("mock");
    await expect(page.locator("main")).toContainText("configured");
    const needsYouRow = page.locator(".preference-row", { hasText: "Needs-you alerts" });
    await needsYouRow.getByRole("button").click();
    await expect(needsYouRow.getByRole("button")).toHaveAttribute("aria-pressed", "false");

    await page.reload();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "parchment");
    await expect(page.locator("html")).toHaveAttribute("data-density", "compact");
    await page.getByRole("button", { name: "Reset preferences" }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "obsidian");
    await expect(page.locator("html")).toHaveAttribute("data-density", "comfortable");
  });

  test("mobile navigation, filter sheet, and cockpit tabs", async ({ page }) => {
    await mockStudio(page);
    await page.setViewportSize({ width: 390, height: 800 });
    await page.goto("/");
    await page.getByRole("button", { name: "Toggle navigation" }).click();
    await expect(page.locator(".sidebar")).toBeVisible();
    await page.mouse.click(370, 300);
    await expect(page.locator(".sidebar")).toBeHidden();
    await page.getByRole("button", { name: "Filters" }).click();
    await expect(page.locator(".board-filters.is-open")).toBeVisible();
    await page.getByRole("button", { name: "Close filters" }).click();
    await expect(page.locator(".board-filters.is-open")).toHaveCount(0);

    await page.goto("/t/ticket-1");
    await expect(page.locator(".cockpit .column.spec")).toBeVisible();
    await expect(page.locator(".cockpit .column.diff")).toBeHidden();
    await page.getByRole("tab", { name: "Diff" }).click();
    await expect(page.locator(".cockpit .column.diff")).toBeVisible();
    await expect(page.locator(".cockpit .column.spec")).toBeHidden();
  });

  test("Parchment theme passes contrast gates on core screens", async ({ page }) => {
    await page.addInitScript(() => {
      window.localStorage.setItem(
        "studio.preferences.v1",
        JSON.stringify({
          sidebarCollapsed: false,
          density: "comfortable",
          motion: "system",
          theme: "parchment",
          transparency: "solid",
          notifyNeedsYou: true,
          notifySystem: true,
          lastRepoId: null,
        }),
      );
    });
    await mockStudio(page);
    for (const path of ["/", "/t/ticket-1", "/inbox", "/team", "/metrics"]) {
      await page.goto(path);
      await expect(page.locator("main")).toBeVisible();
      const results = await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
        .analyze();
      const blocking = results.violations
        .filter((v) => v.impact === "critical" || v.impact === "serious")
        .map((v) => ({ id: v.id, helper: v.help, nodes: v.nodes.map((n) => n.html).slice(0, 3) }));
      expect(blocking, path + " in Parchment").toEqual([]);
    }
  });

  test("core workflow: sign in, repo, new ticket, decision, and audit", async ({ page }) => {
    await withToken(page);
    await mockStudio(page);
    await page.goto("/settings");
    await expect(page.locator("main")).toContainText("Dev Crasta");

    await page.goto("/repositories");
    await expect(page.locator(".repo-card")).toHaveCount(2);
    await page.getByRole("button", { name: "Limits" }).first().click();
    const limits = page.getByRole("dialog", { name: /Repository limits/ });
    await limits.locator("input[type='number']").fill("40");
    await limits.getByRole("button", { name: "Save limits" }).click();
    await expect(limits).toBeHidden();

    await page.goto("/");
    await expect(page.locator(".card")).toHaveCount(3);
    await page.getByRole("button", { name: "New ticket" }).click();
    const ticketDialog = page.getByRole("dialog", { name: "New ticket" });
    await ticketDialog.getByPlaceholder(/e.g. Add a dark-mode/).fill("Ship the telemetry banner");
    await ticketDialog.getByRole("button", { name: "Create & start" }).click();
    await expect(ticketDialog).toBeHidden();

    await page.locator(".card a", { hasText: "Add pagination helper" }).click();
    await expect(page.locator(".cockpit .column")).toHaveCount(3);
    await page.locator(".decision[data-decision='request-changes']").click();
    const decision = page.getByRole("dialog", { name: "Request changes" });
    await decision.locator("textarea").fill("Please cover the zero-page edge case.");
    await decision.getByRole("button", { name: "Request changes" }).click();
    await expect(decision).toBeHidden();
    await page.getByRole("tab", { name: /Audit/ }).click();
    await expect(page.locator(".audit-timeline")).toContainText("review.requested");
    await expect(page.locator(".ticket-meta")).toContainText("Audit seq 42");
  });
});
