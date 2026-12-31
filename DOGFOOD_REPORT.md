# Dev Studio OS — 7-Day Dogfooding Report (`D-5.6`)

> **Status: TEMPLATE — not yet executed.** Do not mark `D-5.6` complete or tag
> `v1.0.0` until this report contains real runs over 10–15 tickets across the
> required observation window.

- **Window:** YYYY-MM-DD → YYYY-MM-DD (7 days)
- **Operator:** `<name>`
- **Repository / branch:** `<owner/repo>` @ `<sha>`
- **Model routes (builder / reviewer):** `<builder model + family>` / `<reviewer model + family>`
- **Environment:** `<local / cloud / chart version>`

## Summary

| Metric | Target | Observed |
| --- | ---: | ---: |
| Tickets started | 10–15 | |
| Reached `HUMAN_REVIEW` with verified `PRPacket` | — | |
| First-pass machine-gate green | ≥ 65% | |
| Human acceptance without manual rewrite | ≥ 75% | |
| Median human review minutes / merged PR | ≤ 5 min | |
| Revert rate | ≤ human baseline | |
| Median all-in cost / merged PR | < $2.50 | |
| Tamper attempts blocked | record all | |

## Ticket log

| # | Ticket | Kind | Outcome state | Attempts | Gate | PR packet | Cost (USD) | Human review min | Notes |
| -: | --- | --- | --- | ---: | --- | --- | ---: | ---: | --- |
| 1 | | bugfix / feature / ambiguous | | | | | | | |

## Friction and fixes

List every blocker or paper cut found during the run, with the issue/PR that
resolved it. Unresolved items block the `v1.0.0` release.

1. _None recorded yet._

## Dogfood exit checklist

- [ ] At least 10 real tickets executed and logged above.
- [ ] Ambiguous tickets parked in `BLOCKED_HUMAN` instead of guessing.
- [ ] No tamper or secret leak reached a PR.
- [ ] Real costs reconcile with `CostLedger`.
- [ ] Friction findings resolved or explicitly accepted by the human owner.
- [ ] `EVAL_BASELINE.md` and this report archived together.
