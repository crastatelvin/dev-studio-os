"""The Architect employee: prompt assembly, recording, and failure parking.

The provider is a deterministic stub here. What is under test is the recording -- that
a spec stage writes a replayable StageRun, that cost lands in the ledger, that the
ticket moves through the state machine rather than being written directly, and that a
failure parks the ticket instead of leaving it silently stuck.
"""

from __future__ import annotations

import os

import pytest
from sqlalchemy import select
from studio_core.config import load_settings
from studio_core.enums import EscalationStatus, Role, StageOutcome, TicketState
from studio_core.errors import BudgetExceededError, ProviderError, RateLimitedError
from studio_db import (
    AuditLog,
    Blob,
    CostLedger,
    Database,
    Escalation,
    Repository,
    StageRun,
    Ticket,
    sqlite_memory,
)
from studio_db.blobstore import BlobStore
from studio_employees.architect import (
    Architect,
    ArchitectError,
    ArchitectEscalated,
    build_prompt,
    input_digest,
)
from studio_orchestrator.budget import record_call
from studio_orchestrator.tickets import TicketService
from studio_routing.provider import Completion
from studio_routing.retry import RetryPolicy

pytestmark = pytest.mark.unit

# A well-formed answer, in the shape ``architect.j2`` asks for. It is JSON rather than
# prose because D-2.2 makes the schema the contract: an answer that cannot be parsed is
# refused, so a prose fixture here would only be testing the old leniency.
SPEC = """{
  "goal": "Return 429 with Retry-After when the token bucket is empty",
  "requirements": [
    {
      "id": "R1",
      "text": "Requests beyond the refill rate receive 429",
      "observable_check": "curl -i shows 429 once the bucket empties"
    },
    {
      "id": "R2",
      "text": "The 429 carries a numeric Retry-After header",
      "observable_check": "unit test asserts the header is present and numeric"
    }
  ],
  "allowed_paths": ["packages/core/src/studio_core/ratelimit.py"],
  "out_of_scope": ["authentication"],
  "assumptions": ["the bucket is keyed per API token"],
  "risk_lane": "L1",
  "risk_tier": "medium",
  "split_required": false,
  "test_plan": ["tests/unit/test_ratelimit.py::test_429_when_bucket_empty"]
}"""


# A question instead of a spec: the shape that must park the ticket, not guess.
AMBIGUOUS = """{
  "kind": "SPEC_AMBIGUITY",
  "question": "Should the limit be per API token or per client IP?",
  "options": ["Per API token", "Per client IP"],
  "recommendation": "Per API token",
  "recommended_index": 0
}"""


class StubProvider:
    """Returns a canned completion and counts calls, so retries are observable."""

    def __init__(
        self,
        *,
        text: str = SPEC,
        fail_with: Exception | None = None,
        throttle_first: int = 0,
    ) -> None:
        self.calls = 0
        self.text = text
        self.fail_with = fail_with
        self.throttle_first = throttle_first

    async def complete(
        self, *, system: str, user: str, model: object, max_usd: float | None = None
    ) -> Completion:
        self.calls += 1
        if self.calls <= self.throttle_first:
            raise RateLimitedError("429 Too Many Requests")
        if self.fail_with is not None:
            raise self.fail_with
        return Completion(
            text=self.text,
            model_id="stub-model",
            provider="stub",
            input_tokens=1200,
            output_tokens=180,
            usd_cost=0.031,
            latency_ms=42,
            raw={"usage": {"prompt_tokens": 1200, "completion_tokens": 180}},
        )


@pytest.fixture()
async def db() -> Database:
    database = await sqlite_memory()
    yield database
    await database.close()


@pytest.fixture()
async def ticket(db: Database) -> object:
    async with db.session() as sess:
        repo = Repository(name="demo", local_path="/tmp/demo", default_branch="main")
        sess.add(repo)
        await sess.flush()
        service = TicketService(sess)
        created = await service.create(
            repo_id=repo.id,
            title="Add rate limiting to the ingest endpoint",
            body="Return 429 with Retry-After when the token bucket is empty.",
            max_cost_usd=1.0,
        )
        await sess.commit()
        return created.id


def _architect(sess: object, tmp_path: object, provider: object) -> Architect:
    """Build an Architect bound to an open session.

    The session is a parameter rather than created here so a test can hold one
    transaction and assert on uncommitted rows before they are flushed to disk.
    """
    return Architect(
        sess,  # type: ignore[arg-type]
        settings=load_settings(),
        provider=provider,  # type: ignore[arg-type]
        blobs=BlobStore(tmp_path),  # type: ignore[arg-type]
        retry=RetryPolicy(max_retries=2, base_delay_s=0.0),
    )


class TestPromptAssembly:
    def test_includes_title_body_and_repo(self) -> None:
        ticket = type("T", (), {"title": "Fix it", "body": "Make it stop", "id": "t1"})()
        repo = type("R", (), {"name": "demo", "github_full_name": "acme/demo", "repo_map": None})()
        prompt = build_prompt(ticket, repo)  # type: ignore[arg-type]
        assert "acme/demo" in prompt
        assert "Fix it" in prompt
        assert "Make it stop" in prompt

    def test_works_without_a_repository(self) -> None:
        """An unindexed repo must still yield a spec rather than crash the stage."""
        ticket = type("T", (), {"title": "Fix it", "body": "", "id": "t1"})()
        prompt = build_prompt(ticket, None)  # type: ignore[arg-type]
        assert "unknown repository" in prompt

    def test_digest_changes_with_model(self) -> None:
        """Same prompt, different model is a different attempt, not a retry (D-11)."""
        ticket = type("T", (), {"id": "t1"})()
        a = input_digest(ticket, "sys", "user", "model-a")  # type: ignore[arg-type]
        b = input_digest(ticket, "sys", "user", "model-b")  # type: ignore[arg-type]
        assert a != b


class TestHappyPath:
    async def test_run_records_stage_run_and_advances(
        self, db: Database, ticket: str, tmp_path: object
    ) -> None:
        provider = StubProvider()
        async with db.session() as sess:
            result = await _architect(sess, tmp_path, provider).run(ticket)
            await sess.commit()
            assert result.spec == SPEC
            assert result.completion.input_tokens == 1200

        async with db.session() as sess:
            row = (await sess.execute(select(StageRun))).scalars().one()
            assert row.role == Role.ARCHITECT.value
            assert row.attempt == 1
            assert row.outcome == StageOutcome.OK.value
            assert row.state_to == TicketState.SPEC_REVIEW.value
            assert row.input_tokens == 1200
            assert row.output_tokens == 180
            assert float(row.usd_cost) == pytest.approx(0.031)

            state = await TicketService(sess).get(ticket)
            assert state.status == TicketState.SPEC_REVIEW.value

    async def test_cost_lands_in_the_ledger(
        self, db: Database, ticket: str, tmp_path: object
    ) -> None:
        async with db.session() as sess:
            await _architect(sess, tmp_path, StubProvider()).run(ticket)
            await sess.commit()

        async with db.session() as sess:
            ledger = (await sess.execute(select(CostLedger))).scalars().one()
            assert ledger.role == Role.ARCHITECT.value
            assert ledger.provider == "stub"
            assert float(ledger.usd_cost) == pytest.approx(0.031)
            assert ledger.stage_run_id is not None
            t = await TicketService(sess).get(ticket)
            assert float(t.cost_spent_usd) == pytest.approx(0.031)

    async def test_prompt_and_response_are_replayable(
        self, db: Database, ticket: str, tmp_path: object
    ) -> None:
        """The recorded hashes must resolve to the actual text, not just look like hashes."""
        store = BlobStore(tmp_path)  # type: ignore[arg-type]
        async with db.session() as sess:
            architect = Architect(
                sess,
                settings=load_settings(),
                provider=StubProvider(),
                blobs=store,
            )
            result = await architect.run(ticket)
            await sess.flush()
            prompt_text = await store.get_text(sess, result.prompt_blob)
            response_text = await store.get_text(sess, result.response_blob)
            assert "Add rate limiting" in prompt_text
            assert response_text == SPEC

    async def test_second_run_gets_a_higher_attempt(
        self, db: Database, ticket: str, tmp_path: object
    ) -> None:
        """Attempt numbers are derived from rows so a replay cannot overwrite history."""
        async with db.session() as sess:
            service = TicketService(sess)
            await _architect(sess, tmp_path, StubProvider()).run(ticket)
            await sess.commit()
            await service.transition(
                ticket,
                TicketState.SPEC_DRAFTING,
                actor=Role.HUMAN.value,
                reason="needs changes",
            )
            await sess.commit()

        async with db.session() as sess:
            await _architect(sess, tmp_path, StubProvider()).run(ticket)
            await sess.commit()

        async with db.session() as sess:
            rows = (await sess.execute(select(StageRun).order_by(StageRun.attempt))).scalars().all()
            assert [r.attempt for r in rows] == [1, 2]


class TestFailure:
    async def test_provider_failure_parks_the_ticket(
        self, db: Database, ticket: str, tmp_path: object
    ) -> None:
        """A ticket that fails must be visibly blocked, not silently untouched."""
        provider = StubProvider(fail_with=ProviderError("model retired (410 Gone)"))
        async with db.session() as sess:
            with pytest.raises(ArchitectError):
                await _architect(sess, tmp_path, provider).run(ticket)
            await sess.flush()

        async with db.session() as sess:
            t = await TicketService(sess).get(ticket)
            assert t.status == TicketState.BLOCKED_HUMAN.value
            row = (await sess.execute(select(StageRun))).scalars().one()
            assert row.outcome == StageOutcome.BLOCKED.value
            assert row.error_hash is not None
            assert "410" in (row.error_text or "")

    async def test_throttle_is_retried_before_failing(
        self, db: Database, ticket: str, tmp_path: object
    ) -> None:
        provider = StubProvider(throttle_first=2)
        async with db.session() as sess:
            result = await _architect(sess, tmp_path, provider).run(ticket)
            await sess.commit()
            assert result.spec == SPEC
            assert provider.calls == 3

    async def test_budget_exhaustion_spends_nothing(
        self, db: Database, ticket: str, tmp_path: object
    ) -> None:
        """Refusal is pre-flight, so the provider is never called at all.

        Spend is recorded through the ledger, not the ticket cache: the cache is
        derived and a test that only moves the cache would assert against a number
        the pre-flight deliberately ignores.
        """
        async with db.session() as sess:
            t = await TicketService(sess).get(ticket)
            await record_call(
                sess,
                ticket=t,
                stage_run_id=None,
                role=Role.HUMAN.value,
                provider="stub",
                model_id="stub-model",
                input_tokens=1,
                output_tokens=1,
                usd_cost=1.0,
            )
            await sess.commit()

        provider = StubProvider()
        async with db.session() as sess:
            with pytest.raises(BudgetExceededError):
                await _architect(sess, tmp_path, provider).run(ticket)
            assert provider.calls == 0

        async with db.session() as sess:
            assert (await sess.execute(select(StageRun))).scalars().all() == []


class TestRefusal:
    """D-2.2 -- the verify condition: a vague ticket blocks, it does not guess."""

    async def test_ambiguous_ticket_parks_without_a_spec(
        self, db: Database, ticket: str, tmp_path: object
    ) -> None:
        """The whole point of the stage: a question stops the ticket, a guess does not.

        A spec invented to fill this gap would be indistinguishable from one produced
        from knowledge, so what is asserted here is the absence of a spec -- the ticket
        is parked and the human has the question in front of them.
        """
        async with db.session() as sess:
            with pytest.raises(ArchitectEscalated) as exc:
                await _architect(sess, tmp_path, StubProvider(text=AMBIGUOUS)).run(ticket)
            await sess.flush()
            assert exc.value.request.question.startswith("Should the limit be")

        async with db.session() as sess:
            t = await TicketService(sess).get(ticket)
            assert t.status == TicketState.BLOCKED_HUMAN.value
            assert t.blocked_reason is not None
            assert t.last_error_hash is not None

            # The stage run says escalated, not failed: a human reading history should
            # be able to tell "asked" from "broke".
            row = (await sess.execute(select(StageRun))).scalars().one()
            assert row.outcome == StageOutcome.ESCALATE.value
            assert row.state_to is None, "an escalated run must not claim it reached review"

            escalation = (await sess.execute(select(Escalation))).scalars().one()
            assert escalation.kind == "SPEC_AMBIGUITY"
            assert escalation.status == EscalationStatus.OPEN.value
            assert [o["text"] for o in escalation.options] == ["Per API token", "Per client IP"]
            assert escalation.context["recommended_index"] == 0

    async def test_refusal_still_charges_the_ledger(
        self, db: Database, ticket: str, tmp_path: object
    ) -> None:
        """The call happened, so the spend is real -- an uncharged refusal misreports cost."""
        async with db.session() as sess:
            with pytest.raises(ArchitectEscalated):
                await _architect(sess, tmp_path, StubProvider(text=AMBIGUOUS)).run(ticket)
            await sess.commit()

        async with db.session() as sess:
            ledger = (await sess.execute(select(CostLedger))).scalars().one()
            assert float(ledger.usd_cost) == pytest.approx(0.031)
            t = await TicketService(sess).get(ticket)
            assert float(t.cost_spent_usd) == pytest.approx(0.031)

    async def test_malformed_answer_is_refused_not_parked_as_ambiguity(
        self, db: Database, ticket: str, tmp_path: object
    ) -> None:
        """Prose is a broken answer, not a question: it gets a reason, not an apology."""
        async with db.session() as sess:
            with pytest.raises(ArchitectError) as exc:
                await _architect(
                    sess, tmp_path, StubProvider(text="I will add rate limiting.")
                ).run(ticket)
            assert not isinstance(exc.value, ArchitectEscalated)

        async with db.session() as sess:
            row = (await sess.execute(select(StageRun))).scalars().one()
            assert row.outcome == StageOutcome.ESCALATE.value
            assert "NOT_JSON" in (row.error_text or "")
            # Still answerable: the reason is escalated as a BLOCKER so the ticket has a
            # queue entry rather than only a log line.
            escalation = (await sess.execute(select(Escalation))).scalars().one()
            assert escalation.kind == "BLOCKER"

    async def test_l0_path_in_spec_is_refused(
        self, db: Database, ticket: str, tmp_path: object
    ) -> None:
        """A schema-valid spec that reaches into prod is still refused (DS-01)."""
        prod_spec = SPEC.replace("packages/core/src/studio_core/ratelimit.py", "infra/prod/main.tf")
        async with db.session() as sess:
            with pytest.raises(ArchitectError):
                await _architect(sess, tmp_path, StubProvider(text=prod_spec)).run(ticket)

        async with db.session() as sess:
            row = (await sess.execute(select(StageRun))).scalars().one()
            assert "LANE_REQUIRES_HUMAN" in (row.error_text or "")
            escalation = (await sess.execute(select(Escalation))).scalars().one()
            assert escalation.context["reason"] == "LANE_REQUIRES_HUMAN"

    async def test_repeated_refusal_keeps_one_open_escalation(
        self, db: Database, ticket: str, tmp_path: object
    ) -> None:
        """A retried stage must not stack identical questions for the human to triage."""
        async with db.session() as sess:
            with pytest.raises(ArchitectEscalated):
                await _architect(sess, tmp_path, StubProvider(text=AMBIGUOUS)).run(ticket)
            await sess.commit()

        async with db.session() as sess:
            # A human bounce sends the ticket back to drafting, as SPEC_REVIEW ->
            # SPEC_DRAFTING allows; the second refusal must not open a second question.
            await TicketService(sess).transition(
                ticket,
                TicketState.SPEC_DRAFTING,
                actor=Role.HUMAN.value,
                reason="answered, please redraft",
            )
            await sess.commit()

        async with db.session() as sess:
            with pytest.raises(ArchitectEscalated):
                await _architect(sess, tmp_path, StubProvider(text=AMBIGUOUS)).run(ticket)
            await sess.flush()

        async with db.session() as sess:
            open_rows = (
                (
                    await sess.execute(
                        select(Escalation).where(Escalation.status == EscalationStatus.OPEN.value)
                    )
                )
                .scalars()
                .all()
            )
            assert len(open_rows) == 1


class TestBlobStore:
    def test_write_is_content_addressed_and_deduplicated(self, tmp_path: object) -> None:
        store = BlobStore(tmp_path)  # type: ignore[arg-type]
        first = store.put_bytes(b"hello")
        second = store.put_bytes(b"hello")
        assert first == second
        assert store.read_bytes(first) == b"hello"

    def test_no_partial_file_at_final_address(self, tmp_path: object) -> None:
        """The rename means readers never see a half-written blob."""
        store = BlobStore(tmp_path)  # type: ignore[arg-type]
        digest = store.put_bytes(b"atomic")
        path = store.key_for(digest)
        import pathlib

        assert not list(pathlib.Path(path).parent.glob("*.tmp"))

    async def test_text_round_trip_via_metadata_row(self, db: Database, tmp_path: object) -> None:
        store = BlobStore(tmp_path)  # type: ignore[arg-type]
        async with db.session() as sess:
            digest = await store.put_text(sess, "untrusted model output")
            await sess.commit()
            assert await store.get_text(sess, digest) == "untrusted model output"

        async with db.session() as sess:
            blob = (await sess.execute(select(Blob))).scalars().one()
            assert blob.untrusted is True, "model text must be flagged untrusted for the UI"
            assert blob.ref_count == 1

    async def test_reference_count_increments(self, db: Database, tmp_path: object) -> None:
        store = BlobStore(tmp_path)  # type: ignore[arg-type]
        async with db.session() as sess:
            await store.put_text(sess, "shared prompt")
            await store.put_text(sess, "shared prompt")
            await sess.flush()
            blob = (await sess.execute(select(Blob))).scalars().one()
            assert blob.ref_count == 2
            await sess.rollback()

    async def test_missing_metadata_row_is_refused(self, db: Database, tmp_path: object) -> None:
        """A file with no row is an inconsistency, not content to serve."""
        store = BlobStore(tmp_path)  # type: ignore[arg-type]
        digest = store.put_bytes(b"orphan")
        async with db.session() as sess:
            with pytest.raises(KeyError):
                await store.get_text(sess, digest)


class TestAuditIntegration:
    async def test_transitions_are_audited(
        self, db: Database, ticket: str, tmp_path: object
    ) -> None:
        async with db.session() as sess:
            await _architect(sess, tmp_path, StubProvider()).run(ticket)
            await sess.commit()

        async with db.session() as sess:
            rows = (await sess.execute(select(AuditLog).order_by(AuditLog.seq))).scalars().all()
            events = [r.event for r in rows]
            assert any("SPEC_DRAFTING" in e for e in events)
            assert any("SPEC_REVIEW" in e for e in events)


@pytest.mark.live
class TestLiveArchitect:
    """The whole path against a real provider: prompt, call, recording, transition.

    Skipped unless ``STUDIO_LIVE=1`` and a credential resolves. The point is that a
    real model produces a real spec and real usage numbers land in the ledger -- a stub
    can prove the plumbing but never that the wire format agrees with a counterparty.
    """

    @pytest.fixture(autouse=True)
    def _require_live(self) -> None:
        if os.environ.get("STUDIO_LIVE") != "1":
            pytest.skip("set STUDIO_LIVE=1 to run live provider calls")

    async def test_architect_produces_a_spec_via_freepi(
        self, db: Database, ticket: str, tmp_path: object
    ) -> None:
        from studio_core.config import ModelSpec
        from studio_core.errors import ProviderError as _PE
        from studio_routing.provider import LiteLLMProvider, resolve_credential

        base = load_settings()
        try:
            resolve_credential(base.providers["freepi"])
        except _PE:
            pytest.skip("no FreePi credential available")

        # Retarget the architect at the verified route for this run only; the committed
        # config keeps its production vendors.
        settings = base.model_copy(
            update={
                "models": base.models.model_copy(
                    update={
                        "architect": ModelSpec(
                            model_id="deepseek-v4.1-flash",
                            provider="freepi",
                            family="deepseek",
                            max_output_tokens=1500,
                            temperature=0.0,
                            # A nominal declared rate, not a claim about FreePi's
                            # invoice: the point of the assertion is that a non-zero
                            # price produces a non-zero recorded cost, which is what
                            # makes the budget guard able to fire.
                            input_usd_per_mtok=0.28,
                            output_usd_per_mtok=0.42,
                        )
                    }
                )
            }
        )

        store = BlobStore(tmp_path)  # type: ignore[arg-type]
        async with db.session() as sess:
            architect = Architect(
                sess,
                settings=settings,
                provider=LiteLLMProvider(settings),
                blobs=store,
                retry=RetryPolicy(max_retries=2, base_delay_s=0.5),
            )
            result = await architect.run(ticket)
            await sess.commit()

        # A spec, not an apology or an empty string.
        assert len(result.spec.strip()) > 120, f"spec too short: {result.spec!r}"
        assert result.completion.input_tokens > 0
        assert result.completion.output_tokens > 0

        # Real spend recorded, and the ticket advanced under the state machine.
        async with db.session() as sess:
            ledger = (await sess.execute(select(CostLedger))).scalars().one()
            assert ledger.input_tokens == result.completion.input_tokens
            # The defect this pins: cost used to record as 0.00 whenever the vendor
            # price table did not know the model, so budgets silently never fired.
            expected = settings.models.architect.cost_for(
                result.completion.input_tokens, result.completion.output_tokens
            )
            assert float(ledger.usd_cost) > 0, "declared pricing must produce real spend"
            # The ledger column is Numeric(10, 6), so compare at its own precision.
            assert float(ledger.usd_cost) == pytest.approx(expected, abs=1e-6)
            row = (await sess.execute(select(StageRun))).scalars().one()
            assert row.provider == "freepi"
            assert row.outcome == StageOutcome.OK.value
            t = await TicketService(sess).get(ticket)
            assert t.status == TicketState.SPEC_REVIEW.value

        print(
            f"\n[live] spec {len(result.spec)} chars, "
            f"{result.completion.input_tokens} in / {result.completion.output_tokens} out, "
            f"${result.completion.usd_cost:.6f}, {result.completion.latency_ms}ms"
        )


SPLIT_SPEC = SPEC.replace(
    '"split_required": false,', '"split_required": false,\n  "estimated_loc": 900,'
)


class TestStackSplit:
    async def test_large_estimate_splits_into_ordered_children(
        self, db: Database, ticket: str, tmp_path: object
    ) -> None:
        provider = StubProvider(text=SPLIT_SPEC)
        async with db.session() as sess:
            result = await _architect(sess, tmp_path, provider).run(ticket)
            await sess.commit()
            assert len(result.spawned_ticket_ids) == 2

        async with db.session() as sess:
            parent = await TicketService(sess).get(ticket)
            assert parent.status == TicketState.BLOCKED_HUMAN.value
            children = list(
                (
                    await sess.execute(
                        select(Ticket)
                        .where(Ticket.parent_ticket_id == ticket)
                        .order_by(Ticket.stack_index)
                    )
                ).scalars()
            )
            assert [c.title.split("(")[-1].rstrip(")") for c in children] == [
                "PR 1/2",
                "PR 2/2",
            ]
            assert children[0].depends_on_ticket_id is None
            assert children[1].depends_on_ticket_id == children[0].id
