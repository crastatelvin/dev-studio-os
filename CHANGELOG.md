# Changelog

All notable changes to Dev Studio OS are recorded here. Versions are Git tags; the
project follows semantic versioning from the Phase milestones.

## Unreleased — v1.0.0 release candidate

Release preparation is complete in code and documentation; the final signed `v1.0.0`
tag remains gated on human sign-off for D-5.8 and the Phase 5 exit gate; the D-5.6 compressed 10-ticket dogfood report is published in `DOGFOOD_REPORT.md`.

### Added
- Durable leased queue worker (`D-5.3`) with crash-safe ticket resume and `studio worker`.
- PostgreSQL 18 + `pgvector(64)` symbol search and least-privilege `studio_app` /
  `studio_guard` roles (`D-5.1`).
- Pluggable sandbox drivers for Docker, gVisor `runsc` argv and Firecracker microVM
  snapshot restore (`D-5.2`).
- Per-repository budgets, OIDC SSO token verification, and Slack/Linear human-state
  notifications (`D-5.4`).
- Production Helm chart with default-deny NetworkPolicy (`D-5.5`).
- DR restore verification, CycloneDX SBOM, Trivy critical scan and Gitleaks report
  (`D-5.7`).
- Runtime environment bootstrap, hardened container image, audit anchors, tamper
  detector, approval cockpit and operations documentation.

### Security
- Explicit escaped untrusted issue fences (`<issue_body untrusted="true">`), HMAC
  webhook validation with malformed-signature fail-closed handling, and a 18-case
  red-team suite (`D-4.9`).
- Audit chain and anchors remain the source of truth for every ticket transition;
  `studio_app` has no `DELETE` privilege on audit rows.

## v0.4.0-github-evals
- GitHub webhook ingestion with HMAC signatures, idempotent issue tickets and revert
  evaluation candidates (`D-4.2`).
- Least-privilege GitHub token scope validation (`D-4.1`, `D-4.4`).
- Golden eval harness, stacked-PR splitting, visual diff gate and OpenTelemetry /
  Prometheus alerts (`D-4.3`, `D-4.5`–`D-4.7`).
- Capped real-model smoke baseline recorded in `EVAL_BASELINE.md` (`D-4.8`).
- Security red-team audit and hardening (`D-4.9`).

## v0.3.0-cockpit
- Review cockpit React UI and API endpoints for tickets, stages, escalations, team,
  trust, metrics and visual diffs.

## v0.2.0-pod
- Five-employee pod, cross-family router, sealed tests, ticket state machine and offline
  pipeline.

## v0.1.0-core-guards
- Core invariants, worktrees, integrity sealing, audit chain and tamper red-team suite.
