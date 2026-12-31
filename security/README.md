# Security & Supply-Chain Audit (D-5.7)

Measured on 2026-12-31 against the workspace checkout:

- **SBOM:** `syft dir:. -o cyclonedx-json=security/sbom.cdx.json` — CycloneDX 1.7, 211 components.
- **Vulnerabilities:** `trivy fs --scanners vuln --severity CRITICAL --ignore-unfixed .` — 0 CRITICAL findings; report in `trivy-cve.json`.
- **Secrets:** `gitleaks detect --source . --redact` — 111 commits scanned, 0 leaks; report in `gitleaks.json`.
- **DR restore:** `tests/unit/test_dr_restore.py` backs up a database plus signed anchor, restores to a fresh directory, and verifies the audit chain. `scripts/dr_restore_verify.py` performs the same restore for a SQLite backup.
