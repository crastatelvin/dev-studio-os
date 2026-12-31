# Changelog

All notable changes to Dev Studio OS are recorded here. Versions are Git tags; the
project follows semantic versioning from the Phase milestones.

## v1.1.0 — 2027-01-01

### Added
- Role-based capabilities for admin, reviewer, and viewer with server-side enforcement
  and a capability-aware operator menu.
- OIDC authorization-code login, signed HttpOnly session cookies, CSRF-protected
  session writes, logout, and preserved post-login routes.
- Ticket review claims, assignment, and lightweight presence indicators with
  concurrency protection and audit rows.
- Admin-only Policy studio with validated revisions, a locked L0 lane, and
  suggestion-only trust promotion.
- Eval Studio campaigns with budget caps, Pareto comparison, and explicit human
  promotion.
- Evidence assistant that cites only the current ticket's checks and audit rows and
  records provenance and cost.
- Board multi-select bulk moves with legal-move previews and per-item reports, plus
  saved filter views.
- Per-operator notification routing rules with quiet hours, digest flags, test
  delivery, and retry status.
- PWA manifest and service worker, offline read-only shell/cache behavior, and
  reconnect-to-act warnings.
- Retention windows for blobs and eval evidence, redacted evidence export, and
  redaction utilities that preserve the audit ledger.
- Contract and Playwright tests covering the enterprise controls.

### Security
- Viewer sessions cannot mutate; reviewers can decide but cannot edit policy;
  admin-only routes enforce capabilities server-side.
- Session-authenticated mutations require a matching CSRF header; session cookies
  are HttpOnly and SameSite=Lax.
- Evidence export and assistant answers redact secret patterns and never include
  credentials; the assistant has no mutation tools.

## v1.0.0 — 2026-12-31

Release includes the compressed 10-ticket D-5.6 dogfood report (`DOGFOOD_REPORT.md`);
its free-tier model failures and the D-4.8 baseline failure analysis are documented
honestly in `EVAL_BASELINE.md`.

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
