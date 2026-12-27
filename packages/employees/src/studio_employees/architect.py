"""The Architect: turns a ticket into a specification.

Its job is narrow on purpose -- read the ticket, ask one model for a spec, record what
happened, and hand the ticket to a human. It does not approve its own spec, because
``SPEC_REVIEW -> SPEC_APPROVED`` is a human edge by design (D-01).

What makes this an *employee* rather than a function call is the recording. Every run
writes a ``StageRun`` with an ``input_digest`` over exactly what was sent, both texts
into the blob store, and the real token counts and cost into the ledger. A run that
cannot be replayed is not evidence, and a run whose cost was estimated is not an
account.

Failure is recorded, not raised away. A ticket that hits a dead model or an exhausted
budget moves to ``BLOCKED_HUMAN`` with the error attached, because a ticket that
silently stops moving is indistinguishable from one nobody picked up.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from studio_core.config import Settings
from studio_core.enums import Role, StageOutcome, TicketState
from studio_core.errors import ProviderError
from studio_core.hashing import blob_sha256, canonical_json, error_hash
from studio_db.blobstore import BlobStore
from studio_db.models import Repository, StageRun, Ticket
from studio_orchestrator.budget import record_call, require_headroom
from studio_orchestrator.tickets import TicketService
from studio_routing.provider import Completion, Provider
from studio_routing.retry import RetryPolicy, with_retry

SYSTEM_PROMPT = """\
You are the Architect in a software delivery team. Write a specification for the \
requested change, to be implemented by another engineer without further questions.

Rules:
- State the goal, then the concrete behavioural requirements, numbered.
- For each requirement, name an observable check that proves it -- a test, a \
command, or an API response. A requirement with no observable check is not a spec.
- Call out what must NOT change: files, interfaces, or behaviours outside the scope.
- Flag assumptions you had to make rather than inventing facts.
- No preamble, no closing summary, no praise. Output the specification only.
"""


@dataclass(frozen=True, slots=True)
class DraftResult:
    """What an Architect run produced."""

    ticket_id: str
    stage_run_id: str
    spec: str
    completion: Completion
    input_digest: str
    prompt_blob: str
    response_blob: str


class ArchitectError(ProviderError):
    """The Architect could not produce a usable specification."""

    code = "studio.employee.architect"


def build_prompt(ticket: Ticket, repo: Repository | None) -> str:
    """Assemble the user turn from the ticket and whatever repo context exists.

    The repository map is optional context, not a dependency: a ticket on an unindexed
    repo must still get a spec, just a less informed one.
    """
    where = f"{repo.github_full_name or repo.name}" if repo else "(unknown repository)"
    parts = [
        f"Repository: {where}",
        f"Ticket: {ticket.title}",
    ]
    if ticket.body:
        parts.append(f"Request detail:\n{ticket.body}")
    if repo is not None and repo.repo_map:
        parts.append(f"Repository map (for orientation only):\n{repo.repo_map}")
    return "\n\n".join(parts)


def input_digest(ticket: Ticket, system: str, user: str, model_id: str) -> str:
    """Content hash of everything that determines the output (D-11).

    Includes the model id because the same prompt sent to a different model is a
    different attempt, not a retry of the same one.
    """
    return blob_sha256(
        canonical_json(
            {
                "ticket": ticket.id,
                "system": system,
                "user": user,
                "model": model_id,
            }
        )
    )


class Architect:
    """Drives one ticket through spec drafting."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        settings: Settings,
        provider: Provider,
        blobs: BlobStore,
        retry: RetryPolicy | None = None,
        estimated_call_usd: float = 0.05,
    ) -> None:
        self.session = session
        self.settings = settings
        self.provider = provider
        self.blobs = blobs
        self.retry = retry or RetryPolicy()
        self.estimated_call_usd = estimated_call_usd
        self.tickets = TicketService(session)

    async def run(self, ticket_id: str) -> DraftResult:
        """Draft a spec, moving the ticket to ``SPEC_REVIEW``.

        Raises ``BudgetExceededError`` before spending anything, and ``ArchitectError``
        after moving the ticket to ``BLOCKED_HUMAN`` when the call itself fails.
        """
        ticket = await self.tickets.get(ticket_id)
        model = self.settings.models.architect

        # Pre-flight. Refusing here costs nothing; refusing after the call is a report.
        await require_headroom(self.session, ticket, estimated_usd=self.estimated_call_usd)

        repo = await self.session.get(Repository, ticket.repo_id)
        user = build_prompt(ticket, repo)
        digest = input_digest(ticket, SYSTEM_PROMPT, user, model.model_id)
        attempt = await self._next_attempt(ticket.id)

        prompt_blob = await self.blobs.put_text(self.session, f"{SYSTEM_PROMPT}\n\n{user}")

        # Moving to SPEC_DRAFTING before the call is deliberate: if the process dies
        # mid-call the ticket shows work in flight rather than looking untouched.
        if TicketState(ticket.status) is TicketState.INTAKE:
            await self.tickets.transition(
                ticket.id, TicketState.SPEC_DRAFTING, actor=Role.ARCHITECT.value
            )

        try:
            completion = await with_retry(
                lambda: self.provider.complete(system=SYSTEM_PROMPT, user=user, model=model),
                policy=self.retry,
            )
        except ProviderError as exc:
            return await self._fail(ticket, attempt, digest, prompt_blob, exc)

        response_blob = await self.blobs.put_text(self.session, completion.text)

        row = StageRun(
            ticket_id=ticket.id,
            role=Role.ARCHITECT.value,
            attempt=attempt,
            input_digest=digest,
            state_from=TicketState.SPEC_DRAFTING.value,
            state_to=TicketState.SPEC_REVIEW.value,
            outcome=StageOutcome.OK.value,
            model_id=completion.model_id,
            model_family=self.settings.models.family("architect"),
            provider=completion.provider,
            prompt_blob=prompt_blob,
            response_blob=response_blob,
            input_tokens=completion.input_tokens,
            output_tokens=completion.output_tokens,
            usd_cost=completion.usd_cost,
            latency_ms=completion.latency_ms,
        )
        self.session.add(row)
        await self.session.flush()

        # Ledger row and the ticket's derived total are written together, so the
        # recorded spend and the stage that caused it can never be one without the other.
        await record_call(
            self.session,
            ticket=ticket,
            stage_run_id=row.id,
            role=Role.ARCHITECT.value,
            provider=completion.provider,
            model_id=completion.model_id,
            input_tokens=completion.input_tokens,
            output_tokens=completion.output_tokens,
            usd_cost=completion.usd_cost,
            usage={"raw_usage": completion.raw.get("usage")},
        )

        await self.tickets.transition(
            ticket.id,
            TicketState.SPEC_REVIEW,
            actor=Role.ARCHITECT.value,
            model_id=completion.model_id,
            model_family=self.settings.models.family("architect"),
            provider=completion.provider,
        )

        return DraftResult(
            ticket_id=ticket.id,
            stage_run_id=row.id,
            spec=completion.text,
            completion=completion,
            input_digest=digest,
            prompt_blob=prompt_blob,
            response_blob=response_blob,
        )

    async def _next_attempt(self, ticket_id: str) -> int:
        """1-based attempt number for this role on this ticket.

        Derived from the rows rather than a counter on the ticket, so a replayed run
        cannot overwrite the history of the one it replaces.
        """
        count = await self.session.scalar(
            select(func.count())
            .select_from(StageRun)
            .where(
                StageRun.ticket_id == ticket_id,
                StageRun.role == Role.ARCHITECT.value,
            )
        )
        return int(count or 0) + 1

    async def _fail(
        self,
        ticket: Ticket,
        attempt: int,
        digest: str,
        prompt_blob: str,
        exc: ProviderError,
    ) -> DraftResult:
        """Record the failed attempt, park the ticket for a human, then raise.

        The error is stored by hash as well as by text (D-07) so the same dead model
        dedupes across tickets instead of looking like a new problem every time.
        """
        text = str(exc)
        row = StageRun(
            ticket_id=ticket.id,
            role=Role.ARCHITECT.value,
            attempt=attempt,
            input_digest=digest,
            state_from=TicketState.SPEC_DRAFTING.value,
            outcome=StageOutcome.BLOCKED.value,
            model_id=self.settings.models.architect.model_id,
            provider=self.settings.models.architect.provider,
            prompt_blob=prompt_blob,
            error_text=text,
            error_hash=error_hash(text),
        )
        self.session.add(row)
        await self.session.flush()

        if TicketState(ticket.status) is TicketState.SPEC_DRAFTING:
            await self.tickets.transition(
                ticket.id,
                TicketState.BLOCKED_HUMAN,
                actor=Role.ARCHITECT.value,
                reason=text[:500],
            )
        raise ArchitectError(f"architect failed on ticket {ticket.id}: {text}") from exc


__all__ = ["Architect", "ArchitectError", "DraftResult", "build_prompt", "input_digest"]
