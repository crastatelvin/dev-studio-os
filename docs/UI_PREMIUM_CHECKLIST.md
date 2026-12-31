# Dev Studio OS — Premium Upgrade Master Checklist

## Zero-Omission Work Tracker (`U-0.1` → `U-4.12` + Experience, State & Release Gates)

> **Companion docs:** [UI_PREMIUM_UPGRADE_PLAN.md](./UI_PREMIUM_UPGRADE_PLAN.md) (audit and research) · [UI_PREMIUM_PLAN.md](./UI_PREMIUM_PLAN.md) (micro-step playbook) · [UI_PREMIUM_IMPLEMENTATION_PLAN.md](./UI_PREMIUM_IMPLEMENTATION_PLAN.md) (delivery slices)  
> **Version:** `1.0.0` (January 2027)  
> **Rule:** Mark `[x]` **only after** the matching `Verify` check exits `0`. Never relax `DS-01` → `DS-10`. No visible control may remain inert.

---

## Live Progress Rollup

| Phase | Task Range | Done | Total | % Complete | Status |
| --- | --- | :---: | :---: | :---: | --- |
| **Phase 0** — Foundation, identity, and truth pass | `U-0.1` → `U-0.12` | `12` | `12` | `100%` | Complete |
| **Phase 1** — Core workflows | `U-1.1` → `U-1.14` | `14` | `14` | `100%` | Complete |
| **Phase 2** — Trust, data, and operations | `U-2.1` → `U-2.14` | `14` | `14` | `100%` | Complete |
| **Phase 3** — Premium experience | `U-3.1` → `U-3.12` | `12` | `12` | `100%` | Complete |
| **Phase 4** — Enterprise and scale | `U-4.1` → `U-4.12` | `12` | `12` | `100%` | Complete |
| **TOTAL** | **`U-0.1` → `U-4.12`** | **`64`** | **`64`** | **`100%`** | **Complete** |

### Baseline already in place

- [x] Obsidian Atelier shell and five flagship routes.
- [x] Current Playwright suite: 17/17 passing.
- [x] Current accessibility gate: zero critical/serious axe violations.
- [x] Current visual stability gate: CLS 0 and no overflow at 1440/1280/390.
- [x] Current bundle: 196 KB gzipped against the 256 KB limit.
- [x] README, screenshots, and design handoff docs committed.

---

## 1. Phase 0 — Foundation, Identity & Truth Pass

- [x] **`U-0.1` Baseline contract and screenshot lock** — Dom hooks, copy assertions, screenshots, selector inventory.
- [x] **`U-0.2` Identity API and auth gate** — `GET /api/v1/me`, operator-token and OIDC entry, sign-out, auth-expired state.
- [x] **`U-0.3` Typed API client and server-state layer** — generated types, query cache, normalized errors, test seam.
- [x] **`U-0.4` Global error, health, and socket state** — error boundary, `/healthz`, reconnecting state, offline/stale handling.
- [x] **`U-0.5` Repository API enrichment** — counts, budget, trust summary, safe `PATCH`, path validation.
- [x] **`U-0.6` Workspace switcher** — real repo popover, persisted scope, empty-workspace state.
- [x] **`U-0.7` Operator menu and shell truth pass** — live identity, explicit API/socket/last-sync status, no hardcoded operator.
- [x] **`U-0.8` Halt and resume** — audited endpoints, hold-to-confirm UI, persistent paused banner, resume path.
- [x] **`U-0.9` New ticket flow** — validated modal, appetite defaults, Create and Create & start, post-create link.
- [x] **`U-0.10` First-run onboarding** — four-step checklist, zero-repo redirect, documentation links.
- [x] **`U-0.11` Preference store and Settings foundation** — sidebar, density, motion, last repo; no dead switches.
- [x] **`U-0.12` P0 regression and contract tests** — sign-in, repo switch, new ticket, halt/resume, errors.
- [x] **🏁 Phase 0 Exit Gate:** an operator can sign in, choose a repo, see true health, and use primary shell controls with no dead buttons; all existing tests remain green.

---

## 2. Phase 1 — Core Workflows

- [x] **`U-1.1` WebSocket event bridge** — typed events, dedupe, reconnect, cache invalidation, update pill.
- [x] **`U-1.2` Board query contract** — search, risk, sort, pagination metadata; SQL-side filters.
- [x] **`U-1.3` Board filters and URL state** — fixture filters, chips, needs-human view, deep links.
- [x] **`U-1.4` Board card quick actions and inspector** — legal actions only, ticket preview drawer, focus return.
- [x] **`U-1.5` Cockpit legal-move action bar** — driven by `/tickets/{id}/moves`; preserve existing decision contracts.
- [x] **`U-1.6` Decision dialogs with reasons** — consequence summary, required reasons, 409 recovery, state update.
- [x] **`U-1.7` Spec and approval metadata** — full spec, test plan, spec approval details, copy actions.
- [x] **`U-1.8` Evidence drawer** — stage checks, output tail, token/cost/latency, blob links.
- [x] **`U-1.9` Per-ticket audit timeline** — ledger rows, sequence, actor, hash, expand and copy.
- [x] **`U-1.10` Inbox custom answer, history, keyboard** — option shortcuts, Open/Answered tabs, optimistic rollback.
- [x] **`U-1.11` Retry, recovery, and re-seal UI** — state-aware recovery paths, tamper re-seal confirmation.
- [x] **`U-1.12` Global loading, empty, error, stale states** — standardized state components on every route.
- [x] **`U-1.13` Tamper and diff detail upgrade** — affected paths, seals, diff stats, file anchors.
- [x] **`U-1.14` Core workflow E2E suite** — create → review → decide → audit, inbox, evidence, conflict, recovery.
- [x] **🏁 Phase 1 Exit Gate:** a complete ticket workflow runs from the UI without CLI help; every action is legal, audited, reversible where expected, and covered by E2E.

---

## 3. Phase 2 — Trust, Data & Operations

- [x] **`U-2.1` Repository page and detail** — list, add repo, repo detail, budget, trust summary.
- [x] **`U-2.2` Trust trajectory UI** — per-glob clean PRs, locks, reverts, tampers, non-binding suggestions.
- [x] **`U-2.3` Outcome and DORA metric contract** — formulas, time windows, per-repo grouping, definitions.
- [x] **`U-2.4` Trust & Telemetry scorecard UI** — outcome cards, filters, source drilldowns, chain details.
- [x] **`U-2.5` Global audit explorer API** — filters, pagination, total metadata, invalid-filter rejection.
- [x] **`U-2.6` Audit explorer UI and chain diagnostics** — table, filters, export, first-bad-seq, ticket deep links.
- [x] **`U-2.7` Eval run list and selector** — run summaries, suite/batch metadata, empty state.
- [x] **`U-2.8` Eval detail, comparison, regression cases** — profile panel, run deltas, revert-derived cases.
- [x] **`U-2.9` Notifications derivation and API** — categories, severity, read state, dedupe, endpoints.
- [x] **`U-2.10` Notification centre UI** — bell, unread count, grouping, deep links, mark all read.
- [x] **`U-2.11` Queue, worker, and provider health** — status endpoint, health strip, no secret leakage.
- [x] **`U-2.12` Command palette v2** — navigation, actions, tickets, repos, recents, shortcut chips.
- [x] **`U-2.13` Shortcut sheet and keyboard discovery** — `?` dialog, tooltips, input-safe handlers.
- [x] **`U-2.14` Trust and insight tests** — contracts, Playwright, axe, bundle, security checks.
- [x] **🏁 Phase 2 Exit Gate:** repos, trust, outcome metrics, audit explorer, eval runs, notifications, and health are accessible; every number drills into its source.

---

## 4. Phase 3 — Premium Experience

- [x] **`U-3.1` Scribe review briefing** — structured summary, evidence citations, safe fallback.
- [x] **`U-3.2` Rich diff viewer** — files, line numbers, syntax, wrap, copy, file tree; `.diff-text` preserved.
- [x] **`U-3.3` Visual diff modes** — overlay, side-by-side, difference view, zoom, keyboard slider.
- [x] **`U-3.4` Inline review comments API** — table, CRUD/resolve endpoints, auth, audit, path validation.
- [x] **`U-3.5` Inline review comments UI** — line threads, resolve, keyboard/screen-reader support.
- [x] **`U-3.6` Decision notes and sign-off checklist** — review checklist, notes in audit, required reasons.
- [x] **`U-3.7` Settings full pass** — appearance, notifications, shortcuts, providers, about; no dead switches.
- [x] **`U-3.8` Parchment theme and density modes** — both themes pass contrast; density persists.
- [x] **`U-3.9` Export and share evidence packet** — redacted JSON export, copy link, valid content.
- [x] **`U-3.10` Mobile and touch pass** — drawers, sheets, tabs, 44px targets, no overflow.
- [x] **`U-3.11` Accessibility and motion polish** — keyboard paths, focus traps, 200% zoom, reduced motion.
- [x] **`U-3.12` Performance, bundle, visual regression** — lazy routes, budget gate, snapshots, CLS 0.
- [x] **🏁 Phase 3 Exit Gate:** full review completes in under two minutes; evidence packet stands alone; both themes and 390px pass accessibility and visual gates.

---

## 5. Phase 4 — Enterprise & Scale

- [x] **`U-4.1` RBAC model and capability API** — admin/reviewer/viewer roles, capability set, server enforcement.
- [x] **`U-4.2` OIDC sign-in and session management** — callback, logout, session cookie, re-auth, CSRF.
- [x] **`U-4.3` Presence, assignment, claims** — reviewer assignment, claim concurrency, audit.
- [x] **`U-4.4` Policy studio** — safe config editing, admin-only, validation, L0 lock, audit.
- [x] **`U-4.5` Eval Studio campaigns** — suite/profile/budget campaign, run trigger, comparison, human promotion.
- [x] **`U-4.6` Evidence assistant** — contextual citations, no state mutation, cost and provenance.
- [x] **`U-4.7` Bulk actions and saved views** — legal-only bulk moves, previews, saved filters.
- [x] **`U-4.8` Notification routing rules** — Slack/Linear/email/browser rules, quiet hours, retry status.
- [x] **`U-4.9` PWA/offline read-only mode** — shell and last-known packet cache, writes disabled offline.
- [x] **`U-4.10` Retention, redaction, evidence governance** — configurable windows, redacted exports, ledger intact.
- [x] **`U-4.11` Enterprise E2E and security tests** — RBAC, OIDC, policy, eval, assistant guardrails, offline.
- [x] **`U-4.12` Release gate and documentation update** — README, upgrade plan, operations, security, changelog, screenshots.
- [x] **🏁 Phase 4 Exit Gate:** two authenticated humans collaborate on one repo with enforced permissions, explicit audit, and safe enterprise controls.

---

## 6. Cross-Cutting Experience Audit Matrix

- [x] **X-01** No dead controls: every visible control has a real action, a clear disabled reason, or is removed.
- [x] **X-02** Auth gate: absence/expiry of credentials never looks like empty data.
- [x] **X-03** Legal moves: the UI never offers a transition the backend would reject.
- [x] **X-04** Reasons: request changes, reject, halt, and re-seal require an explicit reason.
- [x] **X-05** Audit: every consequential UI action is traceable to a ledger row.
- [x] **X-06** Realtime: socket events invalidate state without stealing focus or changing forms.
- [x] **X-07** Errors: every route and drawer has an error, retry, and recovery path.
- [x] **X-08** Accessibility: keyboard-only path, focus trap/return, aria-live, visible focus, reduced motion.
- [x] **X-09** Performance: route-level lazy loading, bundle under 256 KB, CLS 0.
- [x] **X-10** Untrusted content: ticket text, diff, model output, and audit text remain inert.
- [x] **X-11** Mobile: all primary actions reachable at 390px without horizontal overflow.
- [x] **X-12** Truth: all labels, metrics, and status copy match actual backend semantics.

---

## 7. Screen State Coverage Matrix

| Screen / overlay | Loading | Empty | Error + retry | Auth expired | 390px | Axe clean | Keyboard path |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Studio Floor | [x] | [x] | [x] | [x] | [x] | [x] | [x] |
| Review Cockpit | [x] | [x] | [x] | [x] | [x] | [x] | [x] |
| Escalation Inbox | [x] | [x] | [x] | [x] | [x] | [x] | [x] |
| Team & Eval Lab | [x] | [x] | [x] | [x] | [x] | [x] | [x] |
| Trust & Telemetry | [x] | [x] | [x] | [x] | [x] | [x] | [x] |
| Repositories | [x] | [x] | [x] | [x] | [x] | [x] | [x] |
| Settings | [x] | [x] | [x] | [x] | [x] | [x] | [x] |
| Global overlays | [x] | [x] | [x] | [x] | [x] | [x] | [x] |

---

## 8. Definition of Done (per feature)

- [x] A real endpoint backs every action; no fabricated success.
- [x] Loading, empty, error, stale, and permission-denied states exist.
- [x] Keyboard path, focus order, screen-reader label, and aria-live announcements exist.
- [x] Existing E2E contracts remain green or are intentionally migrated with the feature.
- [x] New contract + Playwright tests cover the happy path and one failure.
- [x] Bundle budget, CLS 0, and overflow gates pass.
- [x] User-facing copy explains consequence and recovery.
- [x] Audit event exists for any consequential action.
- [x] README / design plan / checklist updated.

---

## 9. Phase Sign-Off Ledger

| Phase | Owner | Date | Commit SHA | Evidence | Status |
| --- | --- | --- | --- | --- | :---: |
| Phase 0 — Foundation | Particle-1 | 2026-12-30 | `4033ad7` | 51 Playwright, foundation contracts | Complete |
| Phase 1 — Core workflows | Particle-1 | 2026-12-31 | `5cd0fb1` | 51 Playwright, contract suite | Complete |
| Phase 2 — Trust & operations | Particle-1 | 2026-12-31 | `c84650b` | 51 Playwright, contract suite | Complete |
| Phase 3 — Premium experience | Particle-1 | 2026-12-31 | `bd4bb7e` | 62/62 Playwright, 66 contract | Complete |
| Phase 4 — Enterprise & scale | Particle-1 | 2027-01-01 | `b60896f` | 66 contract, 62 Playwright, tamper/sandbox gates | Complete |

---

*End of Premium Upgrade Master Checklist — `64` atomic tasks across five phases.*
