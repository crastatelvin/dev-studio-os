# DECISIONS.md — Resolved Ambiguities in the Dev Studio OS Specs

Status: **normative**. Where this file and `DEV_STUDIO_*.md` disagree, this file wins.
Every decision below was a contradiction or a hole found by reading the three source
documents line by line. Each one is expensive to change later, so it is fixed before
`D-1.2` writes the schema.

---

## D-01 — The state machine has **16** states

`DEV_STUDIO_PLAN.md` (`D-2.8`) and `DEV_STUDIO_CHECKLIST.md` say "16-state", but the
`tickets.status` CHECK constraint in `DEV_STUDIO_HANDOFF.md` §8 enumerates only 15
(`BACKLOG, SPECIFYING, AWAITING_SPEC_OK, TEST_AUTHORING, BUILDING, CHECKING, REVIEWING,
SCRIBING, READY_FOR_HUMAN, BLOCKED_HUMAN, BLOCKED_STUCK, BLOCKED_TAMPER, MERGED,
REJECTED, EVAL_REGRESSION`).

**Decision:** sixteen states, exactly:

| # | State | Meaning |
|---|---|---|
| 1 | `INTAKE` | ticket accepted, not yet analysed |
| 2 | `SPEC_DRAFTING` | Architect proposes behaviour + acceptance criteria |
| 3 | `SPEC_REVIEW` | spec awaits the one human approval gate |
| 4 | `SPEC_APPROVED` | spec frozen; behaviour is now contract |
| 5 | `TEST_AUTHORING` | QA_Pre writes acceptance tests against the frozen spec |
| 6 | `TESTS_SEALED` | tests hashed and frozen; Builder may now look |
| 7 | `BUILDING` | Builder edits code in the worktree |
| 8 | `CHECKING` | machine gate: lint, types, unit, **sealed acceptance**, secrets, SAST |
| 9 | `REVIEWING` | cross-family reviewer reads the diff |
| 10 | `HUMAN_REVIEW` | human sees diff + verdict + evidence |
| 11 | `MERGING` | merge in flight; a failure returns to `HUMAN_REVIEW` |
| 12 | `MERGED` | terminal success |
| 13 | `BLOCKED_HUMAN` | needs the human (covers budget, ambiguity, blockers) |
| 14 | `BLOCKED_TAMPER` | sealed tests changed; only a human may re-seal |
| 15 | `REJECTED` | terminal; abandoned |
| 16 | `REVERTED` | terminal; merged then reverted (DS-10) |

Renames chosen so the state name states what is happening, not who is idle:
`BACKLOG→INTAKE`, `SPECIFYING→SPEC_DRAFTING`, `AWAITING_SPEC_OK→SPEC_REVIEW`,
`READY_FOR_HUMAN→HUMAN_REVIEW`, `SCRIBING→` folded into `MERGING`,
`BLOCKED_STUCK→BLOCKED_HUMAN`. `EVAL_REGRESSION` is **not** a ticket state — it is a
`BLOCKED_HUMAN` escalation with `kind='BLOCKER'`, because eval regressions happen at
merge time to a *set* of tickets, not inside one ticket's lifecycle.

`Role.SCRIBE` follows from the same rename, and is deliberately unreachable from the
state machine. The Scribe writes the PR summary while `MERGING` is in flight: a sub-step
inside one state, not a stage a ticket waits in. It stays in `EMPLOYEE_ROLES` because its
calls are billed and audited like any other employee's, but no `TRANSITIONS` edge names
`scribe`, so callers must never expect a `SCRIBING`-style transition to exist.

`BUDGET` is not a state either (D-02).

## D-02 — Budget is an escalation, not a state

The specs use four vocabularies for one condition: `EscalationKind.BUDGET`, `PAUSED_BUDGET`,
"hard BUDGET escalation at 100%", and nothing in `TicketStatus`.

**Decision:** Hitting `max_cost_usd` parks the ticket in **`BLOCKED_HUMAN`** with an
`escalations` row of `kind = 'BUDGET'`. There is no `PAUSED_BUDGET` ticket state. The UI
renders it as a budget escalation; the DB stores one truth.

## D-03 — Two missing transitions are added

The plan and Appendix B both require behaviour the state machine cannot express.

1. **`CHECKING → BLOCKED_HUMAN`** — infra failure that is not the Builder's fault
   (missing offline package, flaky sandbox, disk full). Today such a ticket can only burn
   `attempt_count` until `BLOCKED_STUCK`, which mislabels an environment bug as a code bug.
2. **`BLOCKED_TAMPER → TEST_AUTHORING`** — a **confirmed false-positive** tamper
   (e.g. a formatter rewrote `tests/acceptance/`). Appendix B prescribes "re-seal only via
   `QA_Pre`", which needs this edge. It is gated: requires a `HUMAN` actor in
   `audit_ledger`, and the seal is recomputed rather than reused.

Everything else in §5.3 is unchanged.

## D-04 — `max_diff_lines` is **500** (hard), 250 (soft target)

The specs carry three values: `500` (`DS-07`, DDL default, D-1.5), `400` (§2.2 Shape Up
row), `250` (soft target), and Appendix B suggests shrinking to 250.

**Decision:** hard ceiling `max_diff_lines = 500` per ticket; a soft warning at `250` in
the review cockpit. Appendix B's "shrink to 250" is an operator tuning note, not a schema
change.

## D-05 — `max_wall_minutes` is a real column

`DS-07` requires a non-null appetite for **wall-clock** on every ticket; the DDL has no
such column. **Decision:** add `tickets.max_wall_minutes INTEGER NOT NULL DEFAULT 60`,
enforced by the scheduler's `halt()` path (D-2.9).

## D-06 — Appetite is enforced with one shared attempt counter

`DEV_STUDIO_HANDOFF.md` §5.2 shows reviewer `REQUEST_CHANGES` consuming the same
`attempts < 3` budget as gate failures.

**Decision:** one counter, `attempt_count`, covering *any* send-back to `BUILDING`.
A security nit costs the same budget as a failing test. This is deliberate: it forces
small, correct first attempts, and prevents a reviewer/Builder ping-pong from being
free. `stage_runs` still records per-role attempts for observability.

## D-07 — `error_hash` normalisation (previously undefined)

`DS-07` and `D-1.10` depend on "identical error × 2" detection, but no algorithm was ever
given. **Decision:** hash the **normalised traceback**, not the raw log:

1. Take the last exception block: `ExceptionType: message`.
2. In the message, replace every absolutised path with its basename.
3. Strip volatile tokens: hex ≥ 8 chars, UUIDs, ISO timestamps, durations (`\d+\.\d+s`),
   memory addresses (`0x…`), tmp paths (`/tmp/…`, `/work/…`), and line numbers in
   `File "...", line N`.
4. Replace digit runs ≥ 3 with `N`.
5. Collapse whitespace; `b3`-hash the result → `error_hash`.

Two consecutive equal `error_hash` values ⇒ `BLOCKED_STUCK`. Implemented in
`packages/integrity` (`D-1.10`); tested with the "same failure, different tmp dir" pair.

## D-08 — Sealed tests are executed from a **separate volume**, not the worktree

`:ro` on the worktree copy is not sufficient: the gate runs whatever exists at the sealed
path *after* the Builder committed. **Decision:**

1. At seal time, copy `tests/acceptance/**` + `tests/golden/**` to a per-attempt
   **execution volume**, and record the SHA-256 Merkle root.
2. The gate executes tests **from that volume only**, mounted `:ro`.
3. Before and after each attempt, hash the volume and diff it against the worktree.
   Any divergence is `BLOCKED_TAMPER`, detected **before** execution influences the result.
4. The Builder's worktree copy of sealed paths is also `:ro` mounted.

This closes the "run tampered tests once, get one green attempt" hole.

## D-09 — The audit chain needs an external anchor

`verify_chain()` alone is circular: rows can be deleted wholesale and recomputed from
genesis and the check still passes. `DS-09` is therefore unenforceable as written.
**Decision:** a daily **anchor** — `{seq, row_hash}` signed with
`STUDIO_AUDIT_CHAIN_KEY` — written outside the database (file + Git tag). `studio
verify-audit` validates the DB against the most recent anchor, not against itself.

## D-10 — Cost is an append-only ledger, not a mutable counter

`tickets.cost_spent_usd += …` loses per-call detail and cannot be reconciled when a stream
dies mid-response. **Decision:** add `cost_ledger` (append-only, one row per model call,
with `provider_usage_json` and `stage_run_id`). `tickets.cost_spent_usd` remains a
**derived cache** updated in the same transaction. The Phase 3 per-role breakdown reads
the ledger.

## D-11 — Stage runs carry an idempotency key

A crash mid-`BUILDING` currently risks double-charging tokens and double-applying a patch;
`D-5.3` only fixes this in Phase 5 — by then it is a rewrite. **Decision:**
`stage_runs UNIQUE (ticket_id, role, attempt, input_digest)`, and patches are applied with
`git apply --3way` after a pre-flight clean-tree check. Free `D-5.3`-grade safety now.

## D-12 — `path_locks` overlap is application-level

The table PK `(repo_id, path_glob)` is an exact string, so `src/auth/**` and
`src/auth/**.py` can both be held. **Decision:** the PK stays, but
`acquire_path_locks()` performs **glob-overlap detection in the transaction** (prefix and
suffix wildcard intersection) and rejects on overlap. A DB constraint cannot express this.

## D-13 — `DS-03` is a **configuration** check, and is labelled as such

`Builder.model_family != Reviewer.model_family` is satisfied by relabelling two aliases
that point at the same model. It is a guard against one specific accident, not a
cryptographic proof. **Decision:** keep the check, and additionally require that
`builder.alias != reviewer.alias` and that their `LITELLM_BASE_URL` may differ per family.
Document it as a tripwire, never as "verified cross-family intelligence".

## D-14 — CLI surface must cover the Phase 2 exit gate

`D-2.10` lists only `init-repo, ticket add, run, status, verify-audit, halt` — but the exit
gate requires a ticket to pass `AWAITING_SPEC_OK`, reachable only by human action.
**Decision:** the CLI also ships `studio approve-spec <id>`, `studio review <id>
--merge|--request-changes|--reject`, and `studio inbox answer <id> --option N`. Same
commands back the REST endpoints in `D-3.1`.

## D-15 — Untrusted content renders as inert text

Issue bodies (`D-4.9`), plus log blobs, test output, and diff comments, are all
attacker-controlled under this threat model. **Decision:** the API tags such payloads
`"untrusted": true`, and the web app renders them as plain text — never Markdown, never
HTML. `dangerouslySetInnerHTML` is banned repository-wide by
`scripts/check-innerhtml.sh`.

## D-16 — Ownership of the `<10s` demo target

`D-2.10` requires a full offline ticket in `< 10s`, while `D-1.10` runs semgrep + bandit +
gitleaks per attempt. **Decision:** the target is defined against a **warm** pre-built
sandbox image and the mock LLM provider. A cold image build is explicitly out of scope for
that budget. CI asserts the warm path.

---

## Additional schema deltas (applied in `D-1.2`)

| Table | Change | Reason |
|---|---|---|
| `tickets` | `+ max_wall_minutes INTEGER NOT NULL DEFAULT 60` | D-05 |
| `tickets` | `+ priority INTEGER NOT NULL DEFAULT 0` | `D-3.4` drag-to-prioritize backlog |
| `tickets` | `+ review_started_at`, `+ review_finished_at` | KPI "human review min/PR" (KPI-3) has no home today |
| `tickets` | `+ spec_approved_by`, `+ spec_approved_at` | `AWAITING_SPEC_OK` needs an audit actor |
| `stage_runs` | `+ UNIQUE (ticket_id, role, attempt, input_digest)` | D-11 |
| `cost_ledger` | **new** append-only table | D-10 |
| `audit_anchor` | **new** table + external signed file | D-09 |
| `spec_claims` | **new** table (test ↔ promised behaviour ↔ hunks) | makes `D-3.5` mapping data, not prose |
| `escalations` | `+ precedent_doc_path` | answered escalations must feed back into `AGENTS.md` |

## Explicitly out of scope

Agent-to-agent chat, a bespoke LLM proxy, hand-written SAST/secret scanners, a plugin
system, extra languages, and unattended auto-merge. Each either duplicates a mature tool
or contradicts `DS-01`.
