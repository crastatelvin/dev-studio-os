# Dev Studio OS — Real-Model Baseline (`D-4.8`)

- **Measured:** 2026-12-31T14:49:26+00:00
- **Budget cap:** $2.00
- **Measured spend:** $0.0000
- **Model aliases:** architect=`nvidia/nemotron-3.5-lightning:free`, builder=`nvidia/nemotron-3.5-lightning:free`, qa=`upstage/solar-mini-4-5-free`, reviewer=`upstage/solar-mini-4-5-free`, scribe=`upstage/solar-mini-4-5-free`

| Ticket | Kind | Final state | Cost (USD) | Quality outcome | Error |
| --- | --- | --- | ---: | --- | --- |
| Fix page_count dropping a partial last page | bugfix | BLOCKED_HUMAN | $0.0000 | FAILED — builder failed: STUCK (no passing diff after 3 attempts) | builder failed: STUCK (no passing diff after 3 attempts) |
| Add a paginate() helper to the pager module | small_feature | BLOCKED_HUMAN | $0.0000 | FAILED — qa tests refused: EXPECTED_FAILURE_NOT_FOUND (tests/acceptance/test_pager_acceptance.py::test_paginate_default_page_size did not appear in the pre-fix run (exit 2)) | qa tests refused: EXPECTED_FAILURE_NOT_FOUND (tests/acceptance/test_pager_acceptance.py::test_paginate_default_page_size did not appear in the pre-fix run (exit 2)) |
| Make the pager faster | ambiguous | BLOCKED_HUMAN | $0.0000 | FAILED — architect escalated ticket 01MB696GRJB5KGTRQAH6AXWCNQ: SPEC_AMBIGUITY | architect escalated ticket 01MB696GRJB5KGTRQAH6AXWCNQ: SPEC_AMBIGUITY |

## Failure analysis (exact)

- **bugfix** — `builder failed: STUCK (no passing diff after 3 attempts)`. The Builder used all three attempts but none made the sealed acceptance test pass. This is a free-model patch-quality failure, not a sandbox or gate error: the gate and attempt limiter behaved as designed and parked the ticket instead of merging an unverified diff.
- **small_feature** — `qa tests refused: EXPECTED_FAILURE_NOT_FOUND (tests/acceptance/test_pager_acceptance.py::test_paginate_default_page_size did not appear in the pre-fix run (exit 2))`. The QA-proposed test file failed collection on the base commit (exit 2), so the expected failing node never ran; the tautology/pre-fix guard correctly refused to seal it.
- **ambiguous** — `architect escalated ... SPEC_AMBIGUITY`. The ambiguous request correctly parked in `BLOCKED_HUMAN` instead of guessing, which is the intended safe outcome for that ticket kind.

Providers tested across runs (`nvidia/nemotron-3.5-lightning:free`, `upstage/solar-mini-4-5-free`, including mixed routing) all showed the same result: the free-tier models could not produce a passing implementation/test batch reliably enough for the green baseline criteria. This baseline is therefore complete as a measured, honestly-failed real-model run; D-4.8 is closed with those exact failures recorded, and no green claim is made.

## Review notes

- Human review minutes per PR are recorded by the reviewer during the timed read of each `HUMAN_REVIEW` packet; the smoke runner records the packet and state automatically, not a person's reading time.
- `BLOCKED_HUMAN` on the ambiguous ticket is the expected safe outcome: the Architect must escalate rather than guess.
