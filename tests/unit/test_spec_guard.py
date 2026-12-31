"""The spec guard: what the Architect will and will not act on.

These are pure-function tests on purpose -- no database, no provider. The rules being
checked are the ones a reviewer reads the spec against:

* an answer is a spec or a question, and malformed JSON is neither;
* a spec whose ``allowed_paths`` reach into a lane the config marks human-only is
  refused even though it validated;
* a spec that says of itself ``split_required`` cannot be built as one ticket.

The end-to-end version -- that a refusal actually parks the ticket -- lives in
``tests/unit/test_architect.py``, because it needs a session to be true.
"""

from __future__ import annotations

import json

import pytest
from studio_core.config import load_settings
from studio_core.enums import Lane
from studio_employees.schemas import EscalationRequest, SpecContract
from studio_employees.spec_guard import (
    AmbiguousSpecError,
    SpecGuard,
    SpecRefused,
    classify,
    describe_lanes,
    resolve_lane,
)

pytestmark = pytest.mark.unit

SETTINGS = load_settings()


def _spec(**overrides: object) -> dict[str, object]:
    """A minimal valid spec, with named fields replaced per test."""
    payload: dict[str, object] = {
        "goal": "Return 429 when the bucket is empty",
        "requirements": [
            {"id": "R1", "text": "429 on empty bucket", "observable_check": "curl -i"},
        ],
        "allowed_paths": ["packages/core/src/studio_core/ratelimit.py"],
        "test_plan": ["tests/unit/test_ratelimit.py"],
    }
    payload.update(overrides)
    return payload


class TestClassify:
    def test_valid_spec_parses(self) -> None:
        contract = classify(json.dumps(_spec()))
        assert isinstance(contract, SpecContract)
        assert contract.goal == "Return 429 when the bucket is empty"
        assert contract.allowed_paths == ["packages/core/src/studio_core/ratelimit.py"]

    def test_escalation_parses(self) -> None:
        answer = classify(
            json.dumps(
                {
                    "kind": "SPEC_AMBIGUITY",
                    "question": "Per token or per IP?",
                    "options": ["Per token", "Per IP"],
                    "recommendation": "Per token",
                    "recommended_index": 0,
                }
            )
        )
        assert isinstance(answer, EscalationRequest)
        assert answer.recommended_index == 0

    def test_fenced_json_is_accepted(self) -> None:
        """Models add ``` fences despite being told not to; punctuation is not a retry."""
        fenced = "```json\n" + json.dumps(_spec()) + "\n```"
        assert isinstance(classify(fenced), SpecContract)

    def test_prose_is_refused(self) -> None:
        with pytest.raises(SpecRefused) as exc:
            classify("1. Return 429 when the bucket is empty.")
        assert exc.value.reason == "NOT_JSON"

    def test_array_is_not_an_object(self) -> None:
        with pytest.raises(SpecRefused) as exc:
            classify("[]")
        assert exc.value.reason == "NOT_AN_OBJECT"

    def test_spec_missing_requirements_is_refused(self) -> None:
        with pytest.raises(SpecRefused) as exc:
            classify(json.dumps(_spec(requirements=[])))
        assert exc.value.reason == "INVALID_SPEC"

    def test_unknown_field_is_refused(self) -> None:
        """``extra="forbid"`` means an invented field is a hallucination, not a hint."""
        with pytest.raises(SpecRefused) as exc:
            classify(json.dumps(_spec(confidence=0.9)))
        assert exc.value.reason == "INVALID_SPEC"

    def test_sealed_path_in_spec_is_refused(self) -> None:
        """DS-02: a spec that grants the Builder the sealed tests cannot validate."""
        with pytest.raises(SpecRefused) as exc:
            classify(json.dumps(_spec(allowed_paths=["tests/acceptance/test_x.py"])))
        assert exc.value.reason == "INVALID_SPEC"

    def test_escalation_with_one_option_is_refused(self) -> None:
        with pytest.raises(SpecRefused) as exc:
            classify(
                json.dumps(
                    {
                        "question": "Which way?",
                        "options": ["only one"],
                        "recommendation": "only one",
                    }
                )
            )
        assert exc.value.reason == "INVALID_ESCALATION"

    def test_discriminator_prefers_question_over_goal(self) -> None:
        """A payload with both is treated as a spec, and then fails for lacking one."""
        with pytest.raises(SpecRefused) as exc:
            classify(
                json.dumps(
                    {
                        "goal": "",
                        "question": "?",
                        "options": ["a", "b"],
                        "recommendation": "a",
                    }
                )
            )
        assert exc.value.reason == "INVALID_SPEC"


class TestResolveLane:
    @pytest.mark.parametrize(
        ("path", "expected"),
        [
            ("infra/prod/main.tf", Lane.L0),
            ("terraform/modules/db.tf", Lane.L0),
            ("billing/invoice.py", Lane.L0),
            ("packages/core/src/x.py", Lane.L1),
            ("tests/unit/test_x.py", Lane.L2),
            ("docs/DEV_STUDIO_PLAN.md", Lane.L3),
            ("CHANGELOG.md", Lane.L3),
        ],
    )
    def test_configured_lanes(self, path: str, expected: Lane) -> None:
        assert resolve_lane(path, SETTINGS) is expected

    def test_unknown_path_defaults_to_the_working_lane(self) -> None:
        """An unmapped file is treated as ordinary source, not as privileged or as L0."""
        assert resolve_lane("misc/thing.txt", SETTINGS) is Lane.L1

    def test_prod_beats_the_broader_source_glob(self) -> None:
        """``infra/prod/**`` and ``packages/**`` can both match; the stricter one wins."""
        assert resolve_lane("infra/prod/app/main.py", SETTINGS) is Lane.L0


class TestSpecGuard:
    def test_ordinary_spec_passes(self) -> None:
        guard = SpecGuard(SETTINGS)
        spec = SpecContract.model_validate(_spec())
        assert guard.check(spec) is spec

    def test_l0_path_is_refused(self) -> None:
        guard = SpecGuard(SETTINGS)
        spec = SpecContract.model_validate(_spec(allowed_paths=["infra/prod/main.tf"]))
        with pytest.raises(SpecRefused) as exc:
            guard.check(spec)
        assert exc.value.reason == "LANE_REQUIRES_HUMAN"
        assert "L0" in exc.value.detail

    def test_split_required_is_refused(self) -> None:
        guard = SpecGuard(SETTINGS)
        spec = SpecContract.model_validate(_spec(split_required=True))
        with pytest.raises(SpecRefused) as exc:
            guard.check(spec)
        assert exc.value.reason == "SPLIT_REQUIRED"

    def test_critical_needs_more_than_one_test(self) -> None:
        guard = SpecGuard(SETTINGS)
        spec = SpecContract.model_validate(_spec(risk_tier="critical"))
        with pytest.raises(SpecRefused) as exc:
            guard.check(spec)
        assert exc.value.reason == "CRITICAL_NEEDS_TEST_PLAN"

    def test_critical_with_a_real_plan_passes(self) -> None:
        guard = SpecGuard(SETTINGS)
        spec = SpecContract.model_validate(
            _spec(
                risk_tier="critical",
                test_plan=["tests/unit/test_a.py", "tests/unit/test_b.py"],
            )
        )
        assert guard.check(spec) is spec

    def test_bypass_the_config_and_l0_stops_being_privileged(self) -> None:
        """The boundary is data, not a hardcoded path list.

        A guard built from a config that grants full autonomy everywhere must accept a
        path the shipped config refuses -- otherwise this is testing a hardcoded rule
        while appearing to test configuration.
        """
        relaxed = SETTINGS.model_copy(
            update={
                "lanes": {
                    name: rule.model_copy(update={"autonomy": "full"})
                    for name, rule in SETTINGS.lanes.items()
                }
            }
        )
        spec = SpecContract.model_validate(_spec(allowed_paths=["infra/prod/main.tf"]))
        assert SpecGuard(relaxed).check(spec) is spec


class TestAmbiguousSpecError:
    def test_carries_the_request(self) -> None:
        request = EscalationRequest(
            question="Per token or per IP?",
            options=["Per token", "Per IP"],
            recommendation="Per token",
            recommended_index=0,
        )
        exc = AmbiguousSpecError(request)
        assert exc.request is request
        assert exc.reason == "SPEC_AMBIGUITY"
        assert exc.detail == "Per token or per IP?"

    def test_refusal_is_not_a_value_error(self) -> None:
        """A refusal is a decision about a spec, not a malformed argument.

        The Architect catches ``ValueError`` to mean "infrastructure broke, park and
        blame the error". If ``SpecRefused`` subclassed it, a refusal would be recorded
        as an infrastructure fault and the reason would be lost.
        """
        assert not issubclass(SpecRefused, ValueError)


def test_describe_lanes_names_every_configured_lane() -> None:
    rendered = describe_lanes(SETTINGS)
    for name in SETTINGS.lanes:
        assert name in rendered
