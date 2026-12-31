# UI Selector & Copy Contract

**Purpose:** lock the DOM hooks, copy assertions, and accessibility contracts the Playwright suite relies on so future premium work cannot silently break the operator surface.

**Baseline:** 1440px route screenshots live in [docs/assets/readme](./assets/readme/) (studio-floor.webp, review-cockpit.webp, escalation-inbox.webp, team-eval-lab.webp, trust-telemetry.webp). Keep this document and those screenshots in sync when a deliberate change lands.

## Shell and global overlays

| Selector | Meaning | Covered by |
| --- | --- | --- |
| #main-content | skip-link target and page landmark | e2e/screens.spec.ts accessibility gate |
| .app-shell | shell root; is-collapsed state | e2e/premium.spec.ts preferences test |
| .sidebar | primary navigation landmark | e2e/screens.spec.ts axe gate |
| .workspace-button, .workspace-popover | repository scope switcher | e2e/premium.spec.ts workspace test |
| .hold-button, .halt-banner | human pause control and persistent paused banner | e2e/premium.spec.ts sign-in/pause/resume test |
| .global-banner.error-banner | offline / broken-chain / session-expired state | e2e/premium.spec.ts API failure test |
| [role="dialog"] | accessible modal surface | e2e/premium.spec.ts sign-in, ticket, and limits tests |
| .live-pill | API/socket connection truth | e2e/screens.spec.ts visual stability checks |
| Sonner toast region | action confirmations and undo affordances | e2e/premium.spec.ts ticket creation test |

## Screen contracts

### Flow Board — /

| Hook or copy | Covered by |
| --- | --- |
| .lane × 7 | e2e/screens.spec.ts Flow Board test |
| .card | e2e/screens.spec.ts Flow Board and timed-flow tests |
| .wip-meter[data-wip] | e2e/screens.spec.ts Flow Board test |
| WIP review load: 1 / 5 | e2e/screens.spec.ts Flow Board test |
| New ticket button | e2e/premium.spec.ts new-ticket test |

### Review Cockpit — /t/:id

| Hook or copy | Covered by |
| --- | --- |
| .cockpit .column | e2e/screens.spec.ts Review Cockpit tests |
| .diff-text | e2e/screens.spec.ts Review Cockpit test |
| .gate-checks | e2e/screens.spec.ts Review Cockpit test |
| .decision[data-decision='approve'] | e2e/screens.spec.ts Review Cockpit and timed-flow tests |
| .pr-link | e2e/screens.spec.ts Review Cockpit test |
| .trace-drawer | e2e/screens.spec.ts Review Cockpit test |
| .visual-diff, .visual-slider, .visual-after | e2e/screens.spec.ts Review Cockpit test |
| .tamper-banner, .tamper-line | e2e/screens.spec.ts diff-tamper test |
| Spend: $0.4213 / $2.50 | e2e/screens.spec.ts Review Cockpit test |

### Escalation Inbox — /inbox

| Hook or copy | Covered by |
| --- | --- |
| .escalation, .escalation button | e2e/screens.spec.ts inbox test |
| AI recommendation: Reject zero with ValueError | e2e/screens.spec.ts inbox test |
| keyboard J / K selection | e2e/keyboard.spec.ts inbox keyboard test |

### Team & Eval Lab — /team

| Hook or copy | Covered by |
| --- | --- |
| .maker-checker[data-ok] | e2e/screens.spec.ts team test |
| DS-03 lock: Builder and Reviewer are different families | e2e/screens.spec.ts team test |
| .roles li × 5 | e2e/screens.spec.ts team test |
| .lane-row × 2 | e2e/screens.spec.ts team test |
| .eval-profile, .pareto-chart | e2e/screens.spec.ts team test |

### DORA & Audit Metrics — /metrics

| Hook or copy | Covered by |
| --- | --- |
| .chain[data-ok="true"] | e2e/screens.spec.ts metrics test |
| Tickets: 3 | e2e/screens.spec.ts metrics test |
| Audit chain verified | e2e/screens.spec.ts metrics test |

## Phase 0 additions

| Route / selector | Contract |
| --- | --- |
| /repositories → .repo-card, .repo-card-actions | Repository list, add repo, limits, and workspace switch; axe and overflow covered in e2e/premium.spec.ts |
| /settings → .settings-card, .segmented, .preference-row | Operator identity, connection truth, appearance preferences, reset; axe and persistence covered in e2e/premium.spec.ts |
| /onboarding → .onboarding-step, .step-doc | Four-step checklist, docs links, zero-repo redirect; covered in e2e/premium.spec.ts |
| .error-boundary | Root error boundary with reference and reload, see apps/web/src/components/ErrorBoundary.tsx |

## Copy and behavior invariants

- A visible control has a working action or is intentionally absent; no disabled-by-omission buttons.
- Hold to halt requires a press-and-hold (or Enter/Space confirmation) and writes an audited reason.
- Builder/Reviewer cross-family separation is never weakened or renamed.
- Operator identity is sourced from GET /api/v1/me, never hardcoded.
- Every mutation sends the human credential through the typed client (apps/web/src/lib/api.ts), never a raw fetch.
