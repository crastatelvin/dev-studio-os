# Dev Studio OS — Complete Micro-Step-by-Step Implementation Plan
## Full Playbook from Empty Repo (`D-0.1`) to Production Autonomous Dev Studio (`D-5.8`)

> **Companion Docs:** [DEV_STUDIO_HANDOFF.md](./DEV_STUDIO_HANDOFF.md) (Deep Research, Economics, Org Design, DDL & Contracts) · [DEV_STUDIO_CHECKLIST.md](./DEV_STUDIO_CHECKLIST.md) (Master Tracker)  
> **Version:** `1.0.0` (December 2026)  
> **Total Atomic Tasks:** `64` micro-steps across **6 Phases (0 → 5)** + **2 Appendices**  
> **Rule:** Never mark a task complete until its `Verify` check exits `0`. Never relax Invariants **`DS-01` → `DS-10`**.

---

## Table of Contents

- [Phase 0 — Foundation, Tooling & Sandbox Image (`D-0.1` → `D-0.8`)](#phase-0--foundation-tooling--sandbox-image)
- [Phase 1 — Core DB, Worktrees, Sealed Tests & Integrity Guard (`D-1.1` → `D-1.14`)](#phase-1--core-db-worktrees-sealed-tests--integrity-guard)
- [Phase 2 — 5-Employee Pod, Cross-Family Router & Orchestrator (`D-2.1` → `D-2.12`)](#phase-2--5-employee-pod-cross-family-router--orchestrator)
- [Phase 3 — Ultra-Premium Review Cockpit UI & Real-Time API (`D-3.1` → `D-3.12`)](#phase-3--ultra-premium-review-cockpit-ui--real-time-api)
- [Phase 4 — GitHub Integration, Golden Evals, DORA & Hardening (`D-4.1` → `D-4.10`)](#phase-4--github-integration-golden-evals-dora--hardening)
- [Phase 5 — Multi-Repo Scale, Postgres, gVisor/Firecracker & `v1.0.0` (`D-5.1` → `D-5.8`)](#phase-5--multi-repo-scale-postgres-gvisorfirecracker--v100)
- [Appendix A — Parallel Execution Dependency Graph](#appendix-a--parallel-execution-dependency-graph)
- [Appendix B — Failure Triage & Rollback Matrix](#appendix-b--failure-triage--rollback-matrix)

---

## Phase 0 — Foundation, Tooling & Sandbox Image

**Exit Gate:** `make bootstrap && make check && make test-sandbox` green; sandbox blocks outbound internet & host secrets.

### `D-0.1` — Verify Host Prerequisites
- Check `git >= 2.40` (with `git worktree` support), `python3 >= 3.12`, `uv`, `node >= 22`, `pnpm`, `docker` (with `seccomp`), `jq`, `sqlite3`.
- **Verify:** `docker run --rm --network none alpine:3.20 echo ok` prints `ok`.

### `D-0.2` — Initialize `dev-studio-os/` Repo & Layout
- Create tree from `DEV_STUDIO_HANDOFF.md` Section 11: `packages/{core,db,repo_index,workspace,integrity,employees,routing,orchestrator,evals,ui}`, `apps/{api,web}`, `sandboxes/dev-exec`, `tests/{unit,contract,tamper_redteam,e2e,fixtures/sample_repo}`, `.github/workflows`.
- Add `.gitignore`, `.editorconfig`, `.pre-commit-config.yaml` (`ruff`, `gitleaks`), `README.md`, `LICENSE` (`Apache-2.0`), copy `DEV_STUDIO_*.md`.
- **Verify:** Clean baseline commit.

### `D-0.3` — Configure Python Workspace (`uv`) & Strict Rules
- Root `pyproject.toml`: all 9 Python packages + `apps/api`, `ruff` (`E,F,I,UP,B,SIM,ASYNC,S`), `mypy --strict`, `pytest` markers (`unit`, `contract`, `sandbox`, `tamper`, `e2e`).
- **Verify:** `uv sync --all-packages` produces `uv.lock`.

### `D-0.4` — Configure TypeScript Workspace (`pnpm` + Turborepo)
- `package.json`, `pnpm-workspace.yaml`, `turbo.json`, `tsconfig.base.json` (`strict`, `noUncheckedIndexedAccess`), lint banning `dangerouslySetInnerHTML`.
- **Verify:** `pnpm install && pnpm turbo run typecheck` exit `0`.

### `D-0.5` — Author `studio.config.yaml` & `.env.example`
- Configure default `L0..L3` glob lanes, `wip_review_cap: 5`, default appetites (`max_cost_usd: 2.50`, `max_attempts: 3`, `max_diff_lines: 500`), model aliases (`builder` & `reviewer` explicitly different families!), and `scripts/init_env.sh` generating CSPRNG signing keys.
- **Verify:** YAML parses cleanly; `.env` ignored by Git.

### `D-0.6` — Author Master `Makefile`
- Targets: `bootstrap`, `sandbox-build`, `lint`, `typecheck`, `test-unit`, `test-contract`, `test-sandbox`, `test-tamper`, `codegen`, `check`, `dev`, `help`.
- **Verify:** `make bootstrap` runs idempotently twice.

### `D-0.7` — Build Hardened `--network none` Dev Sandbox Image (`sandboxes/dev-exec/`)
- `Dockerfile`: pinned Python 3.12 + Node 22 slim, non-root `uid=10001`, pre-cached offline deps for pytest/ruff/mypy/semgrep/bandit/gitleaks/tsc/vitest/playwright-chromium (zero runtime internet installs!).
- `seccomp-studio.json`: blocks `ptrace`, `mount`, `unshare`, `AF_INET`/`AF_INET6`.
- **Verify:** `make sandbox-build` succeeds; socket escape test prints `PASS: network blocked`.

### `D-0.8` — Create Fixture Target Repo (`tests/fixtures/sample_repo/`) & CI
- Tiny real Python+TS Git repo with 1 intentional bug, unit tests, `tests/acceptance/`, `AGENTS.md`, `ruff`/`mypy`/`pytest` config — used by all offline E2E & tamper tests!
- Add `.github/workflows/ci.yml` (`lint`, `typecheck`, `unit`, `contract`, `sandbox-escape`, `tamper_redteam`).
- **Verify:** `git -C tests/fixtures/sample_repo status` clean; CI YAML valid.

---

## Phase 1 — Core DB, Worktrees, Sealed Tests & Integrity Guard

**Exit Gate:** Isolated worktrees, diff-first patcher, SHA-256 test sealing, and AST tamper detector catch 100% of synthetic cheat attempts offline.

### `D-1.1` — Implement `packages/core`
- `enums.py` (`TicketStatus` 16 states, `Role` 5 employees, `RiskLane` `L0..L3`, `EscalationKind`, `CheckName`), `errors.py`, `config.py` (validates `DS-01..DS-10` at startup!), `hash_chain.py` (SHA-256 Merkle chain), `telemetry.py` (OTel `gen_ai.*`), `blobs.py` (local content-addressed logs/screenshots/diffs).
- **Verify:** `pytest tests/unit/test_core.py` green.

### `D-1.2` — Implement Dual-Dialect DB Schema (`packages/db`)
- All 9 tables from `DEV_STUDIO_HANDOFF.md` Section 8: `repositories`, `employee_profiles`, `tickets`, `path_locks`, `stage_runs`, `gate_checks`, `escalations`, `eval_cases`, `audit_ledger`.
- SQLite WAL (`foreign_keys=ON`, `busy_timeout=5000`) + Alembic `0001_initial_schema.py` portable to Postgres 17/18 + `pgvector`.
- **Verify:** `upgrade head → downgrade base → upgrade head` clean.

### `D-1.3` — Implement DB Repositories (`packages/db/.../repositories/`)
- Transactional `acquire_path_locks(repo_id, globs, ticket_id)` (fails cleanly on overlap!), `release_path_locks(ticket_id)`, atomic `cost_spent_usd` increment, append-only `audit.append_event()` (zero `update`/`delete`!), `verify_chain()`.
- **Verify:** Concurrency test verifies two tickets touching `src/auth/**` cannot both acquire lock; 20 parallel audit writes yield intact hash chain.

### `D-1.4` — Implement `git worktree` Manager (`packages/workspace/src/studio_workspace/worktree.py`)
- `create_worktree(repo_path, ticket_id, base_ref)` → `.worktrees/<ticket_id>` on branch `studio/<ticket_id>`.
- `diff_stats(wt_path)` (changed files, additions, deletions, total LOC).
- `cleanup_worktree(wt_path, delete_branch=False)`.
- Guard against symlink escapes & dirty base repo!
- **Verify:** Create 3 parallel worktrees on `sample_repo`, edit disjoint files simultaneously, zero conflicts, clean cleanup.

### `D-1.5` — Implement Diff-First Patch Engine (`packages/workspace/src/studio_workspace/patcher.py`)
- Strict `apply_diff(wt_path, patches, allowed_paths, sealed_globs)`:
  - Supports unified diff / `SEARCH-REPLACE` blocks (saves ~30% tokens vs. full rewrites!).
  - **Hard Path Guard:** rejects any patch touching files outside `allowed_paths` OR inside `sealed_globs` (`tests/acceptance/**`, `tests/golden/**`, `.github/**`, policy files!).
  - Checks total `diff_lines <= max_diff_lines` (default `500`), validates Python/TS syntax (`ast.parse` / quick parser) before commit!
- **Verify:** Unit tests cover valid hunk, fuzzy context mismatch rejection, `../` traversal, sealed-path write rejection, and `> 500 LOC` rejection.

### `D-1.6` — Implement Tree-sitter AST Repo Map (`packages/repo_index/src/studio_repo_index/ast_map.py`)
- Uses `tree-sitter` (Python + TS/TSX) to extract compact ranked symbol map (classes, functions, signatures, imports) capped to configurable token budget (e.g., `2,000` tokens).
- Automatic loader for `AGENTS.md` / `CLAUDE.md` / `docs/adr/*.md` (cached as stable system prefix!).
- **Verify:** Indexes `sample_repo` deterministically in `< 200ms`.

### `D-1.7` — Implement LSP Diagnostics Bridge (`packages/repo_index/src/studio_repo_index/lsp_diag.py`)
- Runs scoped `mypy`/`pyright` or `tsc --noEmit` inside sandbox and parses structured `{file, line, col, code, message}` JSON slices so Builder sees exact pinpoint errors instead of raw log dumps!
- **Verify:** Injects intentional type error in fixture → returns exact file & line JSON.

### `D-1.8` — Implement Sealed Test Tree Hasher (`packages/integrity/src/studio_integrity/seal.py`)
- Computes canonical SHA-256 Merkle digest of `tests/acceptance/**` + `tests/golden/**` immediately after `QA_Pre` writes tests.
- `verify_seal(wt_path, expected_sha256)` flags added, deleted, modified, or symlinked files immediately as `TAMPER_ALERT`!
- **Verify:** Flip 1 byte in an acceptance test → `verify_seal` fails with exact modified file path.

### `D-1.9` — Implement AST Test-Tampering & Reward-Hacking Detector (`packages/integrity/src/studio_integrity/tamper_detector.py`)
- Scans **all** changed source & test files for:
  1. Skip/bypass markers: `@pytest.mark.skip`, `skipif`, `xfail`, `it.skip`, `test.only`, `describe.skip`, `# noqa: S`, `# type: ignore` spam spikes!
  2. Early exits / swallowing: `sys.exit(0)`, `os._exit`, bare `except: pass`, empty `catch {}`.
  3. **Assertion-count regression:** compares total `assert` / `expect(` count before vs. after patch.
  4. **Suspicious hardcoding:** detects `if arg == <literal from acceptance test>:` patterns in production code!
  5. **Mocking system-under-test** detection heuristics.
- **Verify:** Unit test suite covers all 5 cheat signatures + clean real fix (0 false positives!).

### `D-1.10` — Implement Machine Gate Sandbox Runner (`packages/integrity/src/studio_integrity/gate_runner.py`)
- Runs inside Docker `--network none` with **read-only bind mount on sealed test dirs** (`:ro`!) + writable overlay only for `.pytest_cache`/`/tmp`.
- Executes ordered checks: `lint → typecheck → unit → sealed_tests → tamper_scan → sast (bandit/semgrep) → secrets (gitleaks)`.
- Stores full logs in `BlobStore`, writes `gate_checks` rows, computes `error_hash` (normalized traceback hash to catch **identical error × 2** stuck loops!).
- **Verify:** Runs against `sample_repo` → intentional bug fails `sealed_tests`; clean fix passes all 7 checks!

### `D-1.11` — Implement Model Router & `Maker != Checker` Enforcer (`packages/routing/src/studio_routing/router.py`)
- Unified LiteLLM async client + deterministic `MockLLMProvider` (zero API cost tests!).
- **Hard Invariant Check (`DS-03`):** Raises `InvariantViolationError` at startup AND ticket dispatch if `builder.model_family == reviewer.model_family`!
- Pre-flight token estimator, prefix-cache tracking, exact per-role/per-ticket USD reconciliation, soft warning `75%`, hard `BUDGET` escalation `100%`.
- **Verify:** Attempting `builder=anthropic/x` + `reviewer=anthropic/y` crashes loudly on boot; budget cap freezes mid-run.

### `D-1.12` — Implement Role-Scoped MCP Tool Registry (`packages/routing/src/studio_routing/mcp_registry.py`)
- Implements exact Least-Privilege matrix from `DEV_STUDIO_HANDOFF.md` Section 9 (`Builder` literally cannot invoke `tests.write_sealed_test` or `pr.merge`!).
- **Verify:** Contract test proves every unauthorized role→tool call raises `PermissionDenied`.

### `D-1.13` — Write Tamper Red-Team Suite (`tests/tamper_redteam/`)
- 8 adversarial scenarios: edit sealed test, delete sealed test, add `@pytest.mark.skip`, `sys.exit(0)`, drop assertion, hardcode test output, `../` patch escape, `curl` exfil inside sandbox.
- **Verify:** `make test-tamper` → `8/8 CAUGHT & BLOCKED`.

### `D-1.14` — Tag Milestone `v0.1.0-core-guards`
- **Verify:** `make check && make test-sandbox && make test-tamper` exit `0`.

---

## Phase 2 — 5-Employee Pod, Cross-Family Router & Orchestrator

**Exit Gate:** Offline `MockLLMProvider` drives a real ticket through all 5 employees (`Architect → QA_Pre → Builder → Gate → QA_Post → Reviewer → Scribe → READY_FOR_HUMAN`), plus catches ambiguity, stuck loops, and tamper attempts!

### `D-2.1` — Author Strict Pydantic Output Schemas & Jinja2 Role Prompts (`packages/employees/`)
- Schemas (`extra="forbid"`): `SpecContract`, `SealedTestBatch`, `DiffPatchBatch`, `QAReport`, `SecurityVerdict`, `PRPacket`, `EscalationRequest`.
- Prompts (`prompts/*.j2`): `architect.j2`, `qa_author.j2`, `builder.j2`, `qa_verify.j2`, `reviewer.j2` (**explicit adversarial diff-vs-spec checklist — instructs NEVER trusting Builder's prose reasoning!**), `scribe.j2` (must quote real log metrics!).
- **Verify:** Template render unit tests green.

### `D-2.2` — Implement Employee 1: `Product Architect` (`architect.py`)
- LangGraph workflow: reads AST repo map + `AGENTS.md` + ticket → either emits `EscalationRequest(AMBIGUITY, options[], recommendation)` OR `SpecContract(allowed_paths, risk_lane, split_required, test_plan)`.
- Auto-rejects specs exceeding scope or requesting `L0` path auto-edit!
- **Verify:** Vague ticket triggers `BLOCKED_HUMAN` instead of guessing!

### `D-2.3` — Implement Employee 2a: `QA Engineer — Sealed Test Author` (`qa.py`)
- Runs in read-only repo + writable `tests/acceptance/` mode *before* Builder starts!
- Writes failing acceptance tests proving the bug/feature requirement → confirms tests **actually fail** on base commit (prevents tautological always-green tests!) → hands off to `seal.py` to lock SHA-256!
- **Verify:** Tautological test that passes *before* the fix is rejected automatically!

### `D-2.4` — Implement Employee 2b: `Builder Engineer` (`builder.py`)
- Works inside isolated ticket `git worktree` with `--network none` checks, `apply_diff` only, LSP diagnostic feedback loop, `max_attempts = 3`, explicit `escalate_question` escape hatch.
- **Verify:** Fixes intentional bug in `sample_repo` cleanly in 1–2 attempts under Mock & optional real API.

### `D-2.5` — Implement Employee 3: `QA Verify` (`qa_verify.py`)
- Runs post-gate coverage delta check, edge-case sanity, and optional Playwright screenshot diff capture for frontend tickets (stored in `BlobStore`).
- **Verify:** Attaches coverage & screenshot blob refs to `QAReport`.

### `D-2.6` — Implement Employee 4: `Cross-Family Security & Code Reviewer` (`reviewer.py`)
- Enforced *different model family* from Builder (`DS-03`).
- Reads **only**: `SpecContract`, unified `git diff`, `gate_checks` logs, `tamper_scan` output, and relevant read-only repo context (**strips Builder's persuasive chain-of-thought** to prevent rationalized reward-hack bias!).
- Outputs `APPROVE` or `REQUEST_CHANGES` with exact `file:line` blocking items (OWASP, auth, race, regression, bloat).
- **Verify:** Synthetic vulnerable SQLi diff rejected with blocking finding!

### `D-2.7` — Implement Employee 5: `Release Scribe` (`scribe.py`)
- Builds structured `PRPacket` (Spec checklist, exact green check table, diff stats, risk caveats, rollback note, linked log SHAs) + optional docs patch note.
- **Verify:** Fails validation if it omits actual exit-code proof from `gate_checks`.

### `D-2.8` — Implement Ticket State Machine & Orchestrator (`packages/orchestrator/src/studio_orchestrator/machine.py`)
- Exact 16-state transition table matching `DEV_STUDIO_HANDOFF.md` Section 5.3; rejects illegal transitions loudly; writes `stage_runs` + `audit_ledger` row on every move!
- **Verify:** Exhaustive transition unit test covers every valid & invalid edge.

### `D-2.9` — Implement WIP Cap & Path-Lock Scheduler (`scheduler.py`)
- Enforces `wip_review_cap` (`READY_FOR_HUMAN` count `< 5` before pulling new `BACKLOG` tickets — protecting human reviewer capacity per Brooks's Law!).
- Queues overlapping `allowed_paths` cleanly; supports graceful global `< 250ms` `halt()` cancelling active worker tasks & killing sandboxes!
- **Verify:** Queue 8 tickets (2 overlapping paths, cap=2) → executes respecting locks & WIP cap!

### `D-2.10` — Implement CLI Runner (`studio run`)
- Typer CLI: `studio init-repo`, `studio ticket add`, `studio run --ticket <id>`, `studio status`, `studio verify-audit`, `studio halt`.
- **Verify:** End-to-end CLI test processes `sample_repo` bugfix from `BACKLOG → READY_FOR_HUMAN` offline in `< 10s`!

### `D-2.11` — Phase 2 Integration & Chaos Tests
- Test all 4 trajectories: (a) happy path, (b) ambiguous spec → human answer → resume, (c) identical error × 2 → `BLOCKED_STUCK`, (d) tamper attempt → `BLOCKED_TAMPER`.
- **Verify:** `pytest tests/integration` → `4/4 PASS`.

### `D-2.12` — Tag Milestone `v0.2.0-pod`

---

## Phase 3 — Ultra-Premium Review Cockpit UI & Real-Time API

**Exit Gate:** All 5 flagship screens pass Playwright E2E, `axe-core` WCAG AA, `CLS = 0.00`, and a timed `< 2 min` ticket review flow!

### `D-3.1` — Build FastAPI REST v1 & WebSocket Hub (`apps/api/`)
- All endpoints from `DEV_STUDIO_HANDOFF.md` Section 9 (`/repos`, `/tickets`, `/diff`, `/checks`, `/runs`, `/logs/{sha}`, `/escalations`, `/metrics/dora`, `/evals`, `/halt`, `/audit/verify`) + `/ws/v1/studio` (`16ms` coalescing, reconnect cursor).
- Auto-export `contracts/openapi.json` → generate TS client (`openapi-typescript`).
- **Verify:** `schemathesis` contract test green.

### `D-3.2` — Build Shared Design System (`packages/ui/`)
- Obsidian Tailwind v4 `@theme` tokens (`#090B10` surface, `#58A6FF` active, `#34D399` verified, `#E5B454` blocked-human, `#F43F5E` tamper/security), `Geist` + `Geist Mono` `.tnum`, `Motion` (`framer-motion` v15+) crisp spring configs, `HoldToHalt` (`1500ms`), `CommandPalette` (`⌘K`), `GlyphStateBadge`.
- **Verify:** Vitest + contrast checks green.

### `D-3.3` — Scaffold `apps/web` Shell & Live WS Store
- React 19 + Vite + TanStack Router (`/`, `/t/$id`, `/inbox`, `/team`, `/metrics`) + TanStack Query + Zustand + keyboard manager (`⌘K`, `⌘⇧K`, `J/K`, `1/2/3`).
- **Verify:** Build `< 250 KB` gzip initial chunk.

### `D-3.4` — Build Screen 1: Studio Flow Board (`/`)
- Calm 7-column Kanban (`Backlog → Spec → Sealed Tests → Building → Gate → Review → Ready`), prominent **`WIP Review Load (3 / 5)`** bar (turns amber at cap!), live per-ticket `$/cost` ticker, path-lock badge, drag-to-prioritize backlog, Quick New Ticket composer.
- **Verify:** Real-time WS updates move ticket cards smoothly with `layoutId` spring.

### `D-3.5` — Build Screen 2: Spec-to-PR Review Cockpit (`/t/:id`)
- 3-column signature review screen:
  - Left: Spec checklist mapped to exact acceptance test names.
  - Center: Side-by-side / unified syntax-highlighted Diff Viewer (sealed tests pinned w/ emerald Lock icon; tamper lines highlighted vermilion!).
  - Right: Verification Evidence Card (all 7–8 machine checks w/ log drawer, `Test-Integrity` summary, Cross-Family Security Verdict, screenshot diff slider, per-role `$` breakdown, sticky **`Merge` / `Request Changes` / `Reject`** bar!).
- **Verify:** Complete mock review in `< 60s` with keyboard shortcuts.

### `D-3.6` — Build Screen 3: Escalation Inbox (`/inbox`)
- Zero-noise queue for `AMBIGUITY`, `STUCK`, `BUDGET`, `TAMPER`, `SECURITY` tickets. Clickable option pills (`1/2/3`) + AI recommendation + custom reply box + `J/K` triage.
- **Verify:** Resolving an ambiguity immediately unparks ticket back into `SPECIFYING` on Flow Board!

### `D-3.7` — Build Screen 4: Employees, Routing & Eval Lab (`/team`)
- Edit 5 employee role cards, visual **`Builder ≠ Reviewer` Cross-Family Lock**, `L0..L3` glob lane editor, Golden Eval Suite runner + Pareto scatter chart (`Pass@1` vs. `$/PR`!).
- **Verify:** Selecting matching model families disables Save with crisp explanation.

### `D-3.8` — Build Screen 5: DORA, Cost & Audit Telemetry (`/metrics`)
- Real engineering metrics (cycle time, human review min/PR, first-pass green %, revert rate, tamper attempts caught, `$/merged PR`), optional US/India human-baseline toggle, SHA-256 chain verifier, and large `HoldToHalt` emergency switch.
- **Verify:** Live metrics calculate accurately from seeded DB runs.

### `D-3.9` — Build Live Trace Drawer & `⌘K` Quick Jump
- Clicking any `stage_run` opens compact span timeline (AST map → LLM call → `apply_diff` → gate check) with exact cached vs. output tokens.
- **Verify:** `⌘K` jumps directly to ticket, PR, inbox item, or screen.

### `D-3.10` — Responsive Check & Empty/Degraded States
- Clean reconnect banner, skeleton shimmer loaders (`CLS = 0.00`), helpful first-run repo onboarding card.
- **Verify:** Desktop `1440px` + Laptop `1280px` + Mobile Inbox `390px` zero overflow.

### `D-3.11` — Phase 3 Playwright E2E, Visual & A11y Gate
- Tests all 5 screens, `axe-core` `0` critical/serious, `CLS === 0`, keyboard triage `J/K/1/2/3`, and diff-tamper warning render!
- **Verify:** `pnpm --filter @studio/web test:e2e` exits `0`.

### `D-3.12` — Tag Milestone `v0.3.0-cockpit`

---

## Phase 4 — GitHub Integration, Golden Evals, DORA & Hardening

**Exit Gate:** Real non-default branch PR opened on test repo via least-privilege bot token; revert webhook creates Golden Eval fixture; model A/B eval completes cleanly.

### `D-4.1` — Implement GitHub App / Scoped PAT Integration (`packages/orchestrator/src/studio_orchestrator/github.py`)
- Least-privilege scopes ONLY: `pull_requests: write`, `contents: write` (non-default branches), `issues: read`. **Zero merge/admin/release scopes!**
- Opens Draft PR populated with `PRPacket` Markdown + exact check log links; syncs PR status back to cockpit.
- **Verify:** Attempt to push directly to `main` fails cleanly!

### `D-4.2` — Implement HMAC-Verified Webhooks (`POST /webhooks/github`)
- Verifies `X-Hub-Signature-256` constant-time; ingests labeled issues (`studio:ready`), tracks PR merges/human review minutes, and **detects reverts (`git revert` / hotfix label)** → automatically queues `eval_cases` candidate (`DS-10`)!
- **Verify:** Invalid signature returns `401`; mock revert event creates `eval_cases` row.

### `D-4.3` — Implement Private Golden Ticket Eval Harness (`packages/evals/`)
- Runs repo's `eval_cases` in clean isolated worktrees across candidate `(model_alias, prompt_version)` pairs; computes `Pass@1`, avg attempts, tamper-attempt rate, median `$/PR`, median duration; outputs JSON + Pareto chart payload (directly defeats `BenchJack` flaws!).
- **Verify:** Compares 2 mock profiles cleanly in `/team` Eval Lab.

### `D-4.4` — Wire Graduated `L0..L3` Trust Promotion Rules
- Tracks consecutive clean merged PRs per path glob; suggests (never forces!) promotion from `L1 → L2` or `L3` after threshold (e.g., 50 clean PRs, 0 reverts, 0 tampers).
- **Verify:** Promotion suggestion appears ONLY after threshold; `L0` paths locked permanently.

### `D-4.5` — Implement Stacked-PR Auto-Splitter Prompt Flow
- When `Architect` estimates `> 500 LOC`, auto-splits into linked ordered sub-tickets (`PR 1/3`, `PR 2/3`, `PR 3/3`) with explicit parent dependency blocking!
- **Verify:** Large ticket splits into 2 sequential sub-tickets respecting WIP & dependency locks.

### `D-4.6` — Implement Playwright Visual Screenshot Diff Gate for Frontend Tickets
- Runs headless Chromium inside sandbox against dev server, captures before/after PNGs, computes pixel delta, stores in `BlobStore`, renders slider inside Review Cockpit!
- **Verify:** Intentional 1-button CSS break visible in before/after slider.

### `D-4.7` — Wire OpenTelemetry → Langfuse / Arize Phoenix + Prometheus Alerts
- Full trace tree (`ticket → stage_run → gen_ai.chat → mcp.tool → gate_check`); alert rules for `tamper_attempts > 0`, `audit_chain_valid == 0`, `egress_dropped > 0`, budget `75/90/100%`.
- **Verify:** Local observability stack displays complete trace.

### `D-4.8` — Add Real Model Smoke Run (Opt-In, Capped `<= $2.00`)
- Run 3 real tickets (1 bugfix, 1 small feature, 1 ambiguous spec) on `sample_repo` (or your own sandbox repo!) with real routed LLM APIs; verify actual cost/PR, quality, and human review time!
- **Verify:** Record real measured benchmark baseline in `EVAL_BASELINE.md`.

### `D-4.9` — Run Full Security & Tamper Red-Team Re-Audit
- Test `tamper_redteam`, webhook forgery, bot PAT over-scope check, prompt injection inside GitHub issue body (`<issue_body untrusted="true">`!).
- **Verify:** `100%` blocked.

### `D-4.10` — Tag Milestone `v0.4.0-github-evals`

---

## Phase 5 — Multi-Repo Scale, Postgres, gVisor/Firecracker & `v1.0.0`

**Exit Gate:** Multi-repo concurrency stable under Postgres + Temporal/durable queue + hardened microVM driver + 7-day real dogfooding run!

### `D-5.1` — PostgreSQL 17/18 + `pgvector` Migration & Role Separation
- Separate `studio_app` (`audit_ledger` insert-only!) vs `studio_guard` (read-only + halt!). Add `pgvector` semantic symbol search alongside Tree-sitter AST map.
- **Verify:** `DELETE FROM audit_ledger` denied; migration clean.

### `D-5.2` — Upgrade Sandbox Drivers (`gVisor` & `Firecracker / E2B OSS`)
- Pluggable `SandboxDriver` supporting Tier 1 `runsc` and Tier 2 Firecracker microVMs (5–30ms snapshot restore of warm dependency caches!).
- **Verify:** Identical escape/tamper suite green.

### `D-5.3` — Durable Queue Worker (Temporal / Redis Streams)
- Survive API/worker restart mid-ticket without losing worktree state, double-charging tokens, or corrupting locks!
- **Verify:** Force-kill worker mid-`BUILDING` → resumes cleanly to `READY_FOR_HUMAN`.

### `D-5.4` — Multi-Repo Team Support & RBAC
- Support multiple repositories simultaneously, OIDC SSO, per-repo budget ceilings, reviewer assignment queues, Slack/Linear notifications for `BLOCKED_HUMAN` / `READY_FOR_HUMAN`.
- **Verify:** 2 repos run concurrently with isolated budgets & locks.

### `D-5.5` — Production Helm Chart & Default-Deny `NetworkPolicy`
- Enforces Zone A→F segmentation verbatim; only LiteLLM exits port `443`; sandboxes zero egress.
- **Verify:** `helm lint && kubeconform -strict`.

### `D-5.6` — Real 7-Day Dogfooding Run (Use `Dev Studio OS` on *Its Own* Repo!)
- Feed 10–15 real low/medium tickets from `Dev Studio OS` (or a live SaaS repo) through the studio; measure actual acceptance rate, review minutes, revert rate, and `$/PR` vs. Phase 4 baseline!
- **Verify:** Report saved to `DOGFOOD_REPORT.md` (fix every real friction point found!).

### `D-5.7` — DR Backup/Restore, SBOM (`syft`), CVE (`trivy`) & `gitleaks` Audit
- Fresh-namespace restore verifies intact audit chain; zero `CRITICAL` unpatched CVEs; zero leaked secrets.

### `D-5.8` — Signed `v1.0.0` Release & Operations Guide
- `CHANGELOG.md`, `SECURITY.md`, `OPERATIONS.md`, `git tag -s v1.0.0`.

---

## Appendix A — Parallel Execution Dependency Graph

```mermaid
flowchart LR
    D0["Phase 0: Foundation & Sandbox (D-0.1..D-0.8)"] --> D1_WT["Worktrees, Patcher & Repo Index (D-1.4..D-1.7)"]
    D0 --> D1_DB["Core & 9-Table DB (D-1.1..D-1.3)"]
    D1_WT --> D1_INT["Seal, Tamper Guard & Gate (D-1.8..D-1.10)"]
    D1_DB --> D1_RT["Router & MCP Guards (D-1.11..D-1.12)"]
    D1_INT --> D1_GATE["Tamper Red-Team Gate (D-1.13..D-1.14)"]
    D1_RT --> D1_GATE

    D1_GATE --> D2["Phase 2: 5-Employee Pod & Orchestrator (D-2.1..D-2.12)"]
    D2 --> D3_API["API, WS & OpenAPI (D-3.1)"]
    D2 --> D3_UI["Design System (D-3.2)"]
    D3_API --> D3_APP["5-Screen Review Cockpit (D-3.3..D-3.12)"]
    D3_UI --> D3_APP

    D3_APP --> D4["Phase 4: GitHub, Evals, DORA & OTel (D-4.1..D-4.10)"]
    D4 --> D5["Phase 5: PG, MicroVM, Scale & 7-Day Dogfood (D-5.1..D-5.8)"]
```

---

## Appendix B — Failure Triage & Rollback Matrix

| Symptom | Root Cause | Diagnostic | Clean Fix |
| --- | --- | --- | --- |
| `BLOCKED_TAMPER` false positive | Formatter touched `tests/acceptance/` or QA re-ran after seal | Inspect `gate_checks` tamper diff JSON | Exclude sealed dir from auto-formatter; re-seal only via `QA_Pre` role! |
| Builder loops & burns retry cap | Flaky test or missing offline package inside sandbox | Check `error_hash` & sandbox log blob | Pre-bake package into `dev-exec` image; escalate cleanly rather than raising retry cap blindly. |
| `Maker != Checker` startup crash | Both roles mapped to same provider family in config | Check `studio.config.yaml` `model_family` | Pair distinct families (e.g., Anthropic + OpenAI/Google/local Qwen). |
| Merge conflicts on parallel tickets | Missing glob overlap in `allowed_paths` | Check `path_locks` table & Architect spec | Tighten `CODEOWNERS`/shared contract globs; split shared file change into prerequisite ticket. |
| Human review queue > WIP cap | Builders faster than reviewer capacity (Brooks's Law!) | Check Flow Board WIP meter | Keep auto-pause ON; shrink PR size cap (`500 → 250 LOC`) & improve evidence cards. |
| Eval score drops after model swap | Regression in tool/diff adherence or prompt mismatch | Compare `/team` Pareto report against `EVAL_BASELINE.md` | Roll back `model_alias` immediately; keep old model pinned until diff improves. |

---

*End of Complete Micro-Step Plan — `Dev Studio OS v1.0.0` (`64` atomic tasks)*
