# Dev Studio OS — Premium Product & UI Upgrade Playbook

## Complete micro-step plan (`U-0.1` → `U-4.12`)

> **Companion docs:** [UI_PREMIUM_UPGRADE_PLAN.md](./UI_PREMIUM_UPGRADE_PLAN.md) (audit, research, and feature catalogue) · [UI_PREMIUM_IMPLEMENTATION_PLAN.md](./UI_PREMIUM_IMPLEMENTATION_PLAN.md) (delivery slices) · [UI_PREMIUM_CHECKLIST.md](./UI_PREMIUM_CHECKLIST.md) (zero-omission tracker)  
> **Baseline:** Obsidian Atelier UI, 17/17 Playwright passing, 196 KB gzipped bundle  
> **Version:** `1.0.0` (January 2027)  
> **Total atomic tasks:** `64` across **5 phases (0 → 4)** plus appendices  
> **Rule:** A task is only done when its **Verify** check exits `0` and its acceptance state is true. Never bypass the state machine. Never weaken `DS-01` → `DS-10`.

---

## Table of contents

- [How to use this playbook](#how-to-use-this-playbook)
- [Phase 0 — Foundation, identity, and truth pass (`U-0.1` → `U-0.12`)](#phase-0--foundation-identity-and-truth-pass)
- [Phase 1 — Core workflows (`U-1.1` → `U-1.14`)](#phase-1--core-workflows)
- [Phase 2 — Trust, data, and operations (`U-2.1` → `U-2.14`)](#phase-2--trust-data-and-operations)
- [Phase 3 — Premium experience (`U-3.1` → `U-3.12`)](#phase-3--premium-experience)
- [Phase 4 — Enterprise and scale (`U-4.1` → `U-4.12`)](#phase-4--enterprise-and-scale)
- [Appendix A — Parallel execution dependency graph](#appendix-a--parallel-execution-dependency-graph)
- [Appendix B — Failure triage and rollback matrix](#appendix-b--failure-triage-and-rollback-matrix)
- [Appendix C — Test contract matrix](#appendix-c--test-contract-matrix)

---

## How to use this playbook

- Each task has a durable ID (`U-<phase>.<task>`), a scope, touchpoints, an observable outcome, and a **Verify** check.
- Do not reorder foundation tasks (Phase 0) behind UI polish. The new UI must be built on real identity, real data, and real errors.
- Preserve every existing test selector until the relevant test is intentionally migrated. New features add tests; they do not delete coverage.
- If a feature requires a backend contract, the API task and its contract test belong in the same slice as the UI task.
- A task is complete only when the **UI, API, tests, states, accessibility, and docs** are all true.
- Phase exit gates are cumulative: a later phase cannot start while an earlier exit gate fails.

---

## Phase 0 — Foundation, identity, and truth pass

**Goal:** remove dead controls, establish identity and repository context, and create the frontend foundation that every later screen depends on.

**Exit gate:** an operator can sign in, choose a repository, see real connection/health state, open the app with zero dead primary controls, and the existing 17 Playwright tests remain green.

### `U-0.1` — Baseline contract and screenshot lock

- Capture the current five primary routes and critical DOM hooks in a test-contract inventory.
- Save current 1440px screenshots under `docs/assets/readme/` as the visual baseline.
- Document the selector contract and copy assertions in the upgrade checklist.
- **Verify:** `pnpm --filter @studio/web test:e2e` passes unchanged; the contract inventory links every selector to a test.

### `U-0.2` — Identity API and auth gate

- Add `GET /api/v1/me` returning operator id, display name, auth method, capabilities, and feature flags.
- Add a sign-in gate that supports operator-token login for local mode and OIDC sign-in when configured.
- Replace direct `localStorage` token usage with a session helper that can use secure storage for production and memory/session storage for local mode.
- Add sign-out, auth-expired state, and a clear explanation of *why human approval requires human credentials*.
- **Verify:** with no token, the app shows sign-in and no private data; with a valid token, `/me` returns identity; signing out clears state and protected fetches fail closed.

### `U-0.3` — Typed API client and server-state layer

- Generate or type endpoints from `apps/api/openapi.json` into one client module.
- Add a server-state layer (TanStack Query or equivalent) for caching, retry, background refetch, and mutation invalidation.
- Normalize errors into user-safe structures (`code`, `message`, `retryable`, `requiresAuth`).
- Add an auth header provider and a test seam so Playwright can inject a valid token cleanly.
- **Verify:** existing screens fetch through the client; no screen calls raw `fetch` directly; a mocked 403 renders the sign-in state.

### `U-0.4` — Global error, health, and socket state foundation

- Add a root error boundary with a recoverable fallback and a copyable error reference.
- Poll `/api/v1/healthz` and show API health, socket state, and last sync time separately.
- Add connection/reconnect behavior with exponential backoff and a visible “Reconnecting” state.
- Add an offline/stale-data treatment; never silently show an empty board when the API is down.
- **Verify:** killing the API shows a recoverable error rather than blank lanes; a reconnect restores state without a full page reload.

### `U-0.5` — Repository API enrichment

- Extend `RepositoryOut` with ticket counts, budget ceiling, current spend, and trust summary.
- Add `PATCH /api/v1/repositories/{id}` for budget ceiling and reviewer assignment, with human auth.
- Validate local paths, `..`, NUL bytes, and `STUDIO_ALLOWED_REPO_ROOTS`.
- Add contract tests for create/list/update and invalid paths.
- **Verify:** `GET /api/v1/repositories` includes the new fields; invalid paths return `422`; app startup does not fail when no repositories exist.

### `U-0.6` — Workspace switcher and repository picker

- Replace the static “atelier / local” pill with a real repository popover.
- Show current repo, environment, ticket counts, and a “Manage repositories” link.
- Persist the selected repo in URL/query or local preferences; update board and cockpit defaults.
- Add empty state: “No repositories yet” with an add-repo action.
- **Verify:** switching repo changes the board scope; refresh preserves scope; empty workspace offers onboarding.

### `U-0.7` — Operator menu and shell truth pass

- Replace hardcoded “Dev Crasta / Human lead” with `/me` identity.
- Add operator menu: preferences, sign out, version, auth method.
- Replace ambiguous “Local” pill with explicit API/socket/last-sync states.
- Remove or implement every inert global control.
- **Verify:** no hardcoded person name appears in the shell; all header controls have a click path or clear disabled explanation.

### `U-0.8` — Halt and resume

- Add `POST /api/v1/studio/halt` and `POST /api/v1/studio/resume` with human auth, reason, audit event, and broadcast.
- Replace the inert “Hold to halt” button with press-and-hold + confirmation summary.
- Add a persistent “Studio paused” banner and disable run/transition controls that cannot legally execute.
- Add a resume path with equal clarity.
- **Verify:** halt creates an audit row, updates all connected clients, pauses work, and resume restores the studio; unauthorized calls return `403`.

### `U-0.9` — New ticket flow

- Build a creation dialog with repo, title, body, lane, risk, priority, max cost, max attempts, max diff lines, and max wall minutes.
- Prefill defaults from studio config; validate before submit.
- Support `Create ticket` and `Create & start` (create, then request the legal INTAKE → SPEC_DRAFTING transition).
- Add idempotency key and a post-create link/toast.
- **Verify:** a created ticket appears on the board without a reload; starting it records the audit transition; invalid fields do not submit.

### `U-0.10` — First-run onboarding

- Add `/onboarding` with a four-step checklist: sign in → add repo → confirm model mode → create first ticket.
- On a fresh deployment with zero repos, redirect from `/` to onboarding with an explanatory empty state.
- Link each step to documentation for sealed tests and cross-family review.
- **Verify:** zero-repo state cannot dead-end; onboarding progress persists; once a repo and ticket exist, the checklist offers “Open Studio Floor”.

### `U-0.11` — Preference store and settings foundation

- Add local preferences for sidebar collapse, density, motion preference, and last repo.
- Create `/settings` with Appearance, Operator, Notifications, Shortcuts, and About placeholders for later phases.
- Persist preferences and respect `prefers-reduced-motion` by default.
- **Verify:** changing a preference survives reload; reset-to-default works; no setting is a dead switch.

### `U-0.12` — P0 regression and contract tests

- Extend Playwright coverage for sign-in, repo switch, new ticket, halt/resume, error state, and empty state.
- Add API contract tests for `/me`, repository update, halt/resume, and auth.
- Re-run existing five-screen, keyboard, accessibility, CLS, and overflow suites.
- **Verify:** `pnpm --filter @studio/web test:e2e` and the API contract suite pass; bundle stays under 256 KB gzipped.

---

## Phase 1 — Core workflows

**Goal:** make the studio completely operable from the UI: create work, follow proof, make legal decisions, inspect the audit trail, and answer escalations.

**Exit gate:** an operator can create and start a ticket, watch it move, inspect stage/check evidence, request changes, answer an escalation, and read the resulting audit timeline without using the CLI.

### `U-1.1` — WebSocket event bridge and cache invalidation

- Add a typed event manager for `ticket.updated`, `escalation.created`, `escalation.answered`, `audit.appended`, `eval.completed`, and `studio.halted`.
- Deduplicate events, ignore unknown types, and reconnect using a fresh short-lived ticket.
- Invalidate only relevant queries; never overwrite an in-progress form.
- Add an “N updates available” pill when the user is scrolled or editing.
- **Verify:** a mocked WS event refreshes the board/cockpit/badge; a dropped socket reconnects; no duplicate rows appear.

### `U-1.2` — Board server query contract

- Extend `GET /api/v1/tickets` with `q`, `risk_tier`, `sort`, and pagination metadata (or confirm offset semantics).
- Ensure filters are SQL-side and index-friendly; reject unknown sort/state values.
- Add API tests for combined filters and pagination.
- **Verify:** filters reduce returned rows correctly; the UI receives enough metadata to disable or enable “Load more”.

### `U-1.3` — Board filters, sorts, and URL state

- Add filter bar: text search, repo, lane, risk, status, sorting; clear-all control.
- Sync filters, selection, and lane expansion to the URL.
- Show active filter chips with individual removal.
- Add “needs human” shortcut view (human review, blocked human, tamper).
- **Verify:** reload preserves filters; deep link shows the same board; filter count matches API results.

### `U-1.4` — Board card quick actions and inspector

- Add card quick actions for open, copy case ID, run/retry when legal, and keep non-applicable actions hidden.
- Add a right-side ticket inspector preview (spec, cost, last event, next legal move).
- Ensure keyboard focus order and focus return after closing the inspector.
- **Verify:** action buttons map to real API calls; Esc closes the inspector and restores focus; no action is shown where the state machine would reject it.

### `U-1.5` — Cockpit legal-move action bar

- Fetch `GET /api/v1/tickets/{id}/moves?actor=human` in the Cockpit and render the actual legal moves.
- Keep the existing human-review data attributes and labels for compatibility.
- Show legal moves for `SPEC_REVIEW`, `BLOCKED_*`, `BUILDING`, and other recoverable states.
- Do not offer any action the server would refuse.
- **Verify:** move set changes with ticket state; tampered tickets offer no approve; existing `.decision[data-decision='approve']` still works in `HUMAN_REVIEW`.

### `U-1.6` — Decision dialogs with reasons and consequences

- Add review confirmation dialog with consequence summary, spend, checks, and optional note.
- Require a written reason for `Request changes` and `Reject`; send it as the transition reason.
- Show post-decision state and audit sequence; animate state badge only.
- Add conflict handling for stale state (409): refresh the ticket and explain what changed.
- **Verify:** every action writes an audit reason; approve/changes/reject update the UI; a stale decision produces a recoverable conflict message.

### `U-1.7` — Spec, test plan, and approval metadata

- Render the complete spec contract: goal, requirements, observable checks, allowed paths, prohibited scope, test plan.
- Show spec approval status, approver, timestamp, and spec SHA when available.
- Add copy actions for spec and individual requirements.
- **Verify:** no spec field is dropped if present; copy actions work with keyboard; UI remains readable at 390px.

### `U-1.8` — Evidence drawer and stage/check detail

- Replace the text-only trace `<details>` with an accessible drawer/panel with tabs: Overview, Stages, Checks, Cost, Raw.
- Show per-stage role, model, attempt, outcome, tokens, cost, latency, started/finished timestamps.
- Fetch `/tickets/{id}/stages/{stage_run_id}/checks`; show pass/fail/pending, exit code, and output tail.
- Link blob references through their served URLs; keep unsafe content inert.
- **Verify:** selecting a stage opens its checks; trace copy text remains available for existing tests; a 0-check stage shows an honest empty state.

### `U-1.9` — Per-ticket audit timeline

- Add an “Audit” tab in the Cockpit using `GET /api/v1/audit/{ticket_id}`.
- Render seq, event, actor, timestamp, and row hash; support expanding a row for detail.
- Show the latest audit seq after a decision and provide copy-hash affordance.
- Use an accessible ordered list/table, not a canvas.
- **Verify:** a transition adds a visible timeline event; reload keeps identical ordering; no status edit is possible from this UI.

### `U-1.10` — Inbox custom answer, history, and keyboard

- Add a custom answer textarea with validation and submit button.
- Add Open / Answered tabs using the backend status parameter; show answer, answered_by, time, and ticket link.
- Add `1`/`2`/`3` option shortcuts with clear focus behavior; preserve `J/K`.
- Add optimistic removal with rollback on error and a toast.
- **Verify:** custom answer sends correctly; answering a second escalation works; keyboard-only triage reaches submit; selection survives reload via URL.

### `U-1.11` — Retry, recovery, and re-seal UI

- Use legal moves to show recovery paths for `BLOCKED_HUMAN` and `BLOCKED_TAMPER`.
- Add explicit re-seal confirmation for tamper recovery; require human note and show affected sealed files.
- Add retry control for bounded machine failures when legal; never loop automatically.
- **Verify:** recovery path is discoverable from a blocked ticket; re-seal requires explicit human confirmation; the audit timeline records the change.

### `U-1.12` — Global loading, empty, error, and stale states

- Standardize `EmptyState`, `ErrorState`, `Skeleton`, and `StaleBanner` components.
- Apply to all five screens, repository view, and Cockpit partial data states.
- Add retry actions and auth-expired links; no blank screens.
- **Verify:** each route has an explicit loading, empty, error, and retry state; axe passes all new states.

### `U-1.13` — Tamper and diff detail upgrade

- Show each tamper row with affected path, expected/actual seal, and the human action available.
- Add diff summary: file count, added/deleted lines, total; no raw HTML rendering.
- Add file-level navigation anchors to the diff panel.
- **Verify:** tamper rows show exact affected paths; diff summary counts are correct; existing `.diff-text` and `.tamper-banner` tests still pass.

### `U-1.14` — Core workflow E2E suite

- Add tests for sign-in → repo → new ticket → board → cockpit → request changes → audit.
- Add tests for inbox custom answer, stage evidence drawer, stale conflict, and blocked recovery.
- Preserve existing keyboard, accessibility, CLS, and overflow tests.
- **Verify:** full `pnpm --filter @studio/web test:e2e` green; new tests run in CI without live credentials.

---

## Phase 2 — Trust, data, and operations

**Goal:** expose the governance, quality, and operational picture the backend already records.

**Exit gate:** repositories, trust trajectory, outcome metrics, eval details, audit explorer, notifications, and health are accessible; every displayed number links to a source.

### `U-2.1` — Repository page and detail

- Build `/repositories` with repository cards and a detail view.
- Show default branch, GitHub full name, local path status, ticket counts, spend vs. budget, and trust status.
- Add “View tickets” that opens the board filtered by repo.
- Add Add-repository modal with path validation and explicit error copy.
- **Verify:** repository list matches `/api/v1/repositories`; add repo works; invalid path displays the server reason.

### `U-2.2` — Trust trajectory UI

- Render `GET /repositories/{id}/trust` per glob: clean merged PRs, required threshold, reverts, tampers, lock state, suggested lane, and reason.
- Make the non-binding “suggest” mode explicit; no auto-promotion control.
- Let an operator click through from a glob to filtered tickets.
- **Verify:** L0 globs show locked and cannot be promoted; progress counts match API; no hidden write action exists.

### `U-2.3` — Outcome and DORA metric contract

- Define real formulas: cost per merged ticket, review minutes, change failure rate, rework rate, pass@1, WIP review pressure, blocked/tampered counts.
- Add time-window query support (`24h`, `7d`, `30d`, `all`) and per-repo grouping.
- Return metric definitions or a short definition key for tooltips.
- Add contract tests with fixture data.
- **Verify:** formulas are unit-tested; an empty dataset returns zeros with clear “no data yet” semantics; unknown window values are rejected.

### `U-2.4` — Trust & Telemetry scorecard UI

- Add outcome cards, time-window selector, and per-repo filter.
- Add source links or drilldowns to tickets/audits for each metric.
- Keep the existing chain panel; add `anchored` and `first_bad_seq` details.
- Add charts only where they answer a question (flow over time, cost by role/repo, parse).
- **Verify:** values change with time window; `chain` text and data attributes remain; axe and CLS gates pass.

### `U-2.5` — Global audit explorer API

- Add paginated `GET /api/v1/audit` with filters for ticket, actor, event, and time.
- Expose limit/offset or cursor plus total metadata.
- Fail closed on invalid filters.
- **Verify:** a ticket filter returns only that ticket's rows; pagination does not duplicate rows; contract tests pass.

### `U-2.6` — Audit explorer UI and chain diagnostics

- Build an audit table with search, filters, row expansion, copy hash, and export JSON.
- Show chain verification summary: ok, anchored, first bad seq, last verified timestamp.
- Deep-link an audit row to the ticket Cockpit Audit tab.
- **Verify:** filtering by ticket narrows rows; chain failure highlights the first bad row; export matches visible rows.

### `U-2.7` — Eval run list and selector

- Add `GET /api/v1/evals/runs` with summaries.
- Add a run selector in Eval Lab with suite, batch, date, and candidate count.
- Use `GET /evaluations/runs/{run_id}` for profile detail.
- **Verify:** switching runs updates profiles and Pareto chart; an empty run list shows a link to the CLI command.

### `U-2.8` — Eval detail, comparison, and regression cases

- Make each profile row open a detail panel: attempts, tamper rate, duration, cost, prompt version.
- Add comparison between two profiles or runs with deltas.
- Surface revert-derived regression cases when available.
- **Verify:** profile detail matches run payload; Pareto frontier remains visible; existing `.eval-profile` and `.pareto-chart` contracts remain.

### `U-2.9` — Notifications derivation and API

- Define a notification model: category, severity, title, ticket/escalation link, created time, read state.
- Start with derived signals from open escalations, tamper tickets, human review, budget threshold, failed chain, queue stall.
- Add endpoints to list notifications and mark one/all read; persist read state server-side when multi-user arrives.
- **Verify:** a new escalation produces a notification; marking read persists for the session; no duplicate notification on poll.

### `U-2.10` — Notification centre UI

- Add a bell in the shell with unread count and grouped panel: Needs you / Studio activity / System.
- Each item deep-links to the ticket/escalation/audit context and shows timestamp and severity.
- Add mark-all-read and empty state.
- **Verify:** unread count matches API; opening an item routes correctly; mobile panel becomes a drawer; axe passes.

### `U-2.11` — Queue, worker, and provider health

- Surface health details from a safe status endpoint: API, DB, queue depth, oldest lease, worker heartbeat, provider configuration state.
- Distinguish “unknown”, “configured”, and “reachable” without revealing keys.
- Add a compact health strip to Trust & Telemetry.
- **Verify:** no secret value appears in the payload or DOM; stopping a worker changes the status; values show last checked time.

### `U-2.12` — Command palette v2

- Expand Quick Jump into grouped commands: Navigate, Act, Tickets, Repositories, Recent.
- Add actions: New ticket, Refresh data, Toggle density, Open shortcuts, Halt studio.
- Show keyboard shortcut chips on rows; preserve the existing dialog label, placeholder, and Enter behavior.
- **Verify:** palette can navigate to each screen, open a ticket, and trigger safe actions; keyboard-only search and selection work.

### `U-2.13` — Shortcut sheet and keyboard discovery

- Add `?` shortcut sheet grouped by Global, Board, Cockpit, Inbox, Palette.
- Surface shortcuts in tooltips/menus and respect inputs so typing in forms is never intercepted.
- Add an accessible focus-trapped dialog and close-on-Escape behavior.
- **Verify:** `?` opens and closes; shortcuts are documented and match actual handlers; existing keyboard tests pass.

### `U-2.14` — Trust and insight tests

- Add contract tests for audit explorer, metrics windows, eval run list, notifications, and health.
- Add Playwright tests for repo trust, notification deep link, command palette actions, and audit filters.
- Add axe checks for new panels and empty states.
- **Verify:** new tests plus existing 17 pass; bundle under budget; no API response leaks secrets.

---

## Phase 3 — Premium experience

**Goal:** make every review loop feel designed, legible, fast, and memorable without sacrificing truth or accessibility.

**Exit gate:** a new reviewer can complete a full review in under two minutes using only the UI, and a senior operator can export an evidence packet that stands alone.

### `U-3.1` — Scribe review briefing

- Add a short structured Scribe briefing to the ticket packet: what changed, why, proof, risk, uncertainty, and cited evidence rows.
- Render it as a compact top card in the Cockpit with citations to checks/audit lines.
- Never allow the briefing to replace the raw evidence; it is a summary, not a source of truth.
- **Verify:** briefing cites actual check IDs/audit sequences; if absent, the card is hidden with no broken placeholder.

### `U-3.2` — Rich diff viewer

- Parse unified diff into files, hunks, old/new line numbers, additions, deletions, and context.
- Add a file tree, per-file collapse, wrap toggle, copy line/path, and syntax highlighting.
- Preserve `.diff-text` accessible text and all existing test copy.
- **Verify:** multi-file diff navigation works at 1440 and 390px; copy line matches visible line; no untrusted HTML rendering.

### `U-3.3` — Visual diff modes

- Add slider, side-by-side, and difference overlay using `diff_url`.
- Add before/after labels, keyboard slider controls, zoom/fit, and changed-pixel legend.
- Preserve `.visual-slider` and `.visual-after` behavior.
- **Verify:** all modes render in E2E; keyboard can move the slider; images have alt text; large images do not overflow.

### `U-3.4` — Inline review comments data model and API

- Add `review_comments` table: id, ticket_id, file_path, line, side, body, author, created_at, resolved_at, parent_id.
- Add create/list/resolve endpoints, human-auth protected, audit event on create/resolve.
- Enforce length and file path validation. Never allow comments to change ticket state.
- **Verify:** round-trip comment API test; invalid paths rejected; audit row contains ticket and actor but not unbounded body content.

### `U-3.5` — Inline review comments UI

- Add comment affordances on diff lines; render threads alongside lines and a “Review comments” summary.
- Allow reply/resolve; show “view changes since last review” only when data supports it.
- Make threads keyboard accessible and screen-reader labelled.
- **Verify:** creating a comment updates the thread; resolving persists; the diff remains readable with comments hidden/open.

### `U-3.6` — Decision notes and sign-off checklist

- Add a review checklist: spec matches, checks green, no tamper, diffs within appetite, human owns merge.
- Include optional note on approve and required reason on changes/reject.
- Store notes with transition metadata; display in audit and Cockpit timeline.
- **Verify:** checklist state does not falsely block; approve remains explicit; every required reason is recorded.

### `U-3.7` — Settings full pass

- Complete Settings: Appearances (theme, density, motion, transparency), Notifications, Keyboard, Providers, About.
- Show provider configured/not configured without exposing keys; show effective studio config values.
- Persist preferences and allow reset.
- **Verify:** all switches work and persist; no secret is rendered; reset returns to defaults.

### `U-3.8` — Parchment light theme and density modes

- Implement Parchment tokens for long review sessions; default to Obsidian.
- Implement compact/comfortable density via `data-density`; reduce padding and secondary copy, never below 12px type.
- Audit contrast in both themes; ensure images and charts have theme-aware surfaces.
- **Verify:** both themes pass axe contrast checks; density changes layout without overflow; preference persists.

### `U-3.9` — Export and share evidence packet

- Add a “Download evidence” action that exports a standalone packet: spec, diff summary, check results, audit rows, approvals, costs (redacting secrets).
- Add a copy-link action for the current ticket/state query parameters where safe.
- Add a clear note when an export is unavailable on an incomplete ticket.
- **Verify:** exported JSON is valid and matches UI; no credential or private path leaks; download works from the Cockpit.

### `U-3.10` — Mobile and touch pass

- Convert sidebar to drawer, board filter bar to bottom sheet, Cockpit to tabbed columns, and actions to bottom sheets at 390px.
- Ensure 44px touch targets and safe-area padding.
- Add PWA manifest and install metadata if desired.
- **Verify:** no horizontal overflow at 390px; primary actions reachable with one thumb; touch and keyboard paths both pass.

### `U-3.11` — Accessibility and motion polish

- Run a deeper audit than axe: focus order, modal traps, aria-live, table semantics, reduced-motion, 200% zoom, screen-reader names.
- Fix any aria-label misuse; ensure all icons have accessible names or are hidden.
- Review motion timing, transition continuity, and reduced-motion fallback.
- **Verify:** axe 0 critical/serious; manual keyboard path covers every primary flow; 200% zoom does not clip critical controls.

### `U-3.12` — Performance, bundle, and visual regression gate

- Add route-level code splitting for new screens and heavy evidence views.
- Keep gzipped bundle under 256 KB; add a check to CI.
- Capture visual regression snapshots for the five primary screens plus new overlays.
- **Verify:** bundle check passes; CLS 0; no regression in initial paint; screenshot diffs reviewed.

---

## Phase 4 — Enterprise and scale

**Goal:** support teams, explicit permissions, safe policy changes, evaluation campaigns, and an assistant that can explain evidence without escalating privilege.

**Exit gate:** two authenticated humans can collaborate on one repository with enforced permissions, explicit audit trails, and safe controls.

### `U-4.1` — RBAC model and capability API

- Add roles (`admin`, `reviewer`, `viewer`) and capability checks in the API.
- Add a capability set to `/me`; use it to hide/disable actions honestly.
- Enforce permissions server-side; the UI is not the security boundary.
- **Verify:** viewer cannot mutate; reviewer can decide but not edit policy; admin can edit policy; tests cover all role edges.

### `U-4.2` — OIDC sign-in and session management

- Add a server-side OIDC login flow when configured; callbacks, logout, and session cookie settings.
- Keep operator-token mode for local development.
- Add identity display, session expiry, re-auth on 401, and CSRF protection for session writes.
- **Verify:** login/logout flow succeeds with a mocked OIDC provider; expired session returns to sign-in without losing the intended route.

### `U-4.3` — Presence, assignment, and review claims

- Add ticket reviewer assignment using the existing repository reviewer field where suitable.
- Add a claim/assign action with concurrency protection and visible owner.
- Add lightweight presence indicators when safe; do not leak private data.
- **Verify:** two users can see ownership change; double-claim resolves deterministically; audit records assignment changes.

### `U-4.4` — Policy studio

- Provide a reviewed diff-based editor for lane globs, appetites, and trust thresholds.
- Require admin role, confirmation, and audit record; never silently auto-promote lanes.
- Validate YAML/config schema before saving.
- **Verify:** invalid config rejected; changes are auditable; L0 remains locked; no direct file write bypasses validation.

### `U-4.5` — Eval Studio campaigns

- Add campaign creation: suite, candidate profiles, budget cap, and run trigger where safe.
- Compare campaigns, show Pareto frontier, and attach promotion suggestions.
- Require human approval for any profile change.
- **Verify:** a mocked campaign run creates a comparable result; budget cannot be exceeded; no auto-promotion.

### `U-4.6` — Evidence assistant

- Add a contextual assistant limited to the current ticket's spec, diff, checks, stages, and audit rows.
- Answers must cite exact evidence references; no freeform state mutation and no arbitrary repository browsing.
- Label provenance and cost; allow an opt-out.
- **Verify:** answers without citations are rejected; no tool can invoke transitions or file writes; cost is recorded.

### `U-4.7` — Bulk actions and saved views

- Add multi-select on board cards and audit/log tables with scoped bulk actions only when legal.
- Add saved views for filters/time windows.
- Show a preview of affected items and require confirmation.
- **Verify:** bulk action respects each item's legal moves; preview matches results; no partial updates without a clear report.

### `U-4.8` — Notification routing rules

- Add per-user/team rules for Slack, Linear, email, and browser notifications by event, repo, and severity.
- Add quiet hours and digest options.
- Validate delivery failures and expose retry status.
- **Verify:** a test notification reaches a mock channel; rules can be saved and disabled; secrets never appear.

### `U-4.9` — PWA and offline read-only mode

- Add service worker caching for app shell and last-known ticket/review packets.
- Allow read-only inspection while offline; queue no mutations.
- Show clear offline age and “reconnect to act”.
- **Verify:** offline reload shows the app shell and last cached ticket; writes are disabled; reconnect refreshes.

### `U-4.10` — Retention, redaction, and evidence governance

- Add configurable retention windows for audit, blobs, and eval evidence.
- Add redaction of secrets/PII in exports and logs.
- Make deletion policy explicit and auditable; never delete audit rows.
- **Verify:** retention job leaves the ledger verifiable; exports redact known secret patterns; docs updated.

### `U-4.11` — Enterprise E2E and security tests

- Add tests for RBAC, OIDC, policy studio, eval campaign, evidence assistant guardrails, notifications routing, and offline mode.
- Add a security review for new endpoints (authz, injection, path traversal, prompt injection).
- **Verify:** new tests pass, existing suites remain green, and `make test-tamper` + `make test-sandbox` remain green.

### `U-4.12` — Release gate and documentation update

- Update README, upgrade plan, operations, security, and changelog for the new release.
- Add migration notes and upgrade checklist sign-off.
- Capture final screenshots and update the README image set.
- **Verify:** `make check`, frontend tests, bundle, a11y, and visual gates pass; release notes list all new capabilities and known limitations.

---

## Appendix A — Parallel execution dependency graph

```mermaid
flowchart LR
  U01["U-0.1 Baseline"] --> U02["U-0.2 Identity"]
  U02 --> U03["U-0.3 API client"]
  U03 --> U04["U-0.4 Errors/health"]
  U05["U-0.5 Repo API"] --> U06["U-0.6 Workspace"]
  U02 --> U06
  U03 --> U08["U-0.8 Halt/resume"]
  U06 --> U09["U-0.9 New ticket"]
  U06 --> U07["U-0.7 Shell truth"]
  U06 --> U10["U-0.10 Onboarding"]
  U07 --> U11["U-0.11 Preferences"]
  U04 --> U12["U-0.12 P0 tests"]
  U09 --> U12
  U08 --> U12

  U12 --> U11A["U-1.1 Events"]
  U01 --> U12A["U-1.2 Board query"]
  U11A --> U13["U-1.3 Filters"]
  U12A --> U13
  U09 --> U14["U-1.4 Card actions"]
  U09 --> U15["U-1.5 Legal moves"]
  U15 --> U16["U-1.6 Decisions"]
  U15 --> U17["U-1.7 Spec"]
  U15 --> U18["U-1.8 Evidence"]
  U16 --> U19["U-1.9 Audit"]
  U10 --> U1A["U-1.10 Inbox"]
  U15 --> U1B["U-1.11 Recovery"]
  U04 --> U1C["U-1.12 States"]
  U15 --> U1D["U-1.13 Tamper"]
  U1A --> U1E["U-1.14 Workflow tests"]
  U19 --> U1E
  U18 --> U1E

  U05 --> U21["U-2.1 Repositories"]
  U05 --> U22["U-2.2 Trust"]
  U23["U-2.3 Metrics contract"] --> U24["U-2.4 Scorecard"]
  U05 --> U25["U-2.5 Audit API"]
  U25 --> U26["U-2.6 Audit explorer"]
  U27["U-2.7 Eval runs"] --> U28["U-2.8 Eval detail"]
  U29["U-2.9 Notification API"] --> U2A["U-2.10 Notification centre"]
  U04 --> U2B["U-2.11 Health"]
  U12 --> U2C["U-2.12 Palette v2"]
  U2C --> U2D["U-2.13 Shortcut sheet"]
  U24 --> U2E["U-2.14 Trust tests"]
  U26 --> U2E
  U28 --> U2E
  U2A --> U2E

  U16 --> U31["U-3.1 Briefing"]
  U13 --> U32["U-3.2 Diff viewer"]
  U13 --> U33["U-3.3 Visual diff"]
  U32 --> U34["U-3.4 Comment API"]
  U34 --> U35["U-3.5 Comment UI"]
  U16 --> U36["U-3.6 Sign-off"]
  U11 --> U37["U-3.7 Settings"]
  U37 --> U38["U-3.8 Themes"]
  U19 --> U39["U-3.9 Export"]
  U36 --> U3A["U-3.10 Mobile"]
  U3A --> U3B["U-3.11 A11y"]
  U3B --> U3C["U-3.12 Perf"]

  U38 --> U41["U-4.1 RBAC"]
  U41 --> U42["U-4.2 OIDC"]
  U41 --> U43["U-4.3 Presence/assign"]
  U41 --> U44["U-4.4 Policy studio"]
  U28 --> U45["U-4.5 Eval Studio"]
  U39 --> U46["U-4.6 Evidence assistant"]
  U35 --> U47["U-4.7 Bulk/saved views"]
  U2A --> U48["U-4.8 Notification rules"]
  U3A --> U49["U-4.9 PWA/offline"]
  U41 --> U4A["U-4.10 Retention"]
  U42 --> U4B["U-4.11 Enterprise tests"]
  U4A --> U4B
  U4B --> U4C["U-4.12 Release gate"]
```

---

## Appendix B — Failure triage and rollback matrix

| Failure | Symptom | Immediate mitigation | Durable fix |
| --- | --- | --- | --- |
| Missing/expired token | Sign-in gate / 401 loops | Keep current route, show sign-in, preserve intended path | Session refresh, clear auth state, add test for expiry |
| API outage | Error boundary or stale screen | Show last-known + status; block mutations; retry | Health polling, offline state, cache fallback |
| WebSocket drop | “Live” turns offline | Stop optimistic updates; refetch on reconnect | Backoff, dedupe, query invalidation tests |
| Stale decision conflict (409) | Decision modal shows conflict | Refetch ticket, preserve typed reason, explain change | Optimistic version checks, conflict UI |
| Illegal move from UI | Server rejects transition | Disable/remove action; refresh moves | Always source actions from `/moves` |
| Eval/job failure | Eval panel empty or stage fails | Honest error with trace ID; allow retry only if legal | Health status, error-state standard |
| New bundle exceeds budget | CI/check fails | Lazy-load new screen, drop unused dependency | Performance budget gate in CI |
| Accessibility regression | Axe failure or keyboard trap | Fix before release; keep modal focus management | Add tests to every phase gate |
| Notification spam | Bell unusable | Group and dedupe; respect read state | Derived signals + server persistence for multi-user |
| Parchment contrast failure | Axe contrast violations | Keep Obsidian default; fix tokens | Dual-theme visual + axe tests |

---

## Appendix C — Test contract matrix

| Contract | Preserve | New coverage |
| --- | --- | --- |
| Flow board | `.lane`, `.card`, `.wip-meter`, `.lock` | Repo scope, filters, new ticket visibility |
| Cockpit | `.cockpit .column`, `.diff-text`, `.gate-checks`, `.decision`, `.pr-link`, `.trace-drawer`, `.tamper-banner`, `.visual-diff` | Legal moves, decision reasons, audit tab, evidence drawer |
| Inbox | `.escalation`, option pills, `J/K` | Custom answer, answered history, optimistic failure |
| Team | `.maker-checker`, `.roles li`, `.lane-row`, `.eval-profile`, `.pareto-chart` | Run selector, trust trajectory |
| Metrics | `.chain`, `Audit chain verified`, `Tickets: 3` | DORA windows, audit explorer, chain details |
| Global | `⌘K`, quick jump placeholder and label, `1`–`4` | Palette commands, shortcut sheet, auth gate |
| Quality | axe 0 critical/serious, CLS 0, no overflow at 1440/1280/390 | Both themes, 200% zoom, keyboard-only flows |
