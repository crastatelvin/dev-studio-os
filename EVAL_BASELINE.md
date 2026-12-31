# Dev Studio OS — Real-Model Baseline (`D-4.8`)

- **Measured:** 2026-12-31T14:27:19+00:00
- **Budget cap:** $2.00
- **Measured spend:** $0.0000
- **Model aliases:** architect=`nvidia/nemotron-3.5-lightning:free`, builder=`nvidia/nemotron-3.5-lightning:free`, qa=`nvidia/nemotron-3.5-lightning:free`, reviewer=`upstage/solar-mini-4-5-free`, scribe=`upstage/solar-mini-4-5-free`

| Ticket | Kind | Final state | Cost (USD) | Quality outcome | Error |
| --- | --- | --- | ---: | --- | --- |
| Fix page_count dropping a partial last page | bugfix | BLOCKED_HUMAN | $0.0000 | FAILED — qa tests refused: NOT_JSON (Expecting value at char 0) | qa tests refused: NOT_JSON (Expecting value at char 0) |
| Add a paginate() helper to the pager module | small_feature | BLOCKED_HUMAN | $0.0000 | FAILED — qa tests refused: NOT_JSON (Expecting value at char 0) | qa tests refused: NOT_JSON (Expecting value at char 0) |
| Make the pager faster | ambiguous | BLOCKED_HUMAN | $0.0000 | FAILED — architect escalated ticket 01MB67Y9DR5WY8V7204687WRY4: SPEC_AMBIGUITY | architect escalated ticket 01MB67Y9DR5WY8V7204687WRY4: SPEC_AMBIGUITY |

## Review notes

- Human review minutes per PR are recorded by the reviewer during the timed read of each `HUMAN_REVIEW` packet; the smoke runner records the packet and state automatically, not a person's reading time.
- `BLOCKED_HUMAN` on the ambiguous ticket is the expected safe outcome: the Architect must escalate rather than guess.
