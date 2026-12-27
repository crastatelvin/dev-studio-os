"""Budget enforcement and retry behaviour.

The two things worth proving here are the ones whose absence would cost money or hide
a failure: that refusal happens before a call is paid for, and that a throttle is
retried while a real error is not.
"""

from __future__ import annotations

import httpx
import pytest
from studio_core.errors import BudgetExceededError, ProviderError, RateLimitedError
from studio_db import Database, Repository, Ticket, sqlite_memory
from studio_orchestrator.budget import (
    budget_state,
    ledger_total,
    record_call,
    require_headroom,
)
from studio_orchestrator.tickets import TicketService
from studio_routing.retry import RetryPolicy, with_retry


@pytest.fixture()
async def db() -> Database:
    database = await sqlite_memory()
    yield database
    await database.close()


@pytest.fixture()
async def ticket(db: Database) -> Ticket:
    async with db.session() as sess:
        repo = Repository(name="demo", local_path="/tmp/demo", default_branch="main")
        sess.add(repo)
        await sess.flush()
        service = TicketService(sess)
        created = await service.create(repo_id=repo.id, title="Add rate limiting", max_cost_usd=1.0)
        await sess.commit()
        return created


class TestLedger:
    async def test_empty_ledger_reads_as_zero(self, db: Database, ticket: Ticket) -> None:
        """SUM over no rows is NULL; a ticket that has spent nothing must read 0.0."""
        async with db.session() as sess:
            assert await ledger_total(sess, ticket.id) == 0.0

    async def test_recorded_call_appears_in_total(self, db: Database, ticket: Ticket) -> None:
        async with db.session() as sess:
            await record_call(
                sess,
                ticket=ticket,
                stage_run_id=None,
                role="architect",
                provider="freepi",
                model_id="deepseek-v4.1-flash",
                input_tokens=100,
                output_tokens=20,
                usd_cost=0.25,
            )
            await sess.commit()

        async with db.session() as sess:
            assert await ledger_total(sess, ticket.id) == pytest.approx(0.25)

    async def test_ticket_cache_is_rebuilt_from_ledger(self, db: Database, ticket: Ticket) -> None:
        """The cache is derived, so a stale value must be corrected by the next write."""
        async with db.session() as sess:
            row = await record_call(
                sess,
                ticket=ticket,
                stage_run_id=None,
                role=None,
                provider="freepi",
                model_id="m",
                input_tokens=1,
                output_tokens=1,
                usd_cost=0.40,
            )
            assert row.ticket_id == ticket.id
            ticket.cost_spent_usd = 0.0  # simulate a stale cache
            await sess.flush()
            await record_call(
                sess,
                ticket=ticket,
                stage_run_id=None,
                role=None,
                provider="freepi",
                model_id="m",
                input_tokens=1,
                output_tokens=1,
                usd_cost=0.10,
            )
            await sess.flush()
            assert float(ticket.cost_spent_usd) == pytest.approx(0.50)
            await sess.commit()


class TestHeadroom:
    async def test_allows_spend_within_the_limit(self, db: Database, ticket: Ticket) -> None:
        async with db.session() as sess:
            state = await require_headroom(sess, ticket, estimated_usd=0.10)
            assert state.remaining_usd == pytest.approx(1.0)

    async def test_refuses_when_spent_total_reaches_the_limit(
        self, db: Database, ticket: Ticket
    ) -> None:
        """Refusal is pre-flight: the money has not been spent yet."""
        async with db.session() as sess:
            await record_call(
                sess,
                ticket=ticket,
                stage_run_id=None,
                role=None,
                provider="freepi",
                model_id="m",
                input_tokens=1,
                output_tokens=1,
                usd_cost=1.0,
            )
            await sess.flush()
            with pytest.raises(BudgetExceededError) as excinfo:
                await require_headroom(sess, ticket)
            assert excinfo.value.code == "studio.budget"
            await sess.rollback()

    async def test_estimate_counts_against_remaining_headroom(
        self, db: Database, ticket: Ticket
    ) -> None:
        """A call that would cross the limit is refused while a sliver remains."""
        async with db.session() as sess:
            await record_call(
                sess,
                ticket=ticket,
                stage_run_id=None,
                role=None,
                provider="freepi",
                model_id="m",
                input_tokens=1,
                output_tokens=1,
                usd_cost=0.90,
            )
            await sess.flush()
            with pytest.raises(BudgetExceededError):
                await require_headroom(sess, ticket, estimated_usd=0.20)
            # Without the estimate the same ticket still has headroom.
            state = await require_headroom(sess, ticket, estimated_usd=0.05)
            assert state.remaining_usd == pytest.approx(0.10, abs=1e-6)
            await sess.rollback()

    async def test_budget_state_uses_ledger_not_stale_cache(
        self, db: Database, ticket: Ticket
    ) -> None:
        async with db.session() as sess:
            await record_call(
                sess,
                ticket=ticket,
                stage_run_id=None,
                role=None,
                provider="freepi",
                model_id="m",
                input_tokens=1,
                output_tokens=1,
                usd_cost=0.30,
            )
            await sess.flush()
            ticket.cost_spent_usd = 0.0  # a cache that lies
            state = await budget_state(sess, ticket)
            assert state.spent_usd == pytest.approx(0.30)
            await sess.rollback()


class TestRetry:
    async def test_retries_a_throttle_then_succeeds(self) -> None:
        calls = {"n": 0}

        async def call() -> str:
            calls["n"] += 1
            if calls["n"] < 3:
                raise RateLimitedError("429")
            return "ok"

        delays: list[float] = []

        async def fake_sleep(d: float) -> None:
            delays.append(d)

        result = await with_retry(
            call, policy=RetryPolicy(max_retries=3, base_delay_s=1.0), sleep=fake_sleep
        )
        assert result == "ok"
        assert calls["n"] == 3
        assert len(delays) == 2

    async def test_does_not_retry_a_real_error(self) -> None:
        """A bad key is not transient; retrying it only wastes the attempts."""
        calls = {"n": 0}

        async def call() -> str:
            calls["n"] += 1
            raise ProviderError("authentication failed")

        async def fake_sleep(_d: float) -> None:
            raise AssertionError("must not sleep on a non-throttle error")

        with pytest.raises(ProviderError):
            await with_retry(call, sleep=fake_sleep)
        assert calls["n"] == 1

    async def test_gives_up_after_max_retries(self) -> None:
        async def call() -> str:
            raise RateLimitedError("429 again")

        async def fake_sleep(_d: float) -> None:
            return None

        with pytest.raises(ProviderError) as excinfo:
            await with_retry(call, policy=RetryPolicy(max_retries=2), sleep=fake_sleep)
        assert "rate limited after 2 retries" in str(excinfo.value)

    def test_jitter_stays_within_the_window(self) -> None:
        """Backoff must never exceed the cap, and must not be constant."""
        policy = RetryPolicy(base_delay_s=1.0, max_delay_s=4.0)
        samples = [policy.delay_for(attempt) for attempt in range(1, 6) for _ in range(50)]
        assert max(samples) <= 4.0
        assert min(samples) >= 0.0
        # Constant delays would mean the jitter is missing and employees retry in step.
        assert len({round(s, 4) for s in samples}) > 10

    def test_attempt_is_one_based(self) -> None:
        with pytest.raises(ValueError):
            RetryPolicy().delay_for(0)


class TestNoNetworkInOfflineTests:
    async def test_throttled_http_status_maps_to_rate_limit(self) -> None:
        """The classification the retry loop depends on, without calling a provider."""
        from studio_routing.provider import _as_provider_error

        exc = httpx.HTTPStatusError(
            "429 Too Many Requests",
            request=httpx.Request("POST", "https://example.test/v1/chat/completions"),
            response=httpx.Response(429),
        )
        err = _as_provider_error(exc, "https://example.test/v1")
        assert isinstance(err, RateLimitedError)
