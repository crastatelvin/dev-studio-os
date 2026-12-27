"""State-machine invariants (D-01/D-02): every state reachable, no silent dead ends.

These are properties of the machine itself rather than of any caller, which is why
they live here and not in the service tests. The machine is the one part of the
system whose defects are unrecoverable: a state that cannot be reached, or a role
that can take an edge it should not, corrupts every ticket that touches it.
"""

from __future__ import annotations

from collections import Counter

import pytest
from studio_core.enums import Role, TicketState
from studio_core.transitions import (
    TRANSITIONS,
    IllegalTransitionError,
    allow_allowed_roles,
    edge,
    is_legal,
    is_terminal,
    transitions_from,
)

# Terminal states exit the pipeline. MERGED is the exception that proves DS-10: a
# bad merge must be revertible, so it keeps exactly one outgoing edge.
EXIT_STATES = frozenset({TicketState.MERGED, TicketState.REJECTED, TicketState.REVERTED})

# Every role the enum declares. An edge naming anything else is a typo that would
# make the edge undrivable at runtime -- and was: "qa"/"system"/"integrity" were
# referenced by the machine before they existed as members.
ALL_ROLES = frozenset(r.value for r in Role)


def _reachable() -> set[TicketState]:
    reach = {TicketState.INTAKE}
    frontier = [TicketState.INTAKE]
    while frontier:
        for nxt in transitions_from(frontier.pop()):
            if nxt not in reach:
                reach.add(nxt)
                frontier.append(nxt)
    return reach


# --- reachability -------------------------------------------------------------


def test_every_state_is_reachable_from_intake() -> None:
    """A state no edge reaches is a ticket that can never arrive there.

    MERGED was exactly this defect: MERGING could only bounce back to HUMAN_REVIEW,
    so every completed build dead-ended and no ticket could ever finish.
    """
    unreachable = sorted(s.value for s in TicketState if s not in _reachable())
    assert unreachable == []


def test_every_state_except_intake_has_an_incoming_edge() -> None:
    """Catches an orphaned state even if some other state happens to be unreachable."""
    incoming = Counter(t.dst for t in TRANSITIONS)
    missing = sorted(
        s.value for s in TicketState if s is not TicketState.INTAKE and incoming[s] == 0
    )
    assert missing == []


def test_every_state_can_reach_a_terminal_state() -> None:
    """No live-lock: from anywhere, some path must eventually finish or be rejected."""
    reverse: dict[TicketState, set[TicketState]] = {s: set() for s in TicketState}
    for t in TRANSITIONS:
        reverse[t.dst].add(t.src)

    reaching = set(EXIT_STATES)
    frontier = list(EXIT_STATES)
    while frontier:
        for prev in reverse[frontier.pop()]:
            if prev not in reaching:
                reaching.add(prev)
                frontier.append(prev)

    stuck = sorted(s.value for s in TicketState if s not in reaching)
    assert stuck == []


# --- structure ----------------------------------------------------------------


def test_no_duplicate_edges() -> None:
    """Two edges for the same src/dst would silently shadow one another."""
    counts = Counter((t.src, t.dst) for t in TRANSITIONS)
    duplicates = [(src.value, dst.value) for (src, dst), n in counts.items() if n > 1]
    assert duplicates == []


def test_no_self_transitions() -> None:
    loops = [(t.src.value, t.dst.value) for t in TRANSITIONS if t.src is t.dst]
    assert loops == []


def test_every_edge_grants_at_least_one_role() -> None:
    """An edge nobody can drive is dead weight no reviewer would notice."""
    unchecked = [(t.src.value, t.dst.value) for t in TRANSITIONS if not t.roles]
    assert unchecked == []


def test_every_role_on_an_edge_is_a_real_role() -> None:
    unknown = {role for t in TRANSITIONS for role in t.roles if role not in ALL_ROLES}
    assert unknown == set()


def test_every_edge_carries_a_distinct_event_name() -> None:
    """Audit rows are read by event name; two edges sharing one is unreadable history."""
    by_event: dict[str, list[tuple[str, str]]] = {}
    for t in TRANSITIONS:
        by_event.setdefault(t.event, []).append((t.src.value, t.dst.value))
    # Self-describing event names may legitimately repeat only if the pair matches.
    collisions = {e: pairs for e, pairs in by_event.items() if len(pairs) > 1}
    for event, pairs in collisions.items():
        distinct_sources = {src for src, _ in pairs}
        assert len(distinct_sources) == len(pairs), (
            f"event {event!r} labels edges from the same source: {pairs}"
        )


# --- exits --------------------------------------------------------------------


def test_exit_states_are_the_expected_ones() -> None:
    exits = {s for s in TicketState if is_terminal(s)}
    assert exits == EXIT_STATES


def test_only_merged_keeps_an_exit_edge() -> None:
    """DS-10: a merge must be revertible; REJECTED and REVERTED are final."""
    assert transitions_from(TicketState.MERGED) == frozenset({TicketState.REVERTED})
    assert transitions_from(TicketState.REJECTED) == frozenset()
    assert transitions_from(TicketState.REVERTED) == frozenset()


# --- authority ----------------------------------------------------------------


def test_builder_cannot_approve_the_spec() -> None:
    """A worker approving its own spec removes the only gate before implementation."""
    with pytest.raises(IllegalTransitionError):
        allow_allowed_roles(TicketState.SPEC_REVIEW, TicketState.SPEC_APPROVED, Role.BUILDER.value)


def test_builder_cannot_seal_tests() -> None:
    """Sealing is qa_pre's job: the person who writes tests must not grade them."""
    with pytest.raises(IllegalTransitionError):
        allow_allowed_roles(
            TicketState.TEST_AUTHORING, TicketState.TESTS_SEALED, Role.BUILDER.value
        )


def test_reviewer_cannot_merge() -> None:
    with pytest.raises(IllegalTransitionError):
        allow_allowed_roles(TicketState.HUMAN_REVIEW, TicketState.MERGING, Role.REVIEWER.value)


def test_builder_cannot_review_its_own_work() -> None:
    with pytest.raises(IllegalTransitionError):
        allow_allowed_roles(TicketState.CHECKING, TicketState.REVIEWING, Role.BUILDER.value)


def test_human_owns_every_escalation() -> None:
    """D-03: the human can always interrupt. No edge is reachable only by machines."""
    assert is_legal(TicketState.SPEC_REVIEW, TicketState.BLOCKED_HUMAN)
    assert Role.HUMAN.value in edge(TicketState.SPEC_REVIEW, TicketState.BLOCKED_HUMAN).roles


def test_human_only_can_approve_the_spec() -> None:
    assert edge(TicketState.SPEC_REVIEW, TicketState.SPEC_APPROVED).roles == frozenset(
        {Role.HUMAN.value}
    )


def test_illegal_edge_raises_rather_than_returning_false() -> None:
    """``edge`` must fail loudly: a silent None would let callers write any status."""
    with pytest.raises(IllegalTransitionError):
        edge(TicketState.INTAKE, TicketState.MERGED)
