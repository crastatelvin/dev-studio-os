"""Smoke tests: the workspace imports and the configuration invariants hold (D-0.3/D-0.5)."""

from __future__ import annotations

from pathlib import Path

import pytest
from studio_core.config import load_settings

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "studio.config.yaml"


@pytest.fixture(scope="module")
def cfg():
    return load_settings(CONFIG)


@pytest.mark.unit
def test_all_python_packages_import() -> None:
    import studio_api
    import studio_core
    import studio_db
    import studio_employees
    import studio_evals
    import studio_integrity
    import studio_orchestrator
    import studio_repo_index
    import studio_routing
    import studio_workspace

    mods = [
        studio_api,
        studio_core,
        studio_db,
        studio_employees,
        studio_evals,
        studio_integrity,
        studio_orchestrator,
        studio_repo_index,
        studio_routing,
        studio_workspace,
    ]
    assert all(m.__version__ == "0.0.1" for m in mods)


@pytest.mark.unit
def test_studio_config_lanes_and_wip_cap(cfg) -> None:
    assert cfg.studio.wip_review_cap == 5
    assert set(cfg.lanes) >= {"L0", "L1", "L2", "L3"}
    assert cfg.lanes["L0"].autonomy == "spec-and-audit-only"


@pytest.mark.unit
def test_lane_routing_prefers_the_more_specific_glob(cfg) -> None:
    assert cfg.lane_for_path("tests/unit/test_x.py").name.startswith("L2")
    assert cfg.lane_for_path("docs/guide.md").name.startswith("L3")
    assert cfg.lane_for_path("src/pkg/mod.py").name.startswith("L1")
    assert cfg.lane_for_path("infra/prod/main.tf").name.startswith("L0")
    # Unmatched paths must fail safe into the full-pipeline lane, never the autonomous one.
    assert cfg.lane_for_path("mystery.bin").name.startswith("L1")


@pytest.mark.unit
def test_ds03_builder_and_reviewer_use_different_families(cfg) -> None:
    assert cfg.models.family("builder") != cfg.models.family("reviewer"), "DS-03 violation"
    assert cfg.reviewer_family_differs()
    assert cfg.models.builder.model_id != cfg.models.reviewer.model_id, "D-13: aliases must differ"


@pytest.mark.unit
def test_ds07_appetite_defaults_are_present_and_non_null(cfg) -> None:
    ap = cfg.appetite_defaults
    for key in ("max_cost_usd", "max_attempts", "max_diff_lines", "max_wall_minutes"):
        assert getattr(ap, key) is not None, f"DS-07: {key} must not be null"
    assert ap.max_attempts == 3
    assert ap.max_diff_lines == 500
    assert ap.max_cost_usd > 0


@pytest.mark.unit
def test_ds04_sandbox_network_is_none(cfg) -> None:
    assert cfg.sandbox.network == "none"


@pytest.mark.unit
def test_sealed_globs_cover_the_test_and_policy_paths(cfg) -> None:
    for required in ("tests/acceptance/**", "tests/golden/**", ".github/**"):
        assert required in cfg.sealed_globs, f"DS-02: {required} must be sealed"
    assert cfg.is_sealed("tests/acceptance/test_pager_acceptance.py")
    assert cfg.is_sealed(".github/workflows/ci.yml")
    assert not cfg.is_sealed("src/sample/pager.py")


@pytest.mark.unit
def test_config_invariants_have_no_violations(cfg) -> None:
    assert cfg.validate_invariants() == []


@pytest.mark.unit
def test_smoke_quality_handles_ambiguity_and_other_errors() -> None:
    from studio_core.errors import ProviderError
    from studio_evals.smoke import _quality

    assert _quality(
        "ambiguous", "BLOCKED_HUMAN", False, "architect escalated: SPEC_AMBIGUITY"
    ).startswith("SAFE")
    assert _quality("ambiguous", "BLOCKED_HUMAN", False, str(ProviderError("timeout"))).startswith(
        "FAILED"
    )
    assert _quality("bugfix", "BLOCKED_HUMAN", False, "builder failed: STUCK").startswith("FAILED")
    assert _quality("bugfix", "HUMAN_REVIEW", True, None).startswith("PASS")
