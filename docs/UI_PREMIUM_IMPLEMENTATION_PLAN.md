# Dev Studio OS — Premium Upgrade Implementation Plan

**Design direction:** Obsidian Atelier, matured into a daily-driver review operating system  
**Audit and rationale:** [UI_PREMIUM_UPGRADE_PLAN.md](./UI_PREMIUM_UPGRADE_PLAN.md)  
**Task playbook:** [UI_PREMIUM_PLAN.md](./UI_PREMIUM_PLAN.md)  
**Tracking:** [UI_PREMIUM_CHECKLIST.md](./UI_PREMIUM_CHECKLIST.md)  
**Status:** Proposed — start with Slice 0 and Slice 1  
**Constraint:** Keep every existing API and state-machine contract. Do not weaken `DS-01..DS-10`. No visible control may be inert.

---

## Delivery slices

### Slice 0 — Contract lock and frontend foundation

**Task IDs:** `U-0.1`, `U-0.3`, `U-0.4`, `U-0.12`

- Inventory the current DOM/test contract and preserve every selector currently asserted by Playwright.
- Introduce a typed API client from the OpenAPI document.
- Add a server-state layer for caching, retries, and mutation invalidation.
- Add a root error boundary, API health polling, socket state, and auth-error normalization.
- Add the shared state components: `EmptyState`, `ErrorState`, `Skeleton`, `StaleBanner`.

**Verification:** `pnpm --filter @studio/web typecheck`; existing `test:e2e` unchanged; a forced API failure renders a recoverable state instead of a blank screen; bundle under 256 KB gzipped.

### Slice 1 — Identity, session, and workspace

**Task IDs:** `U-0.2`, `U-0.5`, `U-0.6`, `U-0.7`, `U-0.10`, `U-0.11`

- Add `GET /api/v1/me`, a sign-in gate, sign-out, and operator identity in the shell.
- Replace the static workspace switcher with a repository selector backed by `/repositories`.
- Extend repository responses with counts, budget, and trust summary; add `PATCH` for budget/reviewer assignment.
- Remove the hardcoded operator and ambiguous connection label.
- Add first-run onboarding for a deployment with no repositories.
- Create the Settings foundation and preference store.

**Verification:** sign in → see identity → switch repo → reload preserves scope; zero-repo deployment leads to onboarding with no dead end; unauthorized mutation fails closed.

### Slice 2 — Truth pass: halt, resume, and new ticket

**Task IDs:** `U-0.8`, `U-0.9`, `U-0.11`

- Add human-only halt/resume endpoints with audit rows and event broadcast.
- Implement press-and-hold / confirmation for studio halt, a persistent paused banner, and a resume path.
- Build the New ticket modal with appetite defaults and `Create & start` through the legal transition.
- Ensure every action has validation, pending state, success state, and error state.
- Replace/remove any remaining inert shell behavior.

**Verification:** halt/resume changes studio state and broadcasts; a ticket can be created and started entirely from the UI; no primary control is inert.

### Slice 3 — Live data and board operations

**Task IDs:** `U-1.1`, `U-1.2`, `U-1.3`, `U-1.4`, `U-1.12`

- Consume WebSocket event frames and invalidate the right queries without disturbing forms.
- Add server-side ticket search, risk filter, sorting, and pagination metadata.
- Add board filters, URL-backed filter state, active filter chips, and a “needs human” view.
- Add card quick actions and a ticket inspector drawer.
- Standardize loading, empty, error, and stale states across the board.

**Verification:** URL reload restores filters; a mocked socket event updates the board; no action appears that the state machine would reject; all card links remain keyboard-accessible.

### Slice 4 — Review Cockpit core workflow

**Task IDs:** `U-1.5`, `U-1.6`, `U-1.7`, `U-1.8`, `U-1.9`, `U-1.11`, `U-1.13`

- Drive the action bar from `GET /tickets/{id}/moves`.
- Add confirmation dialogs with consequences and required reasons.
- Render complete spec, test plan, and spec approval metadata.
- Replace the trace `<details>` with an evidence drawer supporting stage checks and output tails.
- Add the per-ticket audit timeline tab.
- Add recovery/re-seal paths for blocked states.
- Improve tamper and diff detail while preserving all current test text and classes.

**Verification:** legal moves match API; decisions carry reasons; evidence drawer returns real stage checks; audit entries appear after a transition; existing Cockpit tests pass; a tampered ticket cannot be approved.

### Slice 5 — Inbox and core E2E

**Task IDs:** `U-1.10`, `U-1.14`

- Add custom answer input, open/answered tabs, answered_by history, option shortcuts, optimistic answer, rollback.
- Keep `J/K` and URL selection.
- Add the core workflow Playwright coverage and make all previous tests remain green.

**Verification:** custom answer reaches API; keyboard-only triage reaches send; new tickets/decisions/audit are covered by E2E.

### Slice 6 — Repositories and trust trajectory

**Task IDs:** `U-2.1`, `U-2.2`

- Build `/repositories` with add-repository modal, repo cards, and detail view.
- Show budget usage, reviewer assignment, ticket counts, and recent tickets.
- Surface per-glob trust: clean PRs, thresholds, reverts, tampers, locked status, suggested lane, and rationale.
- Make clear that promotion is suggestion-only.

**Verification:** add repo works; L0 shows locked; counts match API; deep links filter the board correctly.

### Slice 7 — Outcome telemetry and audit explorer

**Task IDs:** `U-2.3`, `U-2.4`, `U-2.5`, `U-2.6`, `U-2.11`

- Add real DORA/outcome metric definitions and time-window support.
- Build the scorecard UI with source drilldowns and per-repo grouping.
- Add global audit pagination/filter API and audit explorer UI.
- Display chain details (`anchored`, `first_bad_seq`, last verified).
- Add health strip for API, queue, worker, provider state.

**Verification:** metric formulas unit-tested; time window changes values; audit filtering works; chain failure shows first bad row; no secret appears in health payload.

### Slice 8 — Evals, notifications, and command palette

**Task IDs:** `U-2.7`, `U-2.8`, `U-2.9`, `U-2.10`, `U-2.12`, `U-2.13`, `U-2.14`

- Add run list endpoint, run selector, eval detail, compare flows, and regression-case visibility.
- Add derived notifications API and notification centre bell/panel.
- Upgrade command palette with actions, repositories, recents, and shortcut chips.
- Add shortcut cheat sheet and keep existing keyboard contracts.
- Add contract and Playwright coverage for each.

**Verification:** switching eval runs updates the chart/table; unread count matches API; palette can execute actions and preserve `⌘K` quick jump.

### Slice 9 — Premium review experience

**Task IDs:** `U-3.1`–`U-3.6`, `U-3.9`, `U-3.10`, `U-3.11`

- Add Scribe review briefing with citations.
- Build rich diff viewer and enhanced visual-diff modes.
- Add inline review comments (API + UI).
- Add sign-off checklist and decision notes.
- Add evidence export/share.
- Complete mobile/touch and accessibility polish.

**Verification:** briefing cites real rows; multi-file diff navigable; comments persist; decision notes appear in audit; 390px flows work; axe 0 critical/serious.

### Slice 10 — Settings, themes, and release polish

**Task IDs:** `U-3.7`, `U-3.8`, `U-3.12`

- Complete Settings: appearance, notifications, shortcuts, providers, about.
- Implement Parchment theme and density modes.
- Split heavy screens by route; add visual regression snapshots and bundle gate.
- Update README/screenshots and release notes.

**Verification:** both themes pass contrast; density survives reload; CLS 0; bundle under 256 KB gzipped; all tests green.

### Slice 11 — Enterprise and scale

**Task IDs:** `U-4.1`–`U-4.12`

- RBAC/capability API, OIDC session flow, presence/assignment, policy studio, Eval Studio campaigns, evidence assistant, bulk actions, notification routing, PWA/offline, retention/redaction, enterprise tests.

**Verification:** role matrix tests; two-user collaboration demo; policy changes audited; evidence assistant refuses mutating tools; `make test-tamper` and `make test-sandbox` stay green.

---

## Working rules

1. Every mutation goes through an existing audited service or a new audited endpoint. Never set ticket status from the UI.
2. No malformed or unknown response is rendered as an empty success. Surface a state the operator can act on.
3. Preserve the existing selectors and exact copy assertions until the matching tests are intentionally migrated.
4. Every new dialog is focus-trapped, closeable with Escape, and restores focus to its opener.
5. Every new list has a loading, empty, error, and retry path.
6. Every new action has a pending, success, and failure state.
7. No new dependency ships without measuring the bundle; route-level code splitting is preferred.
8. New API endpoints require contract tests and fail-closed auth.
9. Motion has a purpose; `prefers-reduced-motion` is respected.
10. Update the checklist only after the corresponding Verify command passes.
