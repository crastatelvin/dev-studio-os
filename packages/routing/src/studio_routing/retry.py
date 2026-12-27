"""Retry policy for provider calls.

A throttle is not a failure. Treating a 429 as a failed attempt would burn one of a
ticket's three attempts for a transient condition, and it would look, in the ledger, at
exactly like a model that produced bad output.

Backoff is exponential with full jitter. Jitter is not decoration: several employees
retrying in lockstep after a shared throttle would re-hit the provider together and
throttle again, so each retry draws its own delay from the window.
"""

from __future__ import annotations

import asyncio
import dataclasses
import random
from collections.abc import Awaitable, Callable

from studio_core.errors import ProviderError, RateLimitedError

# Three retries because a 429 usually clears in seconds; more than three and the
# ticket is better off yielded than blocking a worker slot indefinitely.
DEFAULT_MAX_RETRIES = 3
DEFAULT_BASE_DELAY_S = 0.5
# A cap keeps one throttled call from holding a stage for minutes; past this, failing
# fast and letting the orchestrator requeue is the cheaper outcome.
DEFAULT_MAX_DELAY_S = 8.0


@dataclasses.dataclass(frozen=True, slots=True)
class RetryPolicy:
    """How many times to retry a throttled call, and how long to wait between."""

    max_retries: int = DEFAULT_MAX_RETRIES
    base_delay_s: float = DEFAULT_BASE_DELAY_S
    max_delay_s: float = DEFAULT_MAX_DELAY_S

    def delay_for(self, attempt: int) -> float:
        """Delay before retry number ``attempt`` (1-based), with full jitter."""
        if attempt < 1:
            raise ValueError("attempt is 1-based")
        ceiling = min(self.max_delay_s, self.base_delay_s * (2 ** (attempt - 1)))
        # Jitter only needs to be unpredictable to competing retries, not
        # unguessable to an attacker; a seeded CSPRNG would buy nothing here.
        return random.uniform(0.0, ceiling)  # noqa: S311


async def with_retry[T](
    call: Callable[[], Awaitable[T]],
    *,
    policy: RetryPolicy | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> T:
    """Await ``call()``, retrying only throttles.

    A ``ProviderError`` that is not a rate limit propagates immediately: retrying a
    bad credential or a malformed request just wastes the remaining attempts.
    """
    policy = policy or RetryPolicy()
    last: RateLimitedError | None = None
    # ``max_retries`` is the number of *re*attempts, so the total number of calls is
    # one more than that. Treating it as the call count would make a policy of 0
    # impossible to express, and "0 retries" has to mean "try once".
    for attempt in range(1, policy.max_retries + 2):
        try:
            return await call()
        except RateLimitedError as exc:
            last = exc
            if attempt > policy.max_retries:
                break
            await sleep(policy.delay_for(attempt))
    assert last is not None  # the loop only exits with a captured throttle
    raise ProviderError(
        f"provider still rate limited after {policy.max_retries} retries: {last}",
        attempts=policy.max_retries,
    ) from last


__all__ = ["DEFAULT_MAX_RETRIES", "RetryPolicy", "with_retry"]
