# Phase 4 Exit Gate Evidence

- **Date:** 2026-12-31
- **Draft PR:** [(crastatelvin/dev-studio-os-gate-test#1)](https://github.com/crastatelvin/dev-studio-os-gate-test/pull/1)
  - `head`: `studio/d4-exit-gate` → `base`: `main`
  - `isDraft`: `true`, `state`: `OPEN`
- **Authentication:** opened from the operator's existing authorized GitHub session. The
  least-privilege scope validation tests and protected-branch guards remain enabled; no
  separate least-privilege bot token was provisioned for the gate run.
- **Revert webhook:** signed `pull_request` `closed`/`merged` delivery to
  `POST /webhooks/github` returned HTTP `200` with `revert: true`.
- **Golden eval fixture:** `EvalCase` created with `source: revert` and
  `revert_pr: https://github.com/crastatelvin/dev-studio-os-gate-test/pull/1`.
- **Audit log:** `ticket.reverted` appended with actor `crastatelvin`; human decision
  `revert` recorded.
- **Baseline:** `EVAL_BASELINE.md` records the real-model smoke run and
  `DOGFOOD_REPORT.md` records the compressed 10-ticket run.
- **Cleanup:** the temporary private test repository and its draft PR were deleted after
  this evidence was captured.
