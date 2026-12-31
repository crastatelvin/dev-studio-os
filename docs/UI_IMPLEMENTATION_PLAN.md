# Dev Studio OS — UI Implementation Plan

**Design direction:** Obsidian Atelier
**Status:** In progress — first build pass starts with the application shell and all five routes.
**Constraint:** Keep the existing API and state-machine contracts. Do not weaken `DS-01..DS-10`.

---

## Delivery slices

### Slice 0 — Frontend foundation

- Migrate `apps/web` to React 19 + TypeScript.
- Add Tailwind CSS v4 as the styling runtime and keep design tokens in CSS.
- Load self-hosted Newsreader, Geist, and Geist Mono variable fonts.
- Add Motion for layout, presence, and micro-interactions.
- Add accessible iconography, command palette, toast feedback, and number animation where used.
- Preserve existing route URLs and test-critical selectors.

**Verification:** `pnpm --filter @studio/web typecheck`, `pnpm --filter @studio/web build`, `pnpm --filter @studio/web test:e2e`, bundle under 250 KB gzipped.

### Slice 1 — Shell and navigation

- Persistent editorial sidebar with brand mark, workspace switch, nav, active state, collapse control, and operator panel.
- Top utility bar with breadcrumb, command trigger, connection state, and spend context.
- Route transitions, focus styles, skip link, and keyboard navigation.
- Quick-jump dialog (`⌘K`) backed by the ticket API.

**Verification:** route, keyboard, and focus tests pass; no horizontal overflow at 1440, 1280, and 390 px.

### Slice 2 — Flow Board

- Stage header with folio numbers and live counts.
- WIP review pressure reading, ticket cards, cost meters, lock chips, hover/press motion.
- Loading, empty, error, and reconnect states.
- Seven stages remain visible at 1440; horizontal scroll at narrower widths.

**Verification:** existing flow-board tests and new visual checks pass.

### Slice 3 — Review Cockpit

- Decision-first header and proof rail.
- Spec, diff/sealed-test, and evidence columns.
- Tamper state, visual diff slider, trace drawer, and human decision confirmation.
- Decision controls must remain disabled outside `HUMAN_REVIEW`.

**Verification:** spec/diff/checks/decisions/tamper/visual-diff/trace tests pass.

### Slice 4 — Escalation Inbox

- Master/detail queue, selection state, recommendation callout, option rows, answer action.
- Keyboard `J/K` selection; numeric navigation remains global.
- Empty and answered states.

**Verification:** inbox keyboard and answer tests pass.

### Slice 5 — Team & Eval Lab

- Role cards, DS-03 lock, lane table, eval comparison, Pareto chart.
- Human confirmation for promotion suggestions.

**Verification:** team, DS-03, eval table, and Pareto tests pass.

### Slice 6 — DORA & Trust Metrics

- Editorial KPI cards, status distribution, spend, audit-chain seal and verification state.
- Hold-to-halt control with keyboard-accessible confirmation.
- Honest empty states where backend metrics are not available yet.

**Verification:** metrics and audit-chain tests pass.

### Slice 7 — Hardening

- Reduced-motion handling, axe checks, contrast, 200% zoom, 390px layout.
- Bundle inspection and lazy-loading any heavy charting code.
- Visual regression snapshots and design-token documentation.

---

## Implementation rules

1. Components consume semantic tokens only; no raw hex values in JSX.
2. Motion has one purpose: explain a state change or spatial relationship.
3. All interactive elements have hover, focus-visible, pressed, disabled, and loading states.
4. Keep DOM hooks used by existing tests (`.lane`, `.card`, `.wip-meter`, `.cockpit`, `.tamper-banner`, `.chain`, etc.) until tests are migrated.
5. No new runtime dependency may break the 250 KB gzipped bundle budget.
6. Keep the API server and the local preview running during development.
