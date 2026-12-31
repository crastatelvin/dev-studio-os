# Dev Studio OS — Real-Model Baseline (`D-4.8`)

> **Status: PENDING — not yet measured.**
>
> This file is replaced by `studio smoke --live` output once real provider credentials
> are configured. No numbers are recorded here until they are actually measured; an
> invented baseline would defeat the purpose of the eval harness.

## How to measure

```sh
export STUDIO_LIVE=1
export ANTHROPIC_API_KEY=...
export OPENAI_API_KEY=...
export STUDIO_AUDIT_CHAIN_KEY="$(uv run python -c 'import secrets; print(secrets.token_urlsafe(32))')"
uv run studio smoke --repo tests/fixtures/sample_repo --out EVAL_BASELINE.md --budget 2.00
```

The runner executes three tickets (bugfix, small feature, ambiguous spec), enforces the
$2.00 hard cap before each ticket, and writes measured spend, final state and quality
outcome per ticket. Review minutes per PR are recorded by a human reviewer during the
timed packet read.
