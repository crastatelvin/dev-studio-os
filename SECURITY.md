# Security Policy

## Reporting a vulnerability

Do not open a public issue for a suspected vulnerability. Report it privately to the
repository maintainers with a minimal reproduction and affected commit. Do not include
live secrets, tokens, or production data in the report.

## Security model

Dev Studio OS treats every ticket body, repository file, model response and webhook
payload as untrusted input. The ten invariants in `README.md` are enforced in code and
tested by the unit, contract and tamper suites:

- `DS-01` — only a human can own merge and production operations; GitHub credentials are
  scope-checked and the bot cannot push to `main`.
- `DS-02` — acceptance tests are sealed by SHA-256 and cannot be written by the Builder.
- `DS-03` — Builder and Reviewer must run on different model families.
- `DS-04` — sandboxes have no network; the Helm chart carries default-deny
  NetworkPolicy with only LiteLLM egress on port 443.
- `DS-09` — every transition is hash-chained in `audit_log` and externally anchored;
  `studio_app` has insert/select-only access to audit rows.
- Prompt injection from GitHub issue bodies is contained with escaped
  `<issue_body untrusted="true">` fences and schema/path guards.

## Verification

Run the full checks and adversarial suites before a release:

```sh
make check
make test-tamper
make test-sandbox
```

Security artifacts from the latest audit live in `security/` (SBOM, Trivy, Gitleaks).
See `OPERATIONS.md` for backup, restore and incident controls.


## Enterprise authorization

- Capabilities are enforced server-side: viewer sessions are read-only, reviewers
  can decide and route their own notifications, and policy/retention/repository
  administration requires admin capability.
- OIDC login uses signed state, verifies the ID token against JWKS, and issues an
  HttpOnly SameSite=Lax session cookie. Session-authenticated mutations require a
  matching `X-CSRF-Token` header; a missing or mismatched header fails closed.
- Evidence assistant responses are limited to citations from the ticket's checks and
  audit rows; the assistant has no tool for transitions, file writes, or arbitrary
  repository browsing. Each interaction records provenance and cost.
- Redaction utilities scrub API keys, bearer tokens, emails, and common secret
  patterns before export; retention never deletes audit ledger rows.
- Bulk actions and saved views validate every ticket against the state machine; no
  partial update succeeds without a per-item report.
