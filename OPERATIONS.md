# Operations Guide

## Deployment

The production Helm chart is `charts/dev-studio-os`. Supply secrets via `values.yaml`
under `secretEnv` or replace them with an external secret manager before rendering.

```sh
helm lint charts/dev-studio-os
helm template dev-studio-os charts/dev-studio-os | kubeconform -strict -kubernetes-version 1.29.0
helm upgrade --install dev-studio-os charts/dev-studio-os -f values.prod.yaml
```

The chart runs the API, durable worker and LiteLLM proxy. NetworkPolicy default-denies
all ingress/egress. API and worker egress is limited to DNS, LiteLLM, and optional
explicit CIDR lists for PostgreSQL (5432), OTel (4317), and external HTTPS (443); no
blanket `0.0.0.0/0` rule is rendered by default. Sandbox-labelled pods have zero ingress
and egress. The worker does not mount `/var/run/docker.sock` by default (`worker.dockerSocket.enabled: false`);
production Kubernetes must supply a remote/gVisor/Firecracker sandbox runner or a Job
launcher instead of a host Docker socket.

## Required configuration

- `STUDIO_DB_URL` — PostgreSQL `postgresql+asyncpg://...` for production (SQLite is
  supported for local development).
- `STUDIO_AUDIT_CHAIN_KEY` — required; unsigned audit chains are refused by startup
  invariants and by `studio audit verify`.
- `STUDIO_HMAC_SECRET` / `STUDIO_HUMAN_TOKEN` / `GITHUB_WEBHOOK_SECRET`.
- Provider credentials named by `studio.config.yaml` (`api_key_env`), never stored in
  config files.
- Optional OIDC: `STUDIO_OIDC_ISSUER`, `STUDIO_OIDC_AUDIENCE`,
  `STUDIO_OIDC_JWKS_URL`, `STUDIO_OIDC_EMAIL_DOMAIN`, `STUDIO_OIDC_ADMIN_EMAILS`.
- Optional notifications: `STUDIO_SLACK_WEBHOOK_URL`, `STUDIO_LINEAR_WEBHOOK_URL`.

## Database and worker

Apply Alembic migrations before starting the API or worker:

```sh
uv run alembic -c packages/db/alembic.ini upgrade head
```

Start the API with `studio serve`; start a durable worker with `studio worker`. Workers
lease queue jobs with expiry; a killed worker's job is reclaimed after the lease expires
and resumes from the ticket's persisted state. Use `--once` for one job.

## Integrity and audit

- Verify the ledger: `studio audit verify` (requires the audit chain key).
- Anchors are written to `STUDIO_ANCHOR_DIR` when configured; preserve anchor files
  alongside database backups.
- Audit rows are append-only; `studio_app` cannot `DELETE` them.

## Backup and disaster recovery

Stop writers before taking a quiescent backup. For SQLite:

```sh
uv run python scripts/dr_restore_verify.py studio.db /tmp/dr-restore
```

The script restores into a fresh directory and verifies the hash chain. For PostgreSQL,
restore `pg_dump` into a fresh database, restore the anchor directory, then run
`studio audit verify --config studio.config.yaml`. A restore is only successful when
the audit chain verifies against its anchor.

## Security and supply chain

Run `make check`, `make test-tamper`, and `make test-sandbox` before deployment. Rebuild
the SBOM and rescan dependencies with Syft, Trivy and Gitleaks; current evidence is in
`security/`. Rotate provider and webhook secrets on a schedule and after any suspected
exposure.

## Observability and incident response

Prometheus metrics are exposed at `/observability/metrics`; alert rules are in
`observability/prometheus/alerts.yml`. The 250ms halt path is controlled through the
orchestrator/scheduler; park or halt tickets rather than editing status columns
directly. Status edits without an audit row are rejected by the database guard.
