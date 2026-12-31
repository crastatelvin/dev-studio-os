# Dev Studio OS — Premium Product & UI Upgrade Plan

**Status:** Proposed — research and audit complete, no implementation started  
**Baseline:** Obsidian Atelier UI cut on top of `dd6a2c2` working tree  
**Primary question:** What does Dev Studio OS need to feel and behave like a premium, daily-driver engineering product rather than a beautiful demo cockpit?

**Companion documents:** [`UI_PREMIUM_PLAN.md`](UI_PREMIUM_PLAN.md) (64-task playbook) · [`UI_PREMIUM_IMPLEMENTATION_PLAN.md`](UI_PREMIUM_IMPLEMENTATION_PLAN.md) (delivery slices) · [`UI_PREMIUM_CHECKLIST.md`](UI_PREMIUM_CHECKLIST.md) (tracker) · [`UI_UX_DESIGN_PLAN.md`](UI_UX_DESIGN_PLAN.md) · [`UI_IMPLEMENTATION_PLAN.md`](UI_IMPLEMENTATION_PLAN.md) · [`OPERATIONS.md`](../OPERATIONS.md) · [`SECURITY.md`](../SECURITY.md)

---

## 0. Executive verdict

The visual direction is right. The information architecture is right. The backend is deeper than the interface currently admits.

Today the cockpit is a **read-mostly evidence viewer**: five screens, strong typography, a clean visual language, thoughtful test coverage, and a calm review flow. It is not yet a product someone can run their week inside.

The gap is not “more pages.” The gap is **closed loops**:

- A human cannot sign in, choose a repository, create a ticket, or start work from the UI.
- The app connects a WebSocket but never consumes its events, so live work is not actually live.
- The state machine exposes legal moves at `/tickets/{id}/moves`, but the UI hardcodes three decision buttons.
- Repositories, trust promotion, per-repo budgets, audit history, eval run detail, and stage checks exist in the backend and have no UI.
- Several visible affordances are dead or misleading: the disabled **New ticket** button, the inert **Hold to halt** control, and the static workspace/operator identity.
- The “DORA” screen currently shows status totals and spend, not DORA or outcome metrics.
- Every action is missing a reason, a confirmation, or a recoverable path.

The target is not a chat window bolted onto a dashboard. It is a **review operating system**:

> Open the studio → see what needs a human → inspect the proof → decide with context → see the result land in the audit ledger.

### North-star targets

| Target | Why it matters |
| --- | --- |
| **Zero dead controls** | Every interactive element either works, is disabled with an explanation, or is removed. |
| **Review verdict in under 2 minutes** | The human should reach an evidence-backed decision without hunting through tabs. |
| **Every action is sealed in the audit chain** | No UI action bypasses the transition service; every consequence has a reason and a sequence number. |
| **A new operator reaches their first ticket in under 10 minutes** | Sign in → repository → ticket → running studio, with no README archaeology. |
| **Live state is truly live** | WebSocket events update the current screen, invalidate caches, and announce changes. |
| **Every list has loading, empty, error, and recovery states** | No blank screens, no silent empty arrays on auth failure, no dead ends. |
| **No regression to WCAG 2.2 AA or the bundle budget** | Premium means accessible, fast, and predictable. |

---

## 1. Current-state audit

### 1.1 What already works

- **Five-screen shell:** Studio Floor, Review Cockpit, Escalation Inbox, Team & Eval Lab, Trust & Telemetry.
- **Obsidian Atelier visual system:** obsidian surfaces, Newsreader display type, Geist UI type, copper accent, drafting grid, restrained motion.
- **Core proof surfaces:** spec, diff, tamper warning, checks, spend, visual diff, trace, and decision bar.
- **Keyboard foundation:** `J/K` inbox navigation, `1`–`4` route jumps, `⌘K` quick jump, `[` sidebar collapse.
- **Accessibility and stability baseline:** axe-clean screens, CLS 0, no overflow at 1440/1280/390, 17 Playwright tests.
- **A serious backend:** state machine, audit chain, sealed tests, cross-family routing, per-repo trust, budgets, workers, events, evals, repositories.

### 1.2 The gap table

| Area | What exists today | What is missing for a premium product |
| --- | --- | --- |
| **Identity** | `STUDIO_HUMAN_TOKEN` or OIDC bearer tokens; token read from `localStorage` on the client. | Sign-in screen, sign-out, token/SSO flow, operator identity, auth-expiry state, safe session storage. |
| **Workspace** | Static “atelier / local” switcher. | Real repository selector backed by `/repositories`, repo context, environment, repo budgets. |
| **Ticket creation** | “New ticket” button disabled. | Create form, appetite controls, create-and-start, validation, repo/lane selection. |
| **Ticket actions** | Three hardcoded human-review decisions. | `GET /tickets/{id}/moves` driven actions for every state: approve spec, request changes, reject, recover, re-run, re-seal. |
| **Reasoning** | Decision sends a fixed reason string. | Required reason for changes/rejections, optional note for approval, confirmation dialog, post-action state. |
| **Live updates** | WebSocket opens and the connection dot changes. No `message` handler. | Event consumption, query invalidation, reconnect/backoff, “N updates” announcement, reconnection status. |
| **Evidence** | Trace is a `<details>` containing text. | Stage drawer with model, tokens, latency, cost, check output, command tail, and blob links. |
| **Audit** | Chain verification on the metrics screen. | Per-ticket audit timeline, ledger explorer, anchor status, first bad sequence, filtered search. |
| **Repositories** | Endpoints exist; no screen. | Repo list, add-repo flow, repo detail, budget ceiling, trust report, reviewer assignment. |
| **Trust** | Endpoint exists; no screen. | Per-glob trust progress, locked L0 paths, clean-PR progress, non-binding promotion suggestions. |
| **Board** | Fetches tickets with no filter UI. API already supports `state`, `lane`, `repo_id`, `limit`, `offset`. | Search, repo/lane/risk filters, sorting, pagination, saved views, shareable filter URLs. |
| **Metrics** | Total tickets, spend, status distribution, chain status. | Real DORA and outcome metrics: cost/merged PR, review minutes, pass@1, revert rate, rework rate, time series, per-repo breakdown. |
| **Evals** | Latest comparison only. `/evals/runs/{id}` detail unused. | Run selector, profile detail, comparison, run history, trigger/compare flows, regression cases. |
| **Halt** | “Hold to halt” button does nothing except close Quick Jump. | Real audit-safe halt/resume flow with confirmation, event broadcast, and visible studio state. |
| **Notifications** | Sonner toasts only. | Notification center, unread state, grouping, deep links, mark-as-read, browser notifications, rules. |
| **Search** | Quick jump over ticket list. | Search across tickets, escalations, repos, audit events, eval runs, and actions. |
| **Settings** | None. | Operator profile, appearance, density, theme, notifications, shortcuts, provider status, repo defaults. |
| **Onboarding** | Empty states exist on some screens. | First-run checklist, connect repo, create first ticket, explain “sealed tests” and “cross-family review” in context. |
| **Error handling** | Per-screen error strings on some screens. | Global error boundary, retry buttons, auth-expiry recovery, offline/connection states, stale-data indication. |
| **Mobile** | No overflow at 390px. | Real touch layout, mobile drawer, bottom sheet forms, 44px targets, readable diff/evidence modes. |
| **Enterprise** | OIDC verification exists server-side. | Role model, permission-aware UI, multi-user identity, assignment, collaboration, SSO onboarding. |

### 1.3 Dead or misleading controls

These are P0 because a premium tool cannot afford controls that lie.

1. **Hold to halt** — currently a button with no operational consequence. Implement a real pause/resume path or remove it. The design should be: hold/press-and-hold → confirmation modal → `POST /api/v1/studio/halt` → audit event → broadcast → persistent “Studio paused” banner.
2. **New ticket** — currently disabled. Implement the creation dialog and `POST /api/v1/tickets`.
3. **Workspace switcher** — static markup. Replace with a real repo popover backed by `/repositories`.
4. **Operator identity** — hardcoded “Dev Crasta / Human lead”. Replace with authenticated identity and a sign-out menu.
5. **Live pill** — connects but never processes events. Either wire it to real data invalidation or label it as raw socket status only; the former is the actual product.
6. **Topbar connection state** — “Local” is ambiguous. Show socket state, API health, and last sync time separately.

### 1.4 Backend capability already waiting for a UI

These routes exist and are not, or not fully, used by the current frontend:

| Route | Capability | UI opportunity |
| --- | --- | --- |
| `GET /api/v1/repositories` | Repository list | Workspace switcher, repo page, ticket creation. |
| `POST /api/v1/repositories` | Register a repo | Onboarding and Add repository flow. |
| `GET /api/v1/repositories/{id}/trust` | Per-glob trust report | Trust trajectory and promotion suggestions. |
| `POST /api/v1/tickets` | Open a ticket | New ticket dialog. |
| `POST /api/v1/tickets/{id}/run` | Run a stage | “Run next stage” / recovery controls. |
| `GET /api/v1/tickets/{id}/moves` | Legal moves for an actor | State-aware action bar. |
| `GET /api/v1/audit/{ticket_id}` | Ticket ledger rows | Audit timeline and timeline tab in Cockpit. |
| `GET /api/v1/audit/verify` | Chain integrity (`ok`, `anchored`, `detail`, `first_bad_seq`) | Full-chain details and failure diagnostics. |
| `GET /api/v1/tickets/{id}/stages/{stage_run_id}/checks` | Stage check detail | Expandable check logs in evidence drawer. |
| `GET /api/v1/evals/runs/{run_id}` | Full eval run detail | Eval run history and profile drilldown. |
| `GET /api/v1/healthz` | API health | Connection diagnostics and status page. |
| `GET /api/v1/tickets?state=&lane=&repo_id=&limit=&offset=` | Server-side filters | Board filters and pagination. |

### 1.5 Existing test contracts to preserve

The current Playwright suite is a valuable safety net. Any upgrade should keep or intentionally evolve these contracts, not delete them:

- `.lane`, `.card`, `.wip-meter`, `.lock`
- `.cockpit`, `.column.spec`, `.column.diff`, `.column.evidence`, `.diff-text`, `.gate-checks`
- `.decision[data-decision='approve']`, `.pr-link`, `.trace-drawer`, `.visual-diff`, `.visual-slider`, `.visual-after`
- `.tamper-banner`, `.tamper-line`, `.escalation`, `.maker-checker`, `.roles li`, `.lane-row`, `.eval-profile`, `.pareto-chart`, `.chain`
- Keyboard: `J/K`, `1`–`4`, `⌘K` quick jump, Enter navigation to `/t/ticket-1`
- Copy: `WIP review load: 1 / 5`, `Spend: $0.4213 / $2.50`, `Audit chain verified`, `Tickets: 3`, `DS-03 lock: Builder and Reviewer are different families`

---

## 2. Research synthesis

### 2.1 What premium developer tools have in common

**1. The command menu is the product’s front door.**  
Linear’s command menu is a fuzzy search over actions and objects with shortcuts printed beside every item. The best implementations teach the keyboard while preserving a mouse path. The lesson for Dev Studio OS: Quick Jump should become a command surface that can open screens, search tickets, switch repos, create tickets, and answer escalations.

**2. Real-time and optimistic are expectations, not extras.**  
Linear’s product feels native because updates arrive without refreshes and state changes apply immediately, with failure handled honestly. The lesson: wire the WebSocket to cache invalidation, add optimistic updates for low-risk actions, and never let a silent update overwrite a human’s in-progress form.

**3. Notifications must respect attention.**  
Modern notification centres group activity, prioritize what needs a human, show unread state, and deep-link to context. A bell with a raw event stream is noise. For Dev Studio OS, notifications should be opinionated: escalations, tamper warnings, human reviews, budget ceilings, failed audits, and queue stalls.

**4. Agent observability must join trace, cost, and outcome.**  
The strongest AI observability products connect what the agent did (traces, tool calls), what it cost (tokens, dollars), and what it produced (ticket, PR, accepted/reworked result). A cost dashboard with no outcome is an invoice; a trace with no cost is a debugging aid. Dev Studio OS already has the raw pieces. The UI should join them into a single review narrative.

**5. Code review is a decision product, not a comment box.**  
Code review tools win by reducing noise and making the important line obvious. The upgrade should keep the evidence-first layout, add a generated review briefing, make diffs legible, and attach inline comments only where a line can be acted on.

**6. Enterprise trust is built from identity, permissions, and immutable history.**  
RBAC comes before SSO; audit logs must record permission changes and consequential actions; high-risk operations need step-up confirmation. This aligns with `DS-01` and `DS-09`. The UI should make trust visible, not keep it in a README.

### 2.2 Design implications

| Research signal | Dev Studio OS response |
| --- | --- |
| Command-first, keyboard-optional | Command palette v2 + shortcut cheat sheet + visible shortcut hints in menus. |
| Real-time optimism | WebSocket event bus + query cache invalidation + optimistic answer/decision flows with rollback. |
| Notifications as triage | Notification centre grouped by “Needs you”, “Studio activity”, “System”. |
| Trace + cost + output | Review Cockpit header + outcome scorecard + per-ticket cost attribution. |
| Low-noise code review | Review briefing, rich diff viewer, evidence drawer, decision confirmation. |
| Enterprise access | Sign-in gate, operator identity, roles, audit explorer, and secure session handling. |
| AI as copilot, not autopilot | Contextual “Ask the evidence” assistant that cites ticket rows and never performs transitions. |

---

## 3. Target experience

### 3.1 Navigation map

Keep the current primary routes stable. Add surfaces where the object model demands it.

| Area | Route | Primary job |
| --- | --- | --- |
| Studio Floor | `/` | Read the whole studio in five seconds and start work. |
| Review Cockpit | `/t/:ticketId` | Inspect proof and make the human decision. |
| Escalation Inbox | `/inbox` | Resolve ambiguity and unblock the studio. |
| Team & Eval Lab | `/team` | Understand the pod, model quality, and routing. |
| Trust & Telemetry | `/metrics` | Verify outcomes, cost, reliability, and ledger integrity. |
| Repositories | `/repositories` | Onboard repos, inspect budgets and trust. |
| Settings | `/settings` | Operator, appearance, notifications, shortcuts, providers. |
| Onboarding | `/onboarding` | First-run guided setup for a new deployment. |
| Audit explorer | `/metrics/audit` (or tab) | Search and inspect ledger events. |

### 3.2 Global surfaces

1. **Auth gate** — `Sign in with SSO` when OIDC is configured; `Operator token` for local development; clear “only a human can approve” explanation.
2. **Workspace switcher** — repository + environment dropdown, with recent repos and a link to manage repositories.
3. **Command palette v2** — `⌘K`; groups: Navigate, Act, Tickets, Repositories, Recent; every row shows its shortcut.
4. **Notification centre** — bell with unread count; grouped feed; mark all read; deep links.
5. **Quick create** — a single primary button with `Create ticket` and `Create & start`.
6. **Status cluster** — API health, socket state, last sync time, no ambiguous “Local”.
7. **Shortcut sheet** — `?` opens a printable keyboard map.
8. **Operator menu** — identity, sign out, preferences, version.

### 3.3 UX principles for every new feature

- If the backend cannot do it, the UI must not pretend it can.
- Destructive or irreversible actions need a confirmation with the consequence in plain language.
- Every action must explain what changed and provide a recovery path where possible.
- Critical path actions need a loading state, a success state, and an error state.
- Filter, selection, and tab state belongs in the URL so it is shareable and survives refresh.
- Modals are for decisions and short forms; evidence lives in drawers and panels, not modals.
- The review surface must remain readable with a 30-line diff or a 3,000-line diff.
- Colour is semantic: copper for action, green for verified, amber for human attention, coral for tamper/stop, ice for guidance, violet for AI provenance.

---

## 4. Prioritized feature catalogue

Effort is a t-shirt estimate for a small team: **S** ≈ 0.5–1 day, **M** ≈ 2–4 days, **L** ≈ 1–2 weeks.

### P0 — Make it a real product

| ID | Feature | Why it matters | Effort |
| --- | --- | --- | --- |
| P0-01 | Authentication gate, operator identity, sign-out | Removes the manual `localStorage` token ritual and establishes who is acting. | M |
| P0-02 | Repository onboarding + workspace switcher | Turns “atelier / local” into a real multi-repo workspace. | M |
| P0-03 | Ticket creation and create-and-start | Makes the primary studio action possible from the UI. | M |
| P0-04 | WebSocket event integration | Turns the studio from a snapshot into a live workspace. | M |
| P0-05 | Legal-move action bar with confirmations and reasons | Replaces hardcoded decisions with the real state machine contract. | M |
| P0-06 | Evidence drawer and per-stage check logs | Makes the proof inspectable rather than a one-line trace. | M |
| P0-07 | Per-ticket audit timeline | Connects decisions to the immutable ledger the product sells. | S |
| P0-08 | Board search, filters, sorts, and pagination | Makes the board usable beyond a handful of demo tickets. | S |
| P0-09 | Real halt/resume or remove the control | Eliminates a dead control in the most trust-sensitive part of the UI. | M |
| P0-10 | Error boundaries, auth expiry, retry, empty states | Prevents blank screens and silent failures. | S |
| P0-11 | Preserve and extend E2E contract tests | Keeps the UI safe to evolve. | S |
| P0-12 | Repo health + queue/worker status panel | Surfaces the operational state behind the studio. | S |

### P1 — Make it feel premium

| ID | Feature | Why it matters | Effort |
| --- | --- | --- | --- |
| P1-01 | Review briefing (Scribe summary) | Lets a reviewer understand scope, risk, and proof in 15 seconds. | M |
| P1-02 | Rich diff viewer | Makes real diffs legible: file tree, line numbers, syntax colour, copy, wrap. | M |
| P1-03 | Visual diff modes | Uses `diff_url`, overlay, side-by-side, zoom, keyboard slider, and changed-pixel legend. | M |
| P1-04 | Notification centre | Gives attention a durable home instead of toast archaeology. | M |
| P1-05 | Command palette v2 + shortcut sheet | Makes the whole app keyboard-addressable. | M |
| P1-06 | Inbox upgrades: custom answer, answered history, 1/2/3, undo | Makes escalations genuinely resolvable in seconds. | S |
| P1-07 | Trust trajectory view | Shows per-glob clean PRs, locks, and non-binding promotion suggestions. | M |
| P1-08 | Repo budgets and per-repo spend | Prevents one repo from consuming the studio’s capacity. | S |
| P1-09 | Real DORA + outcome scorecard | Aligns the dashboard with the project’s own research thesis. | L |
| P1-10 | Eval Lab run history and comparison | Turns evals from a static chart into a decision tool. | M |
| P1-11 | Audit explorer | Makes the immutable chain searchable and inspectable. | M |
| P1-12 | Settings, density modes, Parchment theme | Lets operators fit the studio to their environment. | M |
| P1-13 | Inline review comments + decision notes | Moves review from a single verdict to actionable feedback. | L |
| P1-14 | Evidence packet export/share | Makes a review portable for external reviewers and audits. | M |

### P2 — Make it enterprise

| ID | Feature | Why it matters | Effort |
| --- | --- | --- | --- |
| P2-01 | RBAC and multi-user roles | Separates Admin, Reviewer, and Viewer permissions. | L |
| P2-02 | SSO onboarding and SCIM | Removes manual identity management for teams. | L |
| P2-03 | Presence, claims, mentions, and assignments | Makes the human side of the studio collaborative. | L |
| P2-04 | Policy studio | Safe, auditable editing of lane globs, budgets, and review rules. | L |
| P2-05 | Eval Studio campaigns | Run golden suites, compare candidates, promote with evidence. | L |
| P2-06 | “Ask the evidence” assistant | Cites audit, stage, and diff records; never mutates state. | M |
| P2-07 | Bulk actions and saved views | Makes large queues operational. | M |
| P2-08 | PWA/read-only offline mode | Lets reviewers triage on the move. | M |
| P2-09 | Advanced notification routing | Slack/Linear/email rules by event, repo, and severity. | M |
| P2-10 | Evidence redaction and retention controls | Enterprise export and privacy requirements. | L |

---

## 5. Screen-by-screen upgrade specs

### 5.1 Global shell

**Current:** sidebar, topbar, collapse, `⌘K` quick jump, connection pill, operator block, mobile nav.

**Upgrade:**

- **Auth gate:** if no valid credential, render a focused sign-in panel instead of an empty app. Show “Operator token” and, when configured, “Sign in with SSO”. On success, store only what is needed and fetch `/me`.
- **Workspace switcher:** click opens a popover with repositories, ticket counts, current repo, and “Manage repositories”. Selecting a repo sets a global repo scope and updates board/cockpit/default ticket-creation repo.
- **Operator menu:** real identity, role, sign out, preferences, build version.
- **Command palette v2:** add command groups:
  - `Navigate` — Studio Floor, Inbox, Pod, Trust, Repositories, Settings.
  - `Act` — New ticket, Refresh data, Toggle density, Halt studio, Open shortcuts.
  - `Tickets` — fuzzy search across title, serial, status, repo, lane.
  - `Repositories` — switch repo, manage.
  - `Recent` — recently opened tickets.
  - Show shortcut chips next to commands; rows must be keyboard reachable and labelled.
- **Notification bell:** unread count, grouped panel, deep links, mark-all-read.
- **Status cluster:** API health (`/healthz`), socket state, last event time, explicit offline/reconnecting states.
- **Halt studio:** hold-to-confirm or press → confirmation dialog with scope and consequence; resume path is equally clear. The action writes an audit event and broadcasts to all clients.

**Acceptance criteria:** keyboard user can reach every primary action in two keystrokes or fewer; every global control has a real endpoint or is removed; no hardcoded operator name; no ambiguous “Local” badge.

---

### 5.2 Studio Floor

**Current:** seven lanes, WIP meter, ticket cards, static New ticket, no filters.

**Upgrade:**

- **Header actions:** enabled `New ticket`; optional `Focus attention` filter for human review/tampered tickets; spend vs. budget indicator; last sync time.
- **Filter bar:** repo, lane, risk, status, search by title/serial, sort by priority/created/cost. Sync to URL, e.g. `/`?q=pager&repo=...&lane=L1.
- **Board behavior:**
  - retain horizontal lanes; add lane overflow menu: filter, sort, open lane count.
  - cards show risk tier, attempt count, age, next-action hint, and per-ticket cost.
  - hover/focus actions: Open, Copy case ID, Run/Retry if legal, Answer escalation if linked.
  - support keyboard focus order across cards; no drag-only action.
- **New ticket dialog:**
  - fields: repo, title, body, lane, risk tier, priority, max cost, max attempts, max diff lines, max wall minutes.
  - default values loaded from studio config; inline validation; a lane/risk explanation.
  - actions: `Create ticket` and `Create & start` (create then request the legal INTAKE → SPEC_DRAFTING transition).
  - after creation: toast with link, close modal, board refresh/live update.
- **Live state:** WebSocket events trigger a debounced board refresh. If the user is typing in a dialog or scrolling, show an “N updates available” pill instead of shifting the board underneath.
- **States:** per-lane empty copy, global empty onboarding, API error with retry, auth expired with sign-in link, loading skeletons matching final card heights.

**Acceptance criteria:** any ticket can be found by text, repo, lane, and state; new ticket reaches the board without a reload; every card action either exists in the API or is not shown; WIP meter remains exact.

---

### 5.3 Review Cockpit

**Current:** spec, diff, tamper, evidence, visual diff, trace, three hardcoded decisions.

**Upgrade:**

- **Header:** ticket serial, repo, lane, risk, attempt count, PR link, spend vs ceiling, review status, “last reviewed” timestamp.
- **Move-driven action bar:** fetch `GET /tickets/{id}/moves?actor=human`. Render only the legal moves for the current state. For `HUMAN_REVIEW`, keep the three primary actions; for `SPEC_REVIEW`, show Approve spec / Request changes / Reject; for `BLOCKED_*`, show the recovery moves; for `REVIEWING`, no human merge.
- **Decision confirmation:**
  - `Approve` → confirmation summary: what will happen next, spend, checks, and “This creates an audit entry and queues the merge path.” Optional reviewer note.
  - `Request changes` → required feedback textarea; the reason is sent in the transition and shown in the ticket timeline.
  - `Reject` → required reason and consequence statement.
  - After success, update the ticket state, show the resulting audit sequence, and animate the state badge.
- **Review briefing (P1):** a short Scribe-authored summary card at the top: what changed, why, risk, what is proven, what remains uncertain. It must link to the evidence rows it references.
- **Spec panel:** full goal, requirements, observable checks, allowed paths, test plan, spec approval metadata. Copy spec / copy requirement.
- **Diff panel:**
  - rich diff view: file tree, add/delete counts, line numbers, syntax highlight, copy, wrap toggle, collapse files.
  - preserve the accessible plain-text version in `.diff-text` for screen readers and tests.
  - inline comments anchored to lines (P1; requires new API/DB).
- **Tamper panel:** show every tamper row, file path, expected/actual seal, affected test, and a clear “blocked until human re-seal” CTA if legal.
- **Evidence panel:**
  - stage timeline with role, model, attempt, outcome, tokens, cost, latency.
  - click a stage → drawer with check results, command tail, output excerpt, blob links.
  - expandable checks with pass/fail/pending, exit code, and full output tail.
  - visual diff modes: slider, side-by-side, difference overlay; keyboard-controlled slider; `diff_url` support.
- **Trace drawer:** rename to Evidence Drawer; tabs: System, Model, Cost, Checks. Include request, response, token and latency details, and copy/download links.
- **Audit tab:** timeline from `GET /audit/{ticket_id}` showing sequence, actor, event, timestamp, row hash, and expandable details.
- **States:** not-found, auth error, partial data, no diff yet, tamper detected, no visual diff, and an explicit “waiting on machine gate” state.

**Acceptance criteria:** only legal moves can be clicked; every decision requires the right reason; the UI never offers approve for a tampered ticket; user can reconstruct what happened from the audit timeline in one place.

---

### 5.4 Escalation Inbox

**Current:** list with selection, J/K, one-click option pills, AI recommendation.

**Upgrade:**

- **Header:** open count, response-time statistic, “history” tab.
- **Tabs:** Open / Answered (API query or separate endpoint), with counts.
- **Selected detail:**
  - affected ticket link and status;
  - recommendation with rationale and confidence if available;
  - context key/value pairs, rendered safely;
  - custom answer textarea (currently only option pills), validation, and `Send answer`.
- **Keyboard:** `J/K` select, `Enter` open ticket, `1`/`2`/`3` answer a chosen option with confirmation for non-undoable choices, `C` focus custom answer, `Esc` clear.
- **Optimistic answer:** remove on success immediately; failure restores the row with an error toast. Undo can be a P1 backend extension; otherwise keep the server-confirmed action.
- **History:** answered questions with answer, answered_by, timestamp, and linked ticket. Useful for audit and training.
- **Context rail:** show the trust/impact explanation: why the studio cannot decide this; link to the spec and relevant evidence.

**Acceptance criteria:** custom answer works; no action fires from a stale row; keyboard-only user can answer; selection and list state survive refresh via URL.

---

### 5.5 Team & Eval Lab

**Current:** role cards, maker-checker lock, lanes, latest eval comparison + Pareto chart.

**Upgrade:**

- **Role cards:** click opens role detail with configured model, provider/family, rates, recent stage runs, and cost attribution.
- **Maker-checker:** explanatory popover with the current assignment and the “why” of cross-family review; keep the `data-ok` contract.
- **Routing lanes:** show path globs, locked status, and “View tickets in this lane” link to filtered Studio Floor.
- **Eval Lab:**
  - run selector and batch metadata (`suite`, `batch_id`, timestamp);
  - multi-run comparison and deltas;
  - profile drilldown using `GET /evals/runs/{run_id}`;
  - point tooltips and click-to-filter;
  - trigger suite or rerun when a safe API exists (P2);
  - regression cases generated from reverts and dogfood findings.
- **Trust trajectory (P1):** per-repo trust report with clean PR progress, required threshold, locked L0 paths, reverts/tampers, and suggestion cards. Make it clear that promotion is suggest-only.
- **Empty state:** explain how to run the golden suite and link to the CLI command.

**Acceptance criteria:** every role and eval metric has a drilldown; no eval chart point is a dead end; E2E still sees `.maker-checker`, `.roles li`, `.lane-row`, `.eval-profile`, `.pareto-chart`.

---

### 5.6 Trust & Telemetry

**Current:** total tickets, spend, status distribution, chain verified.

**Upgrade:**

- **Outcome scorecard (P1):**
  - cost per merged ticket;
  - median human review time;
  - change failure rate (reverts / merged);
  - rework rate (changes requested / reviewed);
  - pass@1 from golden evals;
  - WIP review pressure;
  - active blocked/tampered count.
  - Time ranges: 24h / 7d / 30d / all.
- **Charts:**
  - ticket flow over time;
  - cost by role/model/repo;
  - review latency distribution;
  - pass@1 vs median cost;
  - avoid chart library bloat; use the existing SVG/Pareto style and add time-series charts only where they answer a question.
- **Audit panel:** display `ok`, `anchored`, `first_bad_seq`, last verification timestamp, and a link to the full audit explorer.
- **Audit explorer:** filter by ticket, actor, event type, time; copy row hash; export JSON.
- **Repo budgets:** per-repo ceiling, spend, remaining, projected month-end, and warning thresholds.
- **Health:** API health, queue depth, worker leases, oldest running stage, provider reachability (with clear unknown vs. failed states).

**Acceptance criteria:** labels use real DORA/outcome definitions, not vanity metrics; every number links to its source; the chain panel makes anchored vs. unanchored explicit; numbers have consistent units.

---

### 5.7 Repositories page (new)

- Repository cards: name, GitHub full name, default branch, local path (redacted/relative), ticket counts, budget usage, trust status.
- Add repository dialog: name, local path, default branch, GitHub full name; validation matching the backend (no `..`, NUL, allowed roots).
- Repo detail: budget ceiling, reviewer assignment, lane globs, trust report, recent tickets, open escalations.
- Be explicit when a field is read-only because the backend does not support updates yet.

**API needs:** extend `RepositoryOut` with budget ceiling, trust summary, counts; add `PATCH /repositories/{id}` for budget/reviewer updates if editable.

---

### 5.8 Settings & onboarding (new)

- **Settings sections:** Operator, Appearance, Notifications, Keyboard, Providers & integrations, About/version.
- **Appearance:** density (comfortable/compact), theme (Obsidian / Parchment light), reduced motion, reduce transparency. Persist locally and respect system preferences by default.
- **Onboarding checklist:** 1) sign in, 2) register a repo, 3) configure provider or confirm mock mode, 4) create a ticket, 5) watch the first run. Show progress with links.
- **Help affordances:** inline definitions for “sealed”, “cross-family”, “audit chain”, “L0”. Link each to its evidence/build phase in the acceptance criteria.

---

## 6. Data & API requirements

### 6.1 Minimal backend additions

| Endpoint | Change | Needed for |
| --- | --- | --- |
| `GET /api/v1/me` | Return operator id/email/display name, roles, auth method, feature flags. | Sign-in, operator menu, permissions. |
| `POST /api/v1/studio/halt` and `POST /api/v1/studio/resume` | Human-only pause/resume with reason, audit event, broadcast. | Working halt control. |
| `PATCH /api/v1/repositories/{id}` | Update budget ceiling, reviewer assignee, maybe repo metadata. | Repository management. |
| `GET /api/v1/tickets` | Add `q`, `risk_tier`, `sort`, and expose total/cursor metadata. | Board search/filter/pagination. |
| `GET /api/v1/notifications` and read endpoints | Grouped, durable notifications with read state. | Notification centre. |
| `GET /api/v1/evals/runs` | List run summaries. | Eval run selector. |
| `GET /api/v1/metrics` or `/scorecard` | Add outcome/DORA time windows and breakdowns. | Trust & Telemetry. |
| `GET /api/v1/audit` | Global paginated audit search (ticket, actor, event, time). | Audit explorer. |
| `GET /api/v1/healthz` already exists | Surface queue/worker/provider detail through a safe status endpoint. | Health diagnostics. |
| Ticket transition metadata | Accept and store structured review notes/checklist; preserve audit reason. | Decision confirmations and inline review comments. |

All state-changing UI actions must continue to go through the audited transition service. New endpoints must fail closed, validate input, and add an audit row where the action is consequential.

### 6.2 Event contract

The WebSocket should deliver typed, coalesced events. The UI should treat REST as the record and the socket as invalidation:

```text
ticket.updated   → invalidate ticket, board, notification count
escalation.created / answered → invalidate inbox and badge
audit.appended   → append to visible ticket timeline if open
eval.completed   → invalidate eval tables
studio.halted    → show paused banner and disable run controls
```

Requirements: reconnect with exponential backoff, resubscribe/mint a new single-use ticket, deduplicate events, ignore unknown types, and never let a socket event mutate a form the user is editing.

### 6.3 Caching and optimistic UI

- Adopt a small server-state layer (TanStack Query or equivalent) for request caching, retries, background refetch, and mutation invalidation.
- Low-risk actions (answer escalation, toggle preference) can be optimistic. High-risk actions (approve/merge, reject, halt) wait for server confirmation.
- Disable duplicate submission, persist an idempotency key for ticket creation, and show a precise error if the transition conflicts with newer state.

---

## 7. Frontend architecture upgrades

| Area | Recommendation |
| --- | --- |
| Server state | Add TanStack Query; centralize typed API client; generate/validate from OpenAPI. |
| Forms | React Hook Form + Zod for ticket creation, repo onboarding, custom answers, settings. |
| Overlays | Accessible primitives for dialogs, popovers, drawers, tabs, switches (Base UI or equivalent). |
| State | URL for filters/tabs/selection; local preference store for theme/density/sidebar; server cache for entities. |
| Routing | Keep existing paths; lazy-load new heavy screens; add route-level error boundaries. |
| Realtime | One WebSocket manager with reconnect and typed event dispatch; screens subscribe to invalidation keys. |
| Tests | Preserve all old E2E selectors; add `.new` tests per feature; contract tests for every API addition. |
| Bundle | Keep gzipped JS under 256 KB; split charts and new pages; no mega chart library unless budget allows. |
| Untrusted content | Keep all ticket bodies, diffs, model output, and audit text inert. Never use `dangerouslySetInnerHTML`. |

Recommended component inventory to build once and reuse: `PageHeader`, `FilterBar`, `DataTable`, `Drawer`, `ConfirmDialog`, `ReasonDialog`, `StatusBadge`, `CostMeter`, `AuditTimeline`, `StageList`, `DiffViewer`, `VisualDiff`, `NotificationMenu`, `CommandPalette`, `EmptyState`, `ErrorState`, `Skeleton`, `Toast`.

---

## 8. Design system upgrades

- Move from ad-hoc CSS variables/hex values to the token hierarchy already described in [`UI_UX_DESIGN_PLAN.md`](UI_UX_DESIGN_PLAN.md): primitive → semantic → component, in Tailwind v4 `@theme`.
- Implement **density modes** (`comfortable` / `compact`) as a root data attribute; compact reduces padding and secondary copy, never below 12px type.
- Implement **Parchment** light theme for long reviews; keep Obsidian as default. Preview via a settings toggle; respect `prefers-color-scheme` only for first-run default.
- Keep motion narrative: page transitions, card hovers, list reorders, proof-rail reveals, decision confirmation. Respect `prefers-reduced-motion`; no continuous ambient loops except the calm connection pulse.
- Add an **AI provenance** colour and small model-family sigils where a model or agent produced evidence.
- Add **copy affordances** (case ID, hashes, PR link, diff lines) with a consistent icon and toast.
- Build states as first-class components: loading, empty, error, partial, stale, read-only, permission-denied, and offline.

---

## 9. Security, permissions, and audit

- **Authentication:** never require a human to paste a token into localStorage as the primary flow. For local mode, use memory/session storage or a short-lived session; for production, use OIDC. Add a server-issued session cookie with `HttpOnly`, `SameSite=Strict`, and CSRF protection if the API is browser-session based.
- **Authorization:** add roles when multi-user arrives: `admin`, `reviewer`, `viewer`. The default single human is `admin`. Hide or disable actions the server will refuse.
- **Confirmation and reason:** approve, request changes, reject, re-seal, halt, and resume all require a consequence preview. Reject/change/halt require a reason. Add `aria-live` confirmation.
- **Audit:** show `seq`, `row_hash`, actor, event, and timestamp in the UI; never allow a state edit outside the transition service. Do not allow UI code to write status fields directly.
- **Least privilege:** keep GitHub and provider credentials server-side. The UI should never see a provider key; show only presence/status.
- **Browser safety:** CSP compatible with Vite dev and production; no `dangerouslySetInnerHTML`; sanitize/escape all untrusted text, especially ticket bodies and model output.
- **Rate limiting / idempotency:** prevent double-click merge or duplicate ticket creation.

---

## 10. Accessibility, responsiveness, and performance

### Accessibility

- Target WCAG 2.2 AA across all new surfaces; keep axe at 0 critical/serious violations.
- Focus management: trap focus in dialogs/drawers, restore focus on close, never use `aria-label` on generic elements.
- Announce async outcomes with `aria-live` regions.
- Keyboard map must include inbox, board, cockpit, palette, dialogs, and the audit drawer.
- Ensure diff/evidence content is readable with screen readers via an accessible summary plus a structured table/list.
- Target size at least 44px for touch actions; preserve visible focus rings.

### Responsive

- Mobile should not be a scaled desktop: use a bottom navigation, drawer for sidebar, bottom sheets for ticket creation/decision, and single-column Cockpit tabs (`Spec`, `Diff`, `Evidence`).
- Board lanes should be horizontally scrollable with snap points; filter bar collapses into a sheet.
- Keep critical action button above the fold on Cockpit even at 390px.

### Performance

- Route-level code splitting for new screens and heavy viewers.
- Virtualize ticket lane lists and audit rows beyond 100 items.
- Avoid layout shift: skeleton dimensions match final content; use transform/opacity for motion.
- Keep the bundle under 256 KB gzipped; review any new dependency against that budget.
- Add a lightweight performance budget check to CI.

---

## 11. Delivery plan

### Phase 0 — Foundation cleanup (≈1 week)

**Goal:** remove dead ends and build the reusable foundation.

- Auth gate + operator identity + `GET /me`
- Repo switcher + repository onboarding
- API client + TanStack Query + error boundary + auth-expiry handling
- WebSocket manager with invalidation events
- Replace or implement halt control
- Settings read-only page + command palette v2 skeleton

**Exit gate:** sign in, switch repo, see live connection, no dead controls; existing E2E passes; new tests for auth, repo switch, and realtime invalidation.

### Phase 1 — Core workflow completion (≈1.5–2 weeks)

**Goal:** make the primary workflow fully doable in the UI.

- New ticket modal + create-and-start + run behavior
- Board search/filters/sorts/pagination + URL state
- Cockpit legal-move actions + reason/confirmation dialogs
- Evidence drawer with stage/check logs
- Per-ticket audit timeline + audit tab
- Inbox custom answer, history, keyboard, optimistic updates
- Empty/loading/error states across all screens

**Exit gate:** create a ticket, see it move, inspect proof, request changes, answer an escalation, and verify the audit timeline without touching the CLI.

### Phase 2 — Trust and insight (≈1.5–2 weeks)

**Goal:** expose the backend’s governance and outcome value.

- Trust trajectory view (repositories + per-glob reports)
- Repo budgets and repo detail
- Real DORA/outcome scorecard + time ranges
- Audit explorer + chain details (`anchored`, `first_bad_seq`)
- Eval run history + profile drilldown
- Notification centre
- Health/queue status

**Exit gate:** each screen answers a real operator question with a drilldown; every displayed metric links to source rows; chain verification failure is actionable.

### Phase 3 — Premium polish (≈2 weeks)

**Goal:** make it feel like an exceptional product, not just a complete one.

- Review briefing by Scribe
- Rich diff viewer + visual diff modes
- Inline comments and decision notes (requires API contract)
- Command palette v2 + shortcut sheet
- Settings: density, Parchment theme, notification preferences
- Evidence export/share
- Micro-interactions and content polish

**Exit gate:** an unfamiliar reviewer can complete a review in under two minutes with no documentation; screenshots and recording updated; bundle and accessibility budgets hold.

### Phase 4 — Enterprise and scale (≈2–3 weeks)

**Goal:** support teams and organizational trust.

- RBAC + SSO flow + session management
- Multi-user presence, assignment, mentions
- Policy studio with safe, audited edits
- Eval Studio campaigns and promotion
- Evidence assistant and advanced search
- Bulk operations and saved views
- Offline/PWA mode

**Exit gate:** two humans can collaborate on the same repo without conflict; permissions are enforced; organization-level audit and export are available.

---

## 12. Metrics & definition of done

### Product-quality metrics

- Time from opening Studio Floor to a human verdict.
- Median time to resolve an escalation.
- Percentage of human decisions with a reason.
- Rework rate (request changes / reviewed).
- Review queue WIP as a percentage of cap.
- Cost per accepted ticket, per repo and per model.
- Number of open escalations older than 24 hours.
- Real-time event-to-UI reflected latency.
- Uncaught UI errors per session.
- First-run time to first ticket.

### Definition of done per feature

- [ ] A real endpoint backs every action; no fabricated success.
- [ ] Loading, empty, error, unavailable, and permission-denied states exist.
- [ ] Keyboard path, focus order, screen-reader label, and aria-live announcements exist.
- [ ] Existing E2E contracts remain green or are intentionally migrated.
- [ ] New contract + Playwright tests cover the happy path and one failure.
- [ ] Bundle budget and CLS 0 checks pass.
- [ ] User-facing copy explains consequence and recovery.
- [ ] Audit event exists for any consequential action.
- [ ] Docs (`README`, relevant design plan) updated.

---

## 13. Anti-goals

- No free-form chatroom as the primary workflow. Evidence stays the interface; AI can assist but never authorizes a merge.
- No drag-only or pointer-only critical action.
- No hidden destructive action behind a single keypress.
- No fake metrics or vanity lines-of-code counters.
- No automatic trust promotion or auto-merge from the UI.
- No large chart library that pushes the bundle over budget without measurable value.
- No 24px pill shapes, decorative confetti, or gradient noise on every surface.
- No status changes outside the transition service.

---

## 14. Recommended first sprint

Build these in this order:

1. `GET /api/v1/me` + auth gate + sign-in/out.
2. Repository switcher + `/repositories` view + Add repository.
3. Typed API client + TanStack Query + global error boundary.
4. WebSocket event handler + connection health.
5. Working New ticket flow with create-and-start.
6. Legal-move action bar + approval reason/confirmation.
7. Audit timeline in the Cockpit.
8. Board filters + URL state.
9. Evidence drawer with stage/check details.
10. Halt/resume or remove the control.

That sprint alone converts the app from “impressive static cockpit” into “the place where the studio is actually operated.”

---

## 15. References

- [Linear — How we redesigned the Linear UI](https://linear.app/now/how-we-redesigned-the-linear-ui)
- [Linear — keyboard-first teardown](https://theproductguys.arthakram.in/teardowns/linear-keyboard-first)
- [Local-first FM — Tuomas Artman on Linear’s command menu and real-time sync](https://www.localfirst.fm/15/transcript)
- [SaaS Notification Center UI: UX Patterns (2026)](https://www.saasui.design/blog/saas-notification-center-ux-patterns)
- [Agent Observability 2026: Evals, Traces, Cost Guide](https://www.digitalapplied.com/blog/agent-observability-2026-evals-traces-cost-guide)
- [Coding agent observability: from tokens to tickets](https://xtrace.ai/blog/coding-agent-observability)
- [Secure internal dashboards: RBAC, audit logs, and access control](https://blog.tooljet.com/build-secure-internal-dashboards-for-enterprises/)
- [RBAC best practices](https://www.osohq.com/learn/rbac-best-practices)
- [CodeRabbit AI code review](https://www.coderabbit.ai/)
- [Best AI Code Review Tools in 2026](https://dev.to/heraldofsolace/the-best-ai-code-review-tools-of-2026-2mb3)
- Project sources: [`UI_UX_DESIGN_PLAN.md`](UI_UX_DESIGN_PLAN.md), `apps/api/openapi.json`, `apps/web/src`, `packages/core/src/studio_core/transitions.py`, `OPERATIONS.md`, `SECURITY.md`, `DOGFOOD_REPORT.md`.
