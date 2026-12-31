# Dev Studio OS

An autonomous software engineering studio: **one human lead** directing a **5-role pod of AI
employees** (Architect → QA Sealed-Test Author → Builder → Cross-Family Reviewer → Release
Scribe) that turns product tickets into verified, tested, security-reviewed, merge-ready pull
requests inside hermetically sandboxed containers.

The design goal is not "agents that chat". It is to copy what makes elite engineering orgs
work — written specs, isolated branches, independent QA, small diffs — and to structurally
block the failure modes that break coding agents in practice.

## The ten invariants

| # | Invariant | Enforcement |
|---|---|---|
| `DS-01` | Human owns `main` and production | zero AI merge/prod tokens |
| `DS-02` | Sealed acceptance tests | SHA-256 seal, `:ro` mount, separate exec volume |
| `DS-03` | Maker ≠ Checker | Builder and Reviewer must be different model families |
| `DS-04` | Zero network in code sandboxes | `--network none` + seccomp + offline deps |
| `DS-05` | 1 ticket = 1 worktree + container | no shared mutable trees |
| `DS-06` | Machine gate before human review | lint, types, tests, secrets, SAST, tamper |
| `DS-07` | Hard appetite ceilings | `max_cost_usd`, `max_attempts=3`, `max_diff_lines=500`, `max_wall_minutes` |
| `DS-08` | Diff-first editing | `apply_diff` unified patches |
| `DS-09` | Immutable audit ledger | hash chain + externally signed anchor |
| `DS-10` | Revert → eval fixture | reverted PRs become regression cases |

`DS-01` … `DS-10` are never relaxed. `docs/DECISIONS.md` resolves every ambiguity found in
the source specs and is normative.

## Status

Phase 0 (foundation, tooling, sandbox image, fixture repo) — complete.
Phase 1 (core, worktrees, integrity) — complete (`v0.1.0-core-guards`).
Phase 2 (5-employee pod and orchestrator) — complete (`v0.2.0-pod`).
Phase 3 (review cockpit UI and API) — complete (`v0.3.0-cockpit`).
Phase 4 (GitHub, golden evals and DORA) — complete (`v0.4.0-github-evals`).
Phase 5 (Postgres/pgvector, microVM drivers, durable worker, multi-repo OIDC/alerts,
Helm, security audit, compressed 10-ticket dogfood report) — in progress; the signed `v1.0.0`
tag remain pending.
See `docs/DEV_STUDIO_CHECKLIST.md` for the master tracker and `docs/DEV_STUDIO_PLAN.md`
for the 64-task micro-step playbook.

## Quick start

```sh
make bootstrap      # install python + node deps
make check          # lint + typecheck + unit + contract
make sandbox-build  # build the hardened --network none image (needs Docker)
make dev            # run the control plane on :8000
```

Requirements: `git >= 2.40` (worktree), Python 3.12 (`uv`), Node >= 22 (`pnpm`),
Docker Engine with seccomp, `jq`, `sqlite3`.

## Layout

```text
packages/    core, db, repo_index, workspace, integrity, employees, routing, orchestrator, evals, ui
apps/        api (FastAPI + CLI), web (React review cockpit)
sandboxes/   dev-exec Dockerfile + seccomp profile
tests/       unit, contract, tamper_redteam, e2e, fixtures/sample_repo
docs/        source specs + DECISIONS.md
```

## Safety

This is a security product about *trusting* AI-generated code. Do not point it at a
production repository until the Phase 1 tamper suite passes and the audit anchor is wired.
Agent-authored code is never merged without a human decision (`DS-01`).

## License

Apache-2.0. See `LICENSE`.
