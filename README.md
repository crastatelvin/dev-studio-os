<div align="center">

<img src="docs/assets/readme/banner.svg" alt="Dev Studio OS — One human in command. Five AI employees. Every change proven." width="100%" />

<br />

**The autonomous software engineering studio for teams that refuse to trade trust for speed.**

One human lead directs a five-role pod of AI employees — Architect, QA, Builder, Cross-family Reviewer, Release Scribe — that turns product tickets into sealed, tested, security-reviewed, merge-ready pull requests inside isolated worktrees and networkless sandboxes.

[![CI Status](https://img.shields.io/github/actions/workflow/status/crastatelvin/dev-studio-os/ci.yml?branch=main&style=for-the-badge&logo=githubactions&logoColor=white)](https://github.com/crastatelvin/dev-studio-os/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/License-Apache_2.0-d59b6b?style=for-the-badge&logo=apache&logoColor=white)](LICENSE)
[![Version](https://img.shields.io/badge/version-v1.0.0-d59b6b?style=for-the-badge)](CHANGELOG.md)
[![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)](pyproject.toml)
[![Node](https://img.shields.io/badge/Node-22-5FA04E?style=for-the-badge&logo=nodedotjs&logoColor=white)](package.json)

[Quick start](#quick-start) · [Architecture](#architecture) · [The ten non-negotiables](#the-ten-non-negotiables) · [Visual tour](#the-studio-in-five-frames) · [Security](SECURITY.md) · [Operations](OPERATIONS.md)

</div>

<details>
<summary><strong>Contents</strong></summary>

- [A studio, not a chat box](#a-studio-not-a-chat-box)
- [The studio in five frames](#the-studio-in-five-frames)
- [The pod](#the-pod)
- [The ten non-negotiables](#the-ten-non-negotiables)
- [How a ticket moves](#how-a-ticket-moves)
- [Architecture](#architecture)
- [Interface: Obsidian Atelier](#interface-obsidian-atelier)
- [Quick start](#quick-start)
- [Environment](#environment)
- [Testing & verification](#testing--verification)
- [Status & honesty](#status--honesty)
- [Production shape](#production-shape)
- [Repository map](#repository-map)
- [Documentation](#documentation)
- [Security](#security)
- [License](#license)

</details>

---

## A studio, not a chat box

Most coding agents optimize for the first plausible diff. Dev Studio OS optimizes for the **proof that the diff is safe to merge**.

- **Spec before code.** A ticket is turned into a bounded specification with observable requirements and allowed paths.
- **Sealed tests before the fix.** QA authors acceptance tests independently; the Builder never gets write access to them.
- **Maker ≠ checker.** The Reviewer runs on a different model family from the Builder. The lock is structural, not a prompt.
- **Deterministic gates before human review.** Lint, types, unit tests, sealed acceptance tests, secrets, SAST, and tamper checks run in a networkless sandbox.
- **One human owns the merge.** There are zero AI merge or production credentials. A human approves, requests changes, or rejects every ticket.
- **Every state transition is hash-chained.** The audit ledger is append-only and externally anchored. Changing history breaks the chain.

The result is a calm review cockpit: spec on the left, diff and sealed-test integrity in the middle, evidence and a human decision on the right.

---

## The studio in five frames

Screenshots are captured from the shipped **Obsidian Atelier** interface.

### 1. Studio Floor · the live flow board

Seven lanes, a hard WIP review cap, and a single pulse for the studio. Every active case exposes its state, branch lock, and spend.

<img src="docs/assets/readme/studio-floor.webp" alt="Dev Studio OS Studio Floor showing seven flow lanes, a WIP review meter, and ticket cards" width="100%" />

### 2. Review Cockpit · human decision in minutes

The spec, diff, sealed-test tamper warning, visual diff, trace, and decision actions live in one evidence-first workspace.

<img src="docs/assets/readme/review-cockpit.webp" alt="Dev Studio OS Review Cockpit with specification, tamper warning, diff, evidence, visual diff slider, and approve request changes reject actions" width="100%" />

### 3. Escalation Inbox · judgment queue

When a case needs product taste or a policy call, the studio pauses. The human answers with one of the proposed options or guides the studio directly.

<img src="docs/assets/readme/escalation-inbox.webp" alt="Dev Studio OS Escalation Inbox with open human questions, AI recommendation, and option pills" width="100%" />

### 4. Team & Eval Lab · the pod under glass

Five roles, their model families, cost rates, routing lanes, the cross-family lock, and a Pareto view of candidate profiles on private golden tickets.

<img src="docs/assets/readme/team-eval-lab.webp" alt="Dev Studio OS Team and Eval Lab showing the pod roles, routing lanes, cross-family lock, eval profiles, and Pareto frontier chart" width="100%" />

### 5. Trust & Telemetry · the quiet scoreboard

DORA totals, status distribution, spend, and cryptographic audit verification in one view.

<img src="docs/assets/readme/trust-telemetry.webp" alt="Dev Studio OS Trust and Telemetry dashboard with ticket totals, spend, status distribution, and verified audit chain" width="100%" />

---

## The pod

Five explicit roles. No group chat. No shared mutable worktree.

| Role | Owns | Guardrail |
| --- | --- | --- |
| **Architect** | Turns a ticket into a bounded spec with observable checks and allowed paths. | Must surface ambiguity; never guesses through a product decision. |
| **QA** | Authors acceptance tests before the builder sees the code. | Sealed with SHA-256 and mounted read-only for the builder. |
| **Builder** | Implements the smallest correct diff through unified patches. | No write access to sealed tests; bounded by attempts, cost, diff size, and wall time. |
| **Reviewer** | Cross-family review of the diff, tests, evidence, and failure modes. | Must be a different model family from the Builder (`DS-03`). |
| **Release Scribe** | Assembles the PR packet, evidence, logs, and release notes. | Cannot merge. Human owns `main`. |

**Routing lanes** limit what autonomy is allowed by path. L0 — `infra/prod/**`, `terraform/**`, `billing/**` — is always spec-and-audit-only. L1–L3 cover application code, unit tests, scripts, and documentation. See [`studio.config.yaml`](studio.config.yaml).

---

## The ten non-negotiables

`DS-01` through `DS-10` are enforced in code and tested by unit, contract, tamper red-team, and e2e suites. [`docs/DECISIONS.md`](docs/DECISIONS.md) resolves ambiguity and is normative.

| # | Invariant | Enforcement |
| --- | --- | --- |
| `DS-01` | **Human owns `main` and production** | Zero AI merge or production tokens. Human approval is a first-class state transition. |
| `DS-02` | **Sealed acceptance tests** | SHA-256 seal, read-only mount, separate execution volume. |
| `DS-03` | **Maker ≠ Checker** | Builder and Reviewer must be different model families. |
| `DS-04` | **Zero network in code sandboxes** | `--network none` plus seccomp profile and offline dependencies. |
| `DS-05` | **1 ticket = 1 worktree + container** | No shared mutable trees. Isolated branches and execution. |
| `DS-06` | **Machine gate before human review** | Lint, types, tests, secrets, SAST, tamper detection, and rubric checks. |
| `DS-07` | **Hard appetite ceilings** | `max_cost_usd`, `max_attempts=3`, `max_diff_lines=500`, `max_wall_minutes`. |
| `DS-08` | **Diff-first editing** | Unified patches via `apply_diff`, not wholesale rewrites. |
| `DS-09` | **Immutable audit ledger** | Hash chain plus externally signed anchor. Append-only database privileges. |
| `DS-10` | **Revert → eval fixture** | Reverted PRs become regression cases for the golden suite. |

---

## How a ticket moves

The state machine is the single authority on legal transitions. Every edge has allowed roles, an event name, and an audit record.

```mermaid
flowchart LR
  INTAKE --> SPEC_DRAFTING --> SPEC_REVIEW --> SPEC_APPROVED --> TEST_AUTHORING --> TESTS_SEALED --> BUILDING --> CHECKING
  CHECKING -->|green| REVIEWING --> HUMAN_REVIEW
  CHECKING -->|bounded retry| BUILDING
  CHECKING -->|tamper detected| BLOCKED_TAMPER
  SPEC_DRAFTING -->|ambiguity| BLOCKED_HUMAN
  TEST_AUTHORING -->|seal refused| BLOCKED_HUMAN
  BUILDING -->|appetite reached| BLOCKED_HUMAN
  REVIEWING -->|changes requested| BUILDING
  HUMAN_REVIEW -->|approve| MERGING --> MERGED
  HUMAN_REVIEW -->|request changes| BUILDING
  HUMAN_REVIEW -->|reject| REJECTED
  MERGED -->|human revert| REVERTED
  BLOCKED_TAMPER -->|human re-seal| TEST_AUTHORING
  BLOCKED_HUMAN -->|human recovery| SPEC_DRAFTING
  BLOCKED_HUMAN -->|human recovery| TESTS_SEALED
  BLOCKED_HUMAN -->|human recovery| BUILDING

  classDef human fill:#d59b6b,color:#1a110a,stroke:#e9ba92,stroke-width:2px;
  classDef stop fill:#3a1916,color:#ffd4cc,stroke:#ee9184;
  classDef done fill:#173224,color:#8ac7a0,stroke:#8ac7a0;
  class SPEC_REVIEW,HUMAN_REVIEW human;
  class BLOCKED_HUMAN,BLOCKED_TAMPER stop;
  class MERGED done;
```

The full transition table lives in [`packages/core/src/studio_core/transitions.py`](packages/core/src/studio_core/transitions.py).

---

## Architecture

```mermaid
flowchart TB
  HUMAN["Human lead"] --> UI["Review Cockpit<br/>React 19 · Obsidian Atelier"]
  GH["GitHub issues & webhooks"] --> API["FastAPI control plane"]
  UI --> API
  API --> ORC["Orchestrator + state machine"]
  ORC --> POD["5-role pod<br/>Architect · QA · Builder · Reviewer · Scribe"]
  POD --> ROUTER["Cross-family model router"]
  ROUTER --> MODELS["Anthropic · OpenAI · OpenAI-compatible providers"]
  ORC --> WT["Isolated git worktree"]
  WT --> SBOX["Hardened sandbox<br/>--network none · seccomp"]
  ORC --> DB[("PostgreSQL 18 + pgvector<br/>SQLite for local")]
  ORC --> AUDIT["Hash-chained audit ledger"]
  AUDIT --> ANCHOR["Signed external anchor"]
  ORC --> OBS["Prometheus · OpenTelemetry"]
  ORC --> NOTIFY["Slack · Linear notifications"]
```

### Trust boundaries

- **Control plane** — FastAPI + CLI + MCP server. Owns state, validation, budgets, and transitions.
- **Execution plane** — one worktree and one hardened container per ticket. No network. No shared mutable state.
- **Repository plane** — GitHub App with least-privilege scopes. Webhooks are HMAC-validated and fail closed.
- **Model plane** — routes are configuration, not code. Credentials live only in environment variables.

### Built with

![React 19](https://img.shields.io/badge/React_19-61DAFB?style=flat-square&logo=react&logoColor=111111)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=flat-square&logo=typescript&logoColor=white)
![Vite](https://img.shields.io/badge/Vite_8-646CFF?style=flat-square&logo=vite&logoColor=white)
![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS_4-06B6D4?style=flat-square&logo=tailwindcss&logoColor=white)
![Motion](https://img.shields.io/badge/Motion-FF4B4B?style=flat-square&logo=framer&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![Python](https://img.shields.io/badge/Python_3.12-3776AB?style=flat-square&logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL_18-336791?style=flat-square&logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?style=flat-square&logo=docker&logoColor=white)
![Kubernetes](https://img.shields.io/badge/Kubernetes-326CE5?style=flat-square&logo=kubernetes&logoColor=white)
![Playwright](https://img.shields.io/badge/Playwright-2EAD33?style=flat-square&logo=playwright&logoColor=white)
![OpenTelemetry](https://img.shields.io/badge/OpenTelemetry-425CC7?style=flat-square&logo=opentelemetry&logoColor=white)

---

## Interface: Obsidian Atelier

The cockpit is designed to make a **human review decision in under two minutes** without hiding evidence. The visual system is obsidian surfaces, warm paper serif display type, copper instrumentation, and an editorial drafting grid.

- **Type:** Newsreader for display; Geist and Geist Mono for interface and evidence.
- **Layout:** three-panel Review Cockpit — spec, diff, evidence; no modal archaeology.
- **Motion:** 150–240ms micro-interactions, animated proof rail, toast feedback, and reduced-motion support.
- **Keyboard:** `J` / `K` moves the inbox selection; `1`–`4` jump between the four primary screens; `⌘K` / `Ctrl+K` opens quick jump.
- **Accessibility:** zero critical or serious axe violations across all five screens; CLS 0; no horizontal overflow at 1440px, 1280px, or 390px.
- **Performance:** 196 KB gzipped JavaScript bundle against a 256 KB budget.

Design blueprints live in [`docs/UI_UX_DESIGN_PLAN.md`](docs/UI_UX_DESIGN_PLAN.md) and [`docs/UI_IMPLEMENTATION_PLAN.md`](docs/UI_IMPLEMENTATION_PLAN.md).

---

## Quick start

### Prerequisites

- Python **3.12** with [`uv`](https://docs.astral.sh/uv/)
- Node **22+** with **pnpm 10.28+**
- Git **2.40+** with worktree support
- Docker Engine with seccomp profile support
- `jq` and `sqlite3`
- Optional: provider API keys and GitHub App credentials. Without them, tests run with the mock provider at zero API cost.

### Run it locally

```sh
git clone https://github.com/crastatelvin/dev-studio-os.git
cd dev-studio-os

cp .env.example .env
# Fill in STUDIO_AUDIT_CHAIN_KEY and STUDIO_HUMAN_TOKEN at minimum.
# See OPERATIONS.md for the full production matrix.

make bootstrap       # install Python and Node dependencies
make check           # lint + strict typing + unit + contract tests
make sandbox-build   # build the hardened --network none image
make dev             # run the FastAPI control plane on :8000
```

In a second terminal, start the Obsidian Atelier cockpit:

```sh
pnpm --filter @studio/web dev
```

Open **http://127.0.0.1:5173**.

The Vite dev server proxies `/api` and `/ws` to `127.0.0.1:8000`.

### Run the proof suite

```sh
make test-tamper                     # adversarial tamper red team
make test-sandbox                    # Docker escape + network-blocked proofs
make test-e2e                        # full ticket pipeline
pnpm --filter @studio/web test:e2e   # Playwright: screens, axe, CLS, overflow, keyboard
pnpm --filter @studio/web check:bundle
```

---

## Environment

| Variable | Purpose | Required |
| --- | --- | --- |
| `STUDIO_DB_URL` | PostgreSQL `postgresql+asyncpg://...` in production; SQLite for local development. | Yes |
| `STUDIO_BLOB_DIR` | Content-addressed storage for evidence, screenshots, and artifacts. | Yes |
| `STUDIO_HUMAN_TOKEN` | Bearer token for the review cockpit and human actions. | Yes |
| `STUDIO_AUDIT_CHAIN_KEY` | Signs the external audit anchor. Startup refuses an unsigned chain. | Yes |
| `STUDIO_HMAC_SECRET` | Fail-closed GitHub webhook validation. | Yes for GitHub |
| `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` | Provider credentials named by [`studio.config.yaml`](studio.config.yaml). | For live models |
| `GITHUB_APP_ID` / `GITHUB_APP_PRIVATE_KEY_PATH` / `GITHUB_WEBHOOK_SECRET` | Least-privilege GitHub App access. | For GitHub writing |
| `STUDIO_OIDC_ISSUER` / `STUDIO_OIDC_AUDIENCE` / `STUDIO_OIDC_JWKS_URL` | OIDC SSO for human identity. | Optional |
| `STUDIO_SLACK_WEBHOOK_URL` / `STUDIO_LINEAR_WEBHOOK_URL` | Human-state notifications. | Optional |

The complete list is in [`.env.example`](.env.example) and [`OPERATIONS.md`](OPERATIONS.md). Secrets are never stored in `studio.config.yaml`; only the names of environment variables are referenced there.

---

## Enterprise controls

- **RBAC + OIDC sessions** — admin, reviewer, and viewer capabilities are enforced by
  the API. OIDC authorization-code login issues HttpOnly session cookies with CSRF
  protection; operator-token local mode remains available.
- **Collaboration** — reviewers can claim and assign tickets, see lightweight
  presence, and leave inline comments without racing each other.
- **Policy studio** — validated, admin-only policy revisions with a reviewed diff,
  L0 locked, and trust promotion limited to non-binding suggestions.
- **Eval campaigns + evidence assistant** — bounded campaigns compare candidate
  profiles; the assistant answers only with citations from the ticket's checks and
  audit rows.
- **Enterprise controls** — bulk moves with per-item reports, saved views,
  notification routing with quiet hours, PWA offline read-only mode, retention
  windows, and redacted evidence export.

### Role capability matrix

| Capability | Viewer | Reviewer | Admin |
| --- | :---: | :---: | :---: |
| Read screens and evidence | yes | yes | yes |
| Create tickets, comment, claim | — | yes | yes |
| Approve, reject, assign, request changes | — | yes | yes |
| Manage own notification routing | — | yes | yes |
| Bulk legal transitions | — | — | yes |
| Policy studio and trust-mode guard | — | — | yes |
| Eval campaigns and promotion approval | — | — | yes |
| Repositories, halt/resume, settings, retention | — | — | yes |

Operator-token mode (`STUDIO_HUMAN_TOKEN`) maps to admin. OIDC identities become admin when their email is in `STUDIO_OIDC_ADMIN_EMAILS`; group memberships in `STUDIO_OIDC_VIEWER_GROUPS` map to viewer, and all other verified identities map to reviewer. Session-authenticated writes require `X-CSRF-Token` matching the `studio_csrf` cookie.

### Enterprise configuration

| Setting | Purpose |
| --- | --- |
| `STUDIO_OIDC_ISSUER`, `STUDIO_OIDC_AUDIENCE`, `STUDIO_OIDC_JWKS_URL` | Token verification |
| `STUDIO_OIDC_AUTHORIZATION_ENDPOINT`, `STUDIO_OIDC_TOKEN_ENDPOINT` | Authorization-code login |
| `STUDIO_OIDC_CLIENT_ID`, `STUDIO_OIDC_CLIENT_SECRET`, `STUDIO_OIDC_REDIRECT_URI` | OIDC client and callback |
| `STUDIO_OIDC_ADMIN_EMAILS`, `STUDIO_OIDC_VIEWER_GROUPS`, `STUDIO_OIDC_EMAIL_DOMAIN` | Role and domain mapping |
| `STUDIO_SESSION_SECRET` | Signs local session cookies when set; otherwise the operator/audit secret is used |
| `STUDIO_RETENTION_AUDIT_DAYS` | Audit retention reporting window (ledger rows remain intact) |
| `STUDIO_RETENTION_BLOB_DAYS`, `STUDIO_RETENTION_EVAL_DAYS` | Unreferenced blob and old eval fixture pruning |
| `STUDIO_ASSISTANT_COST_USD` | Cost recorded per evidence-assistant answer |

### Enterprise behavior specs

- **OIDC flow:** `GET /api/v1/auth/login?next=/t/<id>` redirects to the provider; the callback verifies the ID token and sets HttpOnly `studio_session` plus readable `studio_csrf` cookies. `POST /api/v1/auth/logout` clears both.
- **Claims:** `POST /api/v1/tickets/{id}/claim` is optimistic and returns `409` when another reviewer already owns the claim. `POST /api/v1/tickets/{id}/assign` and presence heartbeats write audit rows.
- **Policy studio:** `PUT /api/v1/policy` accepts validated lane/appetite/trust documents with an `expected_version`; L0 edits are rejected with `422`, and trust promotion must stay `suggest`.
- **Eval campaigns:** `POST /api/v1/evals/campaigns/{id}/run` rejects estimated cost above the campaign cap and returns promotion suggestions only — never auto-promotion.
- **Evidence assistant:** `POST /api/v1/tickets/{id}/assistant` cites checks and audit rows from the ticket; it refuses with `409` when no evidence exists and cannot mutate state or browse files.
- **Bulk actions:** `POST /api/v1/tickets/bulk` checks every item against the state machine and returns `applied`, `skipped`, and per-ticket reasons.
- **Routing rules:** per-operator Slack, Linear, email, and browser rules support quiet hours, digest, enable/disable, and test delivery; delivery records store no credentials.
- **Offline mode:** GET responses are cached; the app shell is cached by the service worker. Offline mutations fail closed with `studio.offline` and the UI shows a read-only reconnect banner.
- **Retention and export:** `GET /api/v1/tickets/{id}/export` returns a redacted packet; `POST /api/v1/admin/retention/run` removes only unreferenced blobs and old eval fixtures, appends a `retention.applied` audit row, and never deletes audit rows.
## Testing & verification

| Gate | What it proves |
| --- | --- |
| `make check` | Ruff, strict mypy, unit tests, API/schema contract tests. |
| `make test-tamper` | Sealed tests cannot be edited, skipped, or replaced without detection. |
| `make test-sandbox` | The sandbox blocks network access and contains escape attempts. |
| `make test-e2e` | A ticket can travel from intake to verified evidence with no network. |
| `pnpm --filter @studio/web test:e2e` | The five screens, keyboard flows, axe accessibility, CLS 0, overflow checks, and the timed review flow. |
| `pnpm --filter @studio/web check:bundle` | Production bundle stays under the 256 KB gzipped budget. |

The CI workflow in [`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs the Python gates, builds the hardened sandbox image, runs the frontend typecheck/build, and runs the Playwright suite. It also proves the fixture repository is red on its sealed acceptance tests before the fix — the bug is real.

---

## Status & honesty

**v1.1.0** is complete across Phases 0–5 plus the premium UI and enterprise upgrade: core invariants, the five-role pod, the review cockpit, GitHub and golden evals, PostgreSQL/pgvector, durable workers, the Helm chart, security audit, and a compressed ten-ticket dogfood run.

The most important proof is what the system **refuses** to do. In the compressed dogfood run, free-tier model routes returned non-JSON or refused output. The pipeline did not patch over it or publish a bad PR: every affected ticket parked in `BLOCKED_HUMAN`, no unverified change merged, and measured spend stayed reconciled. Read the full record in [`DOGFOOD_REPORT.md`](DOGFOOD_REPORT.md) and [`EVAL_BASELINE.md`](EVAL_BASELINE.md).

**Verified for this UI cut**

- Web typecheck: pass
- Production bundle: 214 KB gzipped (limit 256 KB)
- Playwright: 62/62 passing
- Contract and unit backends: 66 contract, 282 unit passing
- Tamper/sandbox gates: 29 tamper, 16 sandbox passing
- Five screens: zero critical/serious axe violations
- CLS: 0 on every screen
- Viewports: no horizontal overflow at 1440px, 1280px, or 390px

---

## Production shape

- **Helm chart** in [`charts/dev-studio-os`](charts/dev-studio-os) with API, worker, LiteLLM proxy, and default-deny NetworkPolicy.
- **PostgreSQL 18 + pgvector** for production; SQLite parity for local development.
- **Durable worker** with lease expiry and crash-safe resume.
- **Pluggable sandbox drivers**: Docker, gVisor `runsc`, and Firecracker microVM restore.
- **Observability**: Prometheus metrics at `/observability/metrics`, alert rules in [`observability/prometheus/alerts.yml`](observability/prometheus/alerts.yml), and an OpenTelemetry collector config.
- **Supply chain**: CycloneDX SBOM, Trivy result, Gitleaks report, and DR restore verification in [`security/`](security) and [`scripts/`](scripts).

Security artifacts and incident guidance live in [`SECURITY.md`](SECURITY.md) and [`OPERATIONS.md`](OPERATIONS.md).

---

## Repository map

```text
apps/
  api/                  FastAPI control plane, CLI, MCP server, OpenAPI
  web/                  React 19 review cockpit · Obsidian Atelier
packages/
  core/                 invariants, enums, state machine, config
  db/                   SQLAlchemy models, Alembic migrations
  repo_index/           PostgreSQL/pgvector symbol index
  workspace/            isolated worktrees and workspace lifecycle
  integrity/            SHA-256 seals, tamper detection, audit chain
  employees/            five-role pod contracts and prompts
  routing/              cross-family model router
  orchestrator/         pipeline, queue, budgets, notifications
  evals/                golden-ticket eval harness and Pareto frontier
sandboxes/
  dev-exec/             hardened Dockerfile and seccomp profile
charts/                 Helm chart with NetworkPolicy defaults
observability/          OpenTelemetry collector and Prometheus rules
security/               SBOM, Trivy, Gitleaks evidence
docs/                   design, decisions, plans, handoff, UI blueprints
tests/                  unit, contract, tamper_redteam, e2e, fixtures
```

---

## Documentation

| Document | What it covers |
| --- | --- |
| [`docs/DECISIONS.md`](docs/DECISIONS.md) | Normative resolutions for every ambiguity in the source specs. |
| [`docs/DEV_STUDIO_PLAN.md`](docs/DEV_STUDIO_PLAN.md) | The 64-task delivery playbook. |
| [`docs/DEV_STUDIO_CHECKLIST.md`](docs/DEV_STUDIO_CHECKLIST.md) | Master tracker and phase sign-off ledger. |
| [`docs/DEV_STUDIO_HANDOFF.md`](docs/DEV_STUDIO_HANDOFF.md) | Deep architecture, research, data model, and threat model. |
| [`docs/UI_UX_DESIGN_PLAN.md`](docs/UI_UX_DESIGN_PLAN.md) | Obsidian Atelier design system and screen blueprints. |
| [`docs/UI_IMPLEMENTATION_PLAN.md`](docs/UI_IMPLEMENTATION_PLAN.md) | Executable UI delivery slices and verification plan. |
| [`OPERATIONS.md`](OPERATIONS.md) | Deployment, database, backups, DR, audit verification, and incident response. |
| [`SECURITY.md`](SECURITY.md) | Security model and private vulnerability reporting. |
| [`DOGFOOD_REPORT.md`](DOGFOOD_REPORT.md) | The honest compressed ten-ticket dogfood record. |
| [`EVAL_BASELINE.md`](EVAL_BASELINE.md) | Real-model evaluation baseline and failure analysis. |
| [`CHANGELOG.md`](CHANGELOG.md) | Release history and noteworthy changes. |

---

## Security

This product exists to make AI-authored code **trustworthy**. Treat ticket bodies, repository files, model responses, and webhook payloads as untrusted input at all times.

- Do not open a public issue for a suspected vulnerability; follow [`SECURITY.md`](SECURITY.md).
- Run `make check`, `make test-tamper`, and `make test-sandbox` before every release.
- Never commit secrets, provider keys, or production data.
- Audit anchors must be preserved alongside database backups. A restore is only complete when the chain verifies.

---

## License

Apache-2.0. See [`LICENSE`](LICENSE).

<div align="center">
  <sub>One human in command. Five AI employees. Every change proven.</sub>
</div>
