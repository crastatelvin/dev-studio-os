"""The ticket state machine: the single authority on legal transitions.

Every transition is validated here before the database sees it. The graph is
deliberately small and has no cycles except the bounded retry loops, which are
guarded by the ticket's appetite caps in :mod:`studio_orchestrator`.
"""

from __future__ import annotations

from dataclasses import dataclass

from studio_core.enums import TERMINAL_STATES, TicketState

S = TicketState


class IllegalTransitionError(ValueError):
    """Raised when a transition is not permitted by the state machine."""

    def __init__(self, src: TicketState, dst: TicketState, reason: str = "") -> None:
        self.src = src
        self.dst = dst
        self.reason = reason
        detail = f" (reason: {reason})" if reason else ""
        super().__init__(f"illegal transition {src.value} -> {dst.value}{detail}")


@dataclass(frozen=True, slots=True)
class Transition:
    """A legal edge in the ticket state machine."""

    src: TicketState
    dst: TicketState
    roles: frozenset[str]
    event: str


def _t(src: S, dst: S, *roles: str) -> Transition:
    return Transition(src=src, dst=dst, roles=frozenset(roles), event=f"{src.value}->{dst.value}")


#: Every legal edge. Anything not listed here is rejected.
TRANSITIONS: tuple[Transition, ...] = (
    # intake -> spec
    _t(S.INTAKE, S.SPEC_DRAFTING, "architect", "human"),
    _t(S.SPEC_DRAFTING, S.SPEC_REVIEW, "architect"),
    _t(S.SPEC_DRAFTING, S.BLOCKED_HUMAN, "architect"),
    _t(S.SPEC_REVIEW, S.SPEC_APPROVED, "human"),
    _t(S.SPEC_REVIEW, S.SPEC_DRAFTING, "human"),
    _t(S.SPEC_REVIEW, S.REJECTED, "human"),
    _t(S.SPEC_REVIEW, S.BLOCKED_HUMAN, "architect", "human"),
    # spec approved -> sealed tests
    _t(S.SPEC_APPROVED, S.TEST_AUTHORING, "qa_pre"),
    _t(S.TEST_AUTHORING, S.TESTS_SEALED, "qa_pre"),
    _t(S.TEST_AUTHORING, S.BLOCKED_HUMAN, "qa_pre"),
    _t(S.TEST_AUTHORING, S.REJECTED, "human"),
    # sealed -> build
    _t(S.TESTS_SEALED, S.BUILDING, "builder"),
    _t(S.TESTS_SEALED, S.BLOCKED_HUMAN, "human", "qa_pre"),
    _t(S.BUILDING, S.CHECKING, "builder"),
    _t(S.BUILDING, S.BLOCKED_HUMAN, "builder"),
    _t(S.BUILDING, S.REJECTED, "human"),
    # checking: the bounded retry loop back into BUILDING
    _t(S.CHECKING, S.BUILDING, "system", "builder"),
    _t(S.CHECKING, S.REVIEWING, "system"),
    _t(S.CHECKING, S.BLOCKED_TAMPER, "system", "integrity"),
    _t(S.CHECKING, S.BLOCKED_HUMAN, "system", "builder"),
    _t(S.CHECKING, S.REJECTED, "human"),
    # cross-family review
    _t(S.REVIEWING, S.HUMAN_REVIEW, "reviewer"),
    _t(S.REVIEWING, S.BUILDING, "reviewer"),
    _t(S.REVIEWING, S.BLOCKED_HUMAN, "reviewer"),
    _t(S.REVIEWING, S.REJECTED, "human"),
    # human decision
    _t(S.HUMAN_REVIEW, S.MERGING, "human"),
    _t(S.HUMAN_REVIEW, S.BUILDING, "human"),
    _t(S.HUMAN_REVIEW, S.REJECTED, "human"),
    _t(S.HUMAN_REVIEW, S.BLOCKED_HUMAN, "human"),
    # Merge execution is machine-owned: it either lands the commit or bounces back
    # to the human gate (conflict, failing post-merge check). Without the MERGED edge
    # this terminal state was unreachable and no ticket could ever complete.
    _t(S.MERGING, S.MERGED, "system"),
    _t(S.MERGING, S.HUMAN_REVIEW, "system"),
    # blocked recovery (DECISIONS D-03: re-seal is human-gated)
    _t(S.BLOCKED_HUMAN, S.SPEC_DRAFTING, "human"),
    _t(S.BLOCKED_HUMAN, S.TESTS_SEALED, "human"),
    _t(S.BLOCKED_HUMAN, S.BUILDING, "human"),
    _t(S.BLOCKED_HUMAN, S.REJECTED, "human"),
    _t(S.BLOCKED_TAMPER, S.TEST_AUTHORING, "human"),
    _t(S.BLOCKED_TAMPER, S.REJECTED, "human"),
    # revert path (DS-10)
    _t(S.MERGED, S.REVERTED, "human"),
)

_INDEX: dict[tuple[TicketState, TicketState], Transition] = {(t.src, t.dst): t for t in TRANSITIONS}


def is_legal(src: TicketState, dst: TicketState) -> bool:
    """Return True when ``src -> dst`` is an edge in the machine."""
    return (src, dst) in _INDEX


def edge(src: TicketState, dst: TicketState) -> Transition:
    """Return the transition record, raising :class:`IllegalTransitionError` if absent."""
    try:
        return _INDEX[(src, dst)]
    except KeyError as exc:
        raise IllegalTransitionError(src, dst) from exc


def allow_allowed_roles(src: TicketState, dst: TicketState, role: str) -> Transition:
    """Validate both the edge and that ``role`` may drive it."""
    t = edge(src, dst)
    if role not in t.roles:
        raise IllegalTransitionError(src, dst, f"role {role!r} may not drive this edge")
    return t


def transitions_from(src: TicketState) -> frozenset[TicketState]:
    """All states reachable from ``src`` in one step."""
    return frozenset(t.dst for t in TRANSITIONS if t.src is src)


def next_states(state: TicketState) -> list[str]:
    """Sorted successor state names, for API introspection and UI hints."""
    return sorted(s.value for s in transitions_from(state))


def can_retry(state: TicketState) -> bool:
    """True when the state participates in the bounded retry loop."""
    return state in (TicketState.CHECKING, TicketState.REVIEWING, TicketState.HUMAN_REVIEW)


def is_terminal(state: TicketState) -> bool:
    return state in TERMINAL_STATES


def transition_map() -> dict[str, list[str]]:
    """The full adjacency map keyed by state value, for docs and the dashboard."""
    out: dict[str, list[str]] = {}
    for state in TicketState:
        out[state.value] = next_states(state)
    return out
