# Dev Studio OS — Premium UI/UX Design Plan

**Concept:** Obsidian Atelier
**Status:** Design proposal for review — implementation has not started.
**Date:** January 2027
**Scope:** Complete redesign of the five cockpit surfaces plus shared shell, overlays, component system, motion language, accessibility, and migration path.

---

## 1. Executive Direction

Dev Studio OS is not a dashboard of generic metrics. It is a **control room for accountable autonomous work**. The interface should make a human feel in command of a highly capable studio, not buried in telemetry.

**Design thesis:**

> *A quiet, exacting editorial control room: obsidian surfaces, warm paper typography, copper precision marks, and every automated action backed by visible evidence.*

The visual direction is called **Obsidian Atelier**. It combines:

- **Swiss drafting-table discipline** — visible grid, precise alignment, hairline rules, generous negative space.
- **Editorial publishing craft** — serif display type for chapter-like section titles and large numerals; monospaced metadata for evidence and serials.
- **Luxury instrument-panel restraint** — copper accent, tactile press states, subtle specular edges, precise motion.
- **Agent transparency** — every ticket shows who acted, what changed, what it cost, what proved it, and what the human must decide.

This is deliberately not the default “AI product” look: no neon-on-black mesh gradients, no rainbow KPI icons, no glass cards floating over a generic grid, no chat window as the primary interface.

### What the redesign must achieve

1. **Instantly communicate trust and human authority.** The human is the editor-in-chief; the agents are a visible, auditable studio.
2. **Make review fast and calm.** A reviewer should understand a ticket in seconds and reach a decision without hunting.
3. **Make evidence beautiful.** Checks, logs, sealed tests, and audit events should feel like first-class product content, not debug output.
4. **Feel expensive in motion and touch.** Micro-animations explain state changes; nothing bounces, loops, or draws attention away from the work.
5. **Scale across surfaces.** The same system must work for a 1440px operations desk, a 1280px laptop, a tablet, and a 390px emergency inbox.

---

## 2. Research Signals — January 2027

These are the current signals shaping enterprise tool design and the chosen stack:

- **Calm, quiet chrome wins in 2026–27.** Linear and Vercel continue moving toward hideable/icon-only navigation, `⌘K` as the primary command surface, quieter chrome, one accent colour for interaction, and status colour reserved for meaning. [TheKitBase: SaaS Dashboard UI Design Trends 2026](https://thekitbase.app/blog/saas-dashboard-design-trends-2026)
- **Accessibility is a launch requirement, not a cleanup task.** Enterprise teams are moving WCAG 2.2 AA into token-level contrast, focus, target-size, and keyboard behaviour. Motion must respect `prefers-reduced-motion`. [Fuselab: UI/UX trends 2027](https://fuselabcreative.com/ui-ux-design-trends-2026-modern-ui-trends-ux-trends-guide/), [W3C WCAG 2.2 SC 2.3.3](https://www.w3.org/WAI/WCAG22/Understanding/animation-from-interactions)
- **Agent UX needs a transparency layer.** The interface must show what the agent is doing, why it chose an action, what it spent, and how a human can override it. The AI should live beside the structured workflow, not replace it with a chat window. [Fuselab: Agent UX 2026](https://fuselabcreative.com/ui-design-for-ai-agents/)
- **Design tokens are CSS-first and perceptual.** Tailwind v4 `@theme` tokens, a three-layer token hierarchy (primitive → semantic → component), and OKLCH colour are the current standard. [Mavik Labs: Design Tokens 2026](https://www.maviklabs.com/blog/design-tokens-tailwind-v4-2026)
- **Motion is UI infrastructure.** Motion 15 is the default React motion layer for layout transitions, gestures, and exit animations; native View Transitions handle route-level continuity where available. [Motion changelog](https://motion.dev/changelog), [Motion View Transitions](https://motion.dev/magazine/reacts-experimental-view-transition-api)
- **Base UI is the current shadcn default.** Since July 2026, new shadcn/ui projects use Base UI by default; Radix remains supported. [shadcn/ui changelog](https://ui.shadcn.com/docs/changelog/2026-07-base-ui-default)
- **Current library versions checked against npm on 2027-01-01:** React `19.3.1`, TypeScript `7.1.2`, Vite `8.4.6`, Tailwind CSS `4.3.5`, Motion `15.1.0`, shadcn/Base UI `@base-ui/react` `1.10.0`, TanStack Table `9.3.8`, ECharts `6.1.0`, Hugeicons React `1.1.11`, cmdk `1.1.1`, Sonner `2.0.8`, `@number-flow/react` `0.6.2`.

---

## 3. Current Cockpit Audit

The current `apps/web` implementation is approximately 1,200 lines of vanilla TypeScript plus a 58-line stylesheet. It has the right information architecture but is visually and interactionally under-developed.

### Strengths to preserve

- Clear five-screen model: Flow Board, Review Cockpit, Escalation Inbox, Team & Eval Lab, DORA & Audit Metrics.
- Data-heavy cockpit already exposes spec, diff, checks, decisions, and trace.
- Keyboard shortcuts already exist (`⌘K`, `J/K`, `1/2/3`).
- Audit chain and tamper semantics are visible.
- Good functional test coverage around routes and critical actions.

### Gaps to close

- No loaded brand typography or real design-token system; the page falls back to system type.
- One generic blue accent, low surface hierarchy, no dark/light or high-contrast mode.
- Static DOM with minimal interaction states, no hover/press/selection continuity, no layout transitions.
- No persistent shell, sidebar, density control, filter system, or inspector pattern.
- Large empty areas and thin data views feel like debug pages rather than a premium operations tool.
- Inbox and evidence surfaces do not make the human decision feel consequential or clear enough.
- No loading skeletons, empty states, error recovery, reduced-motion path, or focus-management system.
- No design language for agent provenance, audit seals, or sealed-test evidence.

---

## 4. Experience Principles

1. **Evidence before action.** Every consequential action is preceded by a short, scannable proof surface: Spec → Patch → Checks → Human decision.
2. **The human is visibly in command.** The top-level status is always “human-led”; automation is always attributable to a named role and a trace.
3. **Calm density.** Dense enough for power users, quiet enough for 8-hour sessions. Data is high-contrast; chrome is low-contrast.
4. **Colour has one job.** Copper is the primary interaction accent. Green, amber, coral, ice, and violet exist only for meaning (verified, waiting, blocked, guidance, provenance).
5. **Motion explains, never decorates.** Every animation answers “what changed?” or “where did it come from?” No looping backgrounds, no idle parallax, no delayed interface.
6. **Keyboard first, pointer equal.** Everything important has a visible keyboard path and a one-click equivalent.
7. **No false urgency.** The environment should feel composed. Urgent red is reserved for tamper, halt, or a broken audit chain.
8. **Designed for auditability.** Any decision can be reconstructed from a visible timeline, trace, and immutable ledger.

---

## 5. Brand & Visual Language

### 5.1 Concept: “The Studio Floor as a Watchmaker’s Bench”

The app should feel like an atelier: a place where a small team of specialists produces precise, inspectable work. Visual motifs:

- **Drafting grid** — a dense 12-column layout with subtle tick marks at section edges.
- **Folio numbering** — stages and cards carry small monospaced index numbers (`01`, `CASE / 04`).
- **Hairline precision** — 1px borders with a faint top-edge highlight; no heavy drop shadows.
- **Warm paper on obsidian** — ivory body copy against graphite, punctuated by copper.
- **Proof stamps** — decisions appear as restrained outlined stamps, not confetti or badges.
- **Evidence tape** — tamper and blocked states use a coral “tape” stripe, not a full-screen red alarm.
- **Audit seal** — the verified chain uses a slowly tracing geometric seal as its signature moment.

### 5.2 Typography

| Role | Face | Use | Notes |
| --- | --- | --- | --- |
| Display | **Newsreader Variable** | Page titles, section openers, large metrics | Optical-size serif; gives editorial authority and a memory point |
| UI | **Geist** | Body, labels, navigation, buttons | Clean, precise, modern; already part of the product’s voice |
| Evidence | **Geist Mono** | Ticket serials, timestamps, SHA hashes, costs, diffs, IDs | Tabular numerals, slashed zero; no faux-luxury scripting |

Type scale (desktop): `11 / 12 / 14 / 16 / 20 / 28 / 40 / 64` with tighter tracking above 28px. On mobile, display steps down to `28/32`.

Use `font-variant-numeric: tabular-nums slashed-zero` on all financial and audit figures. Never animate text layout; animate opacity/transform only.

### 5.3 Colour

Use OKLCH tokens. Exact dark palette:

| Token | Value | Approx. hex | Role |
| --- | --- | --- | --- |
| `background` | `oklch(0.145 0.010 270)` | `#080A0E` | App canvas |
| `surface-1` | `oklch(0.180 0.012 270)` | `#0F1117` | Panels |
| `surface-2` | `oklch(0.220 0.014 270)` | `#181A21` | Cards, inputs |
| `surface-3` | `oklch(0.265 0.016 270)` | `#22252D` | Hover, raised |
| `border` | `oklch(0.360 0.018 270)` | `#393D47` | Hairline borders |
| `text-primary` | `oklch(0.940 0.015 85)` | `#F0EBE0` | Warm ivory |
| `text-secondary` | `oklch(0.780 0.015 85)` | `#BCB7AD` | Secondary text |
| `text-muted` | `oklch(0.600 0.012 85)` | `#838078` | Metadata |
| `copper` | `oklch(0.790 0.145 55)` | `#FF9F58` | Primary accent |
| `verified` | `oklch(0.820 0.140 160)` | `#65E0A5` | Pass, sealed |
| `human-review` | `oklch(0.860 0.130 85)` | `#F8CA65` | Human action needed |
| `warning` | `oklch(0.820 0.150 70)` | `#FFB147` | Budget / risk |
| `danger` | `oklch(0.680 0.190 22)` | `#F75C61` | Tamper, halt, failure |
| `info` | `oklch(0.780 0.120 250)` | `#7ABDFF` | Guidance |
| `ai-provenance` | `oklch(0.760 0.130 305)` | `#C49BF3` | Model attribution |

**Light theme: “Parchment”** — a warm archival paper mode for long reviews and high-glare environments:

| Token | Value | Approx. hex |
| --- | --- | --- |
| `background` | `oklch(0.960 0.012 85)` | `#F5F1E9` |
| `surface` | `oklch(0.985 0.008 85)` | `#FDFAF4` |
| `text` | `oklch(0.220 0.020 270)` | `#171A24` |
| `muted` | `oklch(0.460 0.015 270)` | `#555861` |
| `accent` | `oklch(0.560 0.130 55)` | `#AD5C15` |

Contrast targets: primary text ≥ 12:1, secondary ≥ 7:1, muted ≥ 4.5:1, accent text/buttons ≥ 4.5:1. Do not use raw copper on large areas; use it for selection, primary actions, and thin rules.

### 5.4 Surfaces, borders, shapes

- **Surface steps, not drop shadows.** Panels sit on one of four steps. A 1px top highlight gives the “paper edge” feel.
- **Hairline border:** `1px solid color-mix(in oklch, var(--border) 70%, transparent)`.
- **Radii:** 6px for controls, 10–12px for cards, 16px for dialogs, pill for status only. Avoid the generic “everything 24px rounded”.
- **Signature notch:** ticket cards and evidence panels get a subtle clipped corner (6px) at the top-right. It signals “case file” without hijacking content.
- **Drafting grid:** optional 1px dotted column guides at 2–4% opacity; hide under 1024px.
- **Glass:** only on the command palette, confirmation dialog, and mobile drawer; use `backdrop-filter: blur(18px) saturate(125%)` with a solid fallback.

### 5.5 Iconography

Use **Hugeicons** (`@hugeicons/react`) at 1.5px stroke, 18 or 20px, with occasional custom studio glyphs:

- `workflow`, `command`, `shield`, `seal`, `git-branch`, `cpu`, `terminal`, `hold-to-halt`, `signal`.
- Role sigils: geometric monograms for Architect, QA, Builder, Reviewer, Scribe. Each gets a distinct shape and a colour from the provenance palette; never use human photos.

---

## 6. Design Tokens — Implementation Skeleton

These are the only values components may consume. Add them in Tailwind v4 CSS-first form.

```css
@import "tailwindcss";
@import "@fontsource-variable/newsreader";
@import "@fontsource-variable/geist";
@import "@fontsource-variable/geist-mono";

@theme {
  --font-display: "Newsreader Variable", Georgia, serif;
  --font-sans: "Geist Variable", ui-sans-serif, system-ui, sans-serif;
  --font-mono: "Geist Mono Variable", ui-monospace, monospace;

  --color-background: oklch(0.145 0.010 270);
  --color-surface-1: oklch(0.180 0.012 270);
  --color-surface-2: oklch(0.220 0.014 270);
  --color-surface-3: oklch(0.265 0.016 270);
  --color-border: oklch(0.360 0.018 270);
  --color-fg: oklch(0.940 0.015 85);
  --color-fg-secondary: oklch(0.780 0.015 85);
  --color-fg-muted: oklch(0.600 0.012 85);
  --color-copper: oklch(0.790 0.145 55);
  --color-verified: oklch(0.820 0.140 160);
  --color-human: oklch(0.860 0.130 85);
  --color-warning: oklch(0.820 0.150 70);
  --color-danger: oklch(0.680 0.190 22);
  --color-info: oklch(0.780 0.120 250);
  --color-provenance: oklch(0.760 0.130 305);

  --radius-xs: 6px;
  --radius-sm: 8px;
  --radius-md: 12px;
  --radius-lg: 16px;

  --shadow-overlay: 0 24px 80px oklch(0 0 0 / 55%);
  --shadow-hairline: inset 0 1px 0 oklch(1 0 0 / 5%);

  --duration-instant: 90ms;
  --duration-fast: 140ms;
  --duration-base: 220ms;
  --duration-slow: 360ms;
  --ease-out-expo: cubic-bezier(0.16, 1, 0.3, 1);
}
```

Three token layers: **primitive** (colour/space/type) → **semantic** (surface/fg/success/active) → **component** (button/card/rail). No raw hex in components.

Density modes: `data-density="comfortable" | "compact"`. Compact reduces row height by 4px, card padding by 4px, and hides secondary copy; it does not reduce type below 12px.

---

## 7. Application Shell

```
┌──────┬──────────────────────────────────────────────────────────────┐
│ Rail │ Top bar: breadcrumb · scope · search ⌘K · live · hold-to-halt│
│ 72/  ├──────────────────────────────────────────────────────────────┤
│ 248  │                                                              │
│      │                   Main workspace                             │
│      │                                                              │
│      │                                                              │
└──────┴──────────────────────────────────────────────────────────────┘
```

### Rail

- 248px expanded, 72px collapsed; remembered across reloads; `[` toggles.
- Brand mark at top: a custom typographic `DS` monogram with a copper 1px rule.
- Workspace switcher: current repository + environment; single click opens a compact popover.
- Nav: Flow Board, Inbox, Team, Metrics. Active item has an inset copper bar and low-contrast surface highlight.
- Inbox badge shows count of open human decisions; turns human-amber only when > 0.
- Bottom: `Hold to halt` (danger), connection status, operator avatar/initials.
- Mobile: bottom tab bar with 4 items; the rail becomes a drawer.

### Top bar

- Breadcrumb / screen title; ticket context when in cockpit.
- `⌘K` command trigger with a visible search glyph and hint.
- Status cluster: `Live` dot (with calm pulse only while socket is open), current spend meter, `?` shortcuts.
- No giant page-level marketing headers. Page title is editorial, not a banner.

### Global overlays

- **Command palette:** `cmdk`-based, grouped by “Jump to”, “Act on”, “View”, “Recent”; supports ticket serial, title, repo, and action. Opens with `⌘K`; `Esc` closes; focus trapped.
- **Inspector drawer:** right-side 360–420px non-modal sheet for ticket preview, stage run, or audit event. Backdrop only on mobile.
- **Toasts:** sonner, bottom-right, 4s; undo available on inbox decisions and bulk actions.
- **Shortcut map:** available via `?`; grouped into Navigation, Review, Inbox, Global. The palette can trigger it.

### Navigation map

| Route | Screen | Primary job |
| --- | --- | --- |
| `/` | Flow Board | See the whole studio and spot work needing attention |
| `/t/:id` | Review Cockpit | Inspect proof and make the human decision |
| `/inbox` | Escalation Inbox | Resolve ambiguity and blockers quickly |
| `/team` | Team & Eval Lab | Understand the pod, routing, and model quality |
| `/metrics` | DORA & Audit Metrics | Verify reliability, cost, and ledger integrity |

---

## 8. Screen Blueprints

### 8.1 Flow Board — “Studio Floor”

**Job:** A five-second read of what is moving, what is stuck, and where the human is needed.

**Layout:**

- Page header: `Studio Floor` in Newsreader; supporting line “3 cases in motion · 1 awaiting judgment”; top-right quick actions `New ticket` and `Focus`.
- A slim **status strip** under the header:
  - WIP review pressure (segmented bar + `1 / 5`)
  - active tickets count
  - spend today
  - median review time (if available)
  - one circuit-like live pulse showing socket state
- Seven-stage board: `Intake`, `Spec`, `Sealed Tests`, `Building`, `Checking`, `Review`, `Human Review`.
- Each lane header: folio number (`01`–`07`), name, count; a 1px rule; top-right lane overflow menu.
- Card layout: serial + lane accent, title (Geist medium), cost meter, lock chip, next-action hint, role sigil stack. Hover raises 2px and reveals a chevron to open the inspector.
- Empty lanes show a quiet serif line, not a blank grid (“No work in Spec. The studio is balanced.”).
- Desktop > 1280px: all seven lanes visible with compact cards. Under 1280px: horizontal scroll-snap + a mini-map; at < 768px: lane accordion/list.
- Selected ticket opens a right **Inspector** with summary, next allowed move, last event, and “Open cockpit”.
- `N` opens New Ticket sheet; drag-to-reorder within backlog uses `@dnd-kit`, with keyboard move controls as the accessible fallback.

**Motion:**

- Column counts roll to the new number using `@number-flow/react`.
- Ticket movement between lanes uses Motion `layout` and a 240ms shared-layout transition.
- WIP pressure ring becomes amber at the cap; only a small breathing dot for the socket state; no ambient particles.

**States:** loading skeleton columns; error banner with retry; empty studio onboarding card; stale data banner if the socket reconnects after >30s.

---

### 8.2 Review Cockpit — “The Proof Room”

**Job:** Turn a large amount of evidence into one confident human decision.

**Layout:**

- Header: breadcrumb `Studio / CASE 04`, ticket title, status chip, lane/risk chip, branch, cost meter, and primary action cluster.
- **Proof Rail** directly under the header: a horizontal sequence of 7 check nodes connected by a copper line. Each node shows icon, name, pass/fail count, and a subtle pulse while running; click scrolls to the check in evidence.
- Three-pane work surface (resizable via `react-resizable-panels`):
  1. **Brief / Spec** — goal, requirement checklist, allowed paths, test plan. Sticky summary at top.
  2. **Patch / Sealed Tests** — tabbed diff viewer with code lines; sealed test files have a lock icon and a hatched background; tamper lines show an inline evidence tape; no diff state shows a quiet “No diff captured yet” panel.
  3. **Evidence** — model verdict stamp, gate checks, cost/token/latency breakdown, trace drawer.
- On 1280px: center/evidence collapse into tabs. On mobile: vertical tabs with sticky decision bar.
- **Visual Diff**: full-width figure in evidence with a copper-handled before/after slider. Keyboard arrows move 1-10%; a “full screen” button opens a modal.
- **Trace drawer**: right slide-over with a 7-stage timeline, role sigils, model family, token bars, retries, cost. It stays keyboard reachable and closes with `Esc`.
- **Decision bar**: `Approve`, `Request changes`, `Reject`; `Approve` opens a confirmation sheet that summarises the evidence, sealed test hash, ticket ID, branch, and protected action. The confirmation is an explicit human action, not a hold-only interaction.
- Tamper state: a coral tape across the diff header; the evidence panel shows the exact changed line; decision buttons are disabled until re-seal, with clear next steps.

**Motion:**

- Proof rail draws from 0 to 100% width over 360ms on load.
- Panes fade/slide 4px with stagger 30ms; diff lines do not animate individually.
- Run state uses a single top-edge scan line, not a shimmering skeleton in the code.
- The decision confirmation uses a soft scale/opacity transition; no confetti.

**States:** loading skeleton of panes; failed-ticket banner; no-diff; partial evidence; tamper; audit-chain failure; read-only / expired auth.

**Keyboard:** `A` approve sheet, `R` request changes, `X` reject, `T` open trace, `V` full-screen diff, `Esc` close sheet.

---

### 8.3 Escalation Inbox — “Human Judgment Queue”

**Job:** Let a human resolve an ambiguity or risk in under a minute without losing context.

**Layout:**

- Two-pane master/detail at ≥ 1024px.
- Left queue: segments `Open / Resolved`; rows show kind chip, ticket serial, question summary, age, SLA signal. Selected row has copper inset rail.
- Right question card: serif question, context, inline diff/log snippet if relevant, AI recommendation as a margin note (“Recommended: … — reason”), options as large radio-like rows with index chips, custom answer textarea, `Send decision` button.
- After answering: resolved item moves to a collapsed “Resolved today” section with an undo toast; the next item is selected automatically.
- Kind-specific tint is limited to a 2px rail and chip: ambiguity = info blue, stuck = amber, budget = orange, tamper = coral.
- On mobile: queue is the first screen; selection opens a full-height detail sheet.

**Motion:** selected row highlight uses Motion `layoutId`; pressing an option shifts 1px and fills the radio ring; the decision button has a short 140ms press; no looping motion.

**Keyboard:** `J/K` move, `1/2/3` choose, `Enter` confirm, `U` undo last decision, `Esc` back to queue.

---

### 8.4 Team & Eval Lab — “The Pod”

**Job:** Make the studio’s roles, routing guardrails, and model quality legible and editable.

**Layout:**

- Header: `The Pod` and summary: 5 roles, 1 human lead, 2 distinct model families.
- **Workflow constellation:** five connected role cards (Architect → QA → Builder → Reviewer → Scribe); role sigils and connecting hairlines. The Builder/Reviewer pair has a brass lock chip labelled `DS-03`.
- Each role card: model name, provider, family, exact price, temperature, health/latency, last call. Hover/click selects; inspector shows the current prompt and lane permissions.
- **Trust lanes** section: rows for L0–L3 with autonomy, globs, promotion progress ring, suggestion badge. “Promote” is a suggestion requiring human confirmation, never auto-applied.
- **Eval Lab** below: a horizontally scrollable comparison of model profiles. Table columns: profile, Pass@1, avg attempts, tamper rate, median cost, median duration, frontier badge. A Pareto scatter sits beside the table.
- Use ECharts for the Pareto plot only; hover highlights the corresponding table row and vice versa.

**Motion:** connection lines draw once on mount; role cards lift 2px on hover; when a table row is selected, the corresponding scatter point gets a copper halo. No animated chart libraries that re-render on every tick.

---

### 8.5 DORA & Audit Metrics — “Trust Telemetry”

**Job:** Prove that automation is reliable, affordable, and auditable.

**Layout:**

- Top: 4 large editorial KPI cards: first-pass green %, median review minutes, revert rate, median cost/PR. Values use Newsreader and tabular numerals; each has a tiny SVG sparkline and delta vs. baseline.
- Main grid:
  - Cycle time by stage (stacked bars / ECharts)
  - Cost per PR over time (copper line + mint target band)
  - Revert rate vs. human baseline (dot plot)
  - Human review minute distribution
- Right column: **Audit Chain** panel — a large seal, “Verified” label, last checked time, segment count, and `Verify now`. A 360ms line-draw animation fills the seal ring; if invalid, the ring breaks into a coral dashed path and the incident banner appears.
- Bottom: tamper attempts, recent audit events, and `Hold to halt` with a 1.5s radial progress. The halt control also accepts `⌘.` plus a confirmation dialog for keyboard-only users.
- A segmented time range control (`24h / 7d / 30d / 90d`) and a baseline toggle preserve human context.

**Motion:** KPI number roll on first load; chart series draw in 480ms with staggered points; audit chain is the only “hero” animation and must be immediately understandable.

---

## 9. Component Inventory

### Foundation

`AppShell`, `Rail`, `TopBar`, `PageHeader`, `Breadcrumbs`, `SectionLabel`, `Panel`, `Card`, `HairlineDivider`, `Metric`, `StatusChip`, `RoleSigil`, `Kbd`, `ShortcutHint`, `EmptyState`, `ErrorBanner`, `Skeleton`, `ScrollFade`, `DensityToggle`, `ThemeMenu`.

### Inputs & navigation

`Button` (primary/secondary/ghost/danger), `IconButton`, `SegmentedControl`, `Tabs`, `Input`, `Textarea`, `Select`, `Checkbox`, `RadioGroup`, `Switch`, `SearchField`, `CommandPalette`, `Popover`, `DropdownMenu`, `Tooltip`, `Dialog`, `Sheet`, `Toast`, `ResizableSplit`.

### Data & evidence

`StatusMark`, `BudgetMeter`, `PathLockChip`, `ProofRail`, `GateCheckList`, `DiffViewer`, `SealedFileBadge`, `TamperTape`, `VisualDiffSlider`, `TraceTimeline`, `EvidenceCard`, `DecisionBar`, `ConflictResolution`, `AuditChainSeal`, `ParetoPlot`, `Sparkline`, `DataTable`, `EmptyLane`.

### Domain composites

`TicketCard`, `StageLane`, `InboxRow`, `QuestionCard`, `OptionRow`, `RoleCard`, `ModelFamilyBadge`, `EvalRow`, `HoldToHalt`.

Every component must define: default, hover, focus-visible, pressed, disabled, loading, empty, error, selected, readonly, reduced-motion, and high-contrast states.

---

## 10. Motion Language

**Character:** precision instrument, not playful. Motion is short, causal, and interruptible.

| Pattern | Motion | Duration / curve |
| --- | --- | --- |
| Button press | scale 0.985 → 1, background change | 90ms, ease-out |
| Card hover | y −2px, border brighten | 140ms, ease-out |
| Ticket lane move | Motion layout animation | 240ms spring (stiffness 280, damping 30) |
| Page transition | View Transition + 6px translate/fade | 220ms, ease-out-expo |
| Proof rail draw | scaleX 0 → 1 along a 1px line | 360ms, ease-out-expo |
| Audit seal draw | stroke-dashoffset | 360ms, ease-out-expo, once per verify |
| Number change | NumberFlow roll | 280ms |
| Drawer | slide x + backdrop fade | 220ms, ease-out-expo |
| Toast | y 8px + fade | 140ms |
| Live status | 2.4s breathing dot only while connected | never for reduced-motion |

**Motion rules:**

1. Use Motion 15 `motion/react` for layout, gestures, exit animations, and presence.
2. Use native View Transitions (`view-transition-name`) for route-level continuity where supported; fall back to Motion’s `AnimatePresence`.
3. Use `@number-flow/react` for numeric changes; do not animate text layout.
4. Respect `prefers-reduced-motion: reduce`: remove transforms, loops, and spring motion; keep instant opacity changes and essential focus movement.
5. Never build a screen that requires motion to understand state; all states must be legible statically.
6. No animation may block input, hide focus, or delay keyboard actions.
7. Cap simultaneous animations; never animate a whole table row-by-row.

Spring defaults: panel `{ stiffness: 280, damping: 30, mass: 0.7 }`; toast `{ stiffness: 320, damping: 32 }`.

---

## 11. Accessibility & Inclusive Design

Target: **WCAG 2.2 AA** (and generous above it).

- Color contrast: primary/surface ≥ 12:1; secondary ≥ 7:1; muted ≥ 4.5:1; accent text ≥ 4.5:1 as tested.
- Every interactive control has visible `:focus-visible` ring: 2px copper outer ring + 2px background gap; inside clipped panels use `outline-offset: -2px`.
- All icon buttons have accessible names and tooltips; tooltips also available on focus.
- Touch targets: minimum 40×40px on desktop, 44×44px on mobile.
- Screen-reader semantics: landmarks (`nav`, `main`, `aside`), headings in order, table `<caption>`, live regions for status/connection/decision updates.
- Never use color alone: status chip includes text/icon; approved/rejected use text and not just color.
- Dialogs/panels: focus trap, initial focus, return focus, `Esc` closes where safe; destructive actions have explicit confirmation.
- `prefers-reduced-motion` and a user-level “Reduce motion” preference in the command menu.
- 200% zoom and 390px width must not cause horizontal page overflow; tables scroll internally.
- Keyboard map: `⌘K`, `⌘⇧K`, `J/K`, `1/2/3/4`, `[`, `?`, `Esc`, `Enter`, `G` then route key. All are documentable in the shortcut modal.
- Avoid all-caps long labels; use letter-spacing 0.06em only for short eyebrow labels.

---

## 12. Copy & Tone

Voice: **calm, exact, editorial, never cute**.

| Avoid | Use |
| --- | --- |
| “Oops! Something went wrong” | “The studio could not load. Retry” |
| “AI magic” | “Studio output” |
| “Let’s go!” | “Open cockpit” |
| “Review needed!” | “Awaiting human judgment” |
| “Run successful” | “All checks passed” |
| “Failed” alone | “Tamper detected — sealed test changed” |

Keep canonical state codes (`HUMAN_REVIEW`, `BLOCKED_TAMPER`) visible in mono labels for audit traceability; pair them with plain-language descriptions in UI.

---

## 13. Recommended Stack

### Keep

- Vite, TypeScript, existing API and state-machine contracts.
- Existing Playwright + axe test foundation.
- Existing `ws` + API endpoints; add a typed client layer.

### Add / migrate

| Layer | Choice | Version checked | Why |
| --- | --- | --- | --- |
| UI runtime | React + React DOM | `19.3.1` | Hooks, concurrent rendering, mature ecosystem for the design system |
| Build | Vite | `8.4.6` (already installed) | Fast HMR, simple static deploy |
| Styling | Tailwind CSS v4 | `4.3.5` | CSS-first tokens, fast incremental builds |
| Primitives | shadcn/ui on **Base UI** | `@base-ui/react` `1.10.0` | Accessible primitives; Base UI is the 2026 shadcn default |
| Motion | Motion for React | `15.1.0` | Layout animations, springs, AnimatePresence, gestures |
| Charts | Apache ECharts + `echarts-for-react` | `6.1.0` / `3.1.0` | Large datasets, good dark theming, tree-shakeable |
| Tables | TanStack Table + Virtual | `9.3.8` / `3.15.7` | Sortable, virtualized, headless |
| Resizable panes | react-resizable-panels | `4.28.2` | Cockpit split-pane behavior |
| Command palette | cmdk | `1.1.1` | Accessible command/search interactions |
| Toasts | Sonner | `2.0.8` | Clean stacking, accessible announcements |
| Numeric motion | @number-flow/react | `0.6.2` | Tasteful metric transitions |
| Icons | Hugeicons React | `1.1.11` | Fresh, premium-feeling icon family |
| Drag-and-drop | @dnd-kit/core + sortable | `6.3.1` / `10.0.0` | Accessible drop/reorder with keyboard fallback |
| Fonts | Fontsource variable packages | `6.0.x` | Self-hosted, no external font flash |

### Deliberately not used as the foundation

- **Old Tailwind v3 `tailwind.config.js`** — replaced by CSS-first `@theme`.
- **Radix as a new default** — supported and stable, but new shadcn projects default to Base UI.
- **Material UI / Ant Design** — visually too generic and hard to make unique.
- **Three.js / WebGL everywhere** — no 3D for core operations; reserve WebGL only for optional brand moments if performance allows.
- **Aceternity / Magic UI as the core system** — useful for one-off marketing effects, but recognizable and heavy as a product foundation. Build signature motion in-house with Motion.
- **Looped animated backgrounds** — they fight long-session concentration and reduced-motion accessibility.

### Bundle and rendering constraints

- Initial route bundle target: **≤ 250 KB gzipped** (current project gate).
- Lazy-load ECharts and the trace inspector; tree-shake ECharts modules.
- Preload the three font families; use `font-display: swap`.
- Use `content-visibility: auto` for long board/inbox lists; virtualize > 100 rows.
- Use CSS variables for theme switching; no duplicated theme styles.
- Use only `content-visibility`, transforms, and opacity for animation where possible.

---

## 14. Migration Plan

The current `apps/web` is small enough to migrate without a second rewrite phase. Keep the backend and URLs fixed.

### Phase 0 — Foundation (1–2 days)

- Add React 19, TypeScript, Tailwind v4, Motion, Base UI/shadcn, Hugeicons, fonts.
- Create `src/design/tokens.css`, `src/ui/` primitives, theme provider, and reduced-motion handling.
- Preserve existing routes and API fetchers behind a thin adapter.
- Add a non-visual shell: rail, top bar, page layout, command palette skeleton.
- Add baseline visual tests and new route snapshots.

### Phase 1 — Flow Board (1–2 days)

- Build `AppShell`, `StageLane`, `TicketCard`, status strip, WIP meter, inspector sheet, New Ticket sheet.
- Add drag-and-drop with keyboard fallback.
- Ensure responsive 1440 / 1280 / 768 / 390 layouts.
- Add empty, loading, error, and reconnect states.

### Phase 2 — Review Cockpit (2–3 days)

- Implement `ProofRail`, resizable 3-pane layout, `DiffViewer`, `EvidenceCard`, `VisualDiffSlider`, `TraceTimeline`, and decision confirmation.
- Add keyboard flows and focus management.
- Add tamper and blocked variants; ensure no decision is possible when state forbids it.

### Phase 3 — Inbox & overlays (1 day)

- Implement master/detail queue, question card, option rows, custom answer, keyboard `J/K/1/2/3`, undo toast.
- Complete command palette and shortcut dialog.

### Phase 4 — Team, Eval Lab & Metrics (1–2 days)

- Build role constellation, lane table, Pareto chart, KPI cards, DORA charts, audit chain seal, hold-to-halt.
- Add ECharts lazy loading and custom theme tokens.

### Phase 5 — Hardening (1–2 days)

- Playwright: new selectors and flows across all five screens; axe 0 critical/serious; keyboard-only paths.
- Visual snapshots for 1440, 1280, 390 in dark and Parchment themes.
- Test reduced-motion mode.
- Performance: `pnpm --filter @studio/web check:bundle`; Lighthouse/CLS.
- Docs: component storybook or `docs/UI_COMPONENTS.md` and a design-token usage guide.

---

## 15. Acceptance Criteria

The redesign is complete when:

- [ ] All five routes are rebuilt in the shared shell and match the tokenized system.
- [ ] Desktop 1440 and mobile 390 screenshots show no overlap, clipped text, or uncontrolled overflow.
- [ ] A ticket can be inspected from board to cockpit to decision in under 60 seconds with keyboard only.
- [ ] Escalation inbox can be triaged with `J/K/1/2/3` and supports undo.
- [ ] Every animation honors `prefers-reduced-motion`.
- [ ] axe-core reports zero critical/serious issues on all five screens.
- [ ] All existing data/API contracts remain intact; no bypass of the state machine or human authority.
- [ ] Bundle stays under 250 KB gzipped.
- [ ] Dark “Obsidian” and light “Parchment” themes pass contrast.
- [ ] The design reads as one system: hairlines, type, motion, status, and spacing are consistent.

---

## 16. Open Decisions for Review

1. **Confirm the theme name** — “Obsidian Atelier” is a working title; it can live in docs without renaming the product.
2. **Choose the default theme** — proposed: Obsidian dark, with Parchment light available from the first release.
3. **Confirm the serif display face** — proposed: Newsreader Variable (available now via Fontsource); fallback: Fraunces if a warmer editorial voice is preferred.
4. **Confirm whether to migrate the vanilla TS UI to React now** — recommended because the premium component library and motion ecosystem are React-native, and the current UI is only ~1.2k LOC.

---

*This plan is intentionally implementation-ready: tokens, components, screens, motion, accessibility, and migration phases are named so development can begin without another design round.*
