"""Smoke tests: the workspace imports and the config invariants hold (D-0.3/D-0.5)."""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]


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
def test_studio_config_lanes_and_wip_cap() -> None:
    cfg = yaml.safe_load((ROOT / "studio.config.yaml").read_text())
    assert cfg["studio"]["wip_review_cap"] == 5
    assert set(cfg["lanes"]) >= {"L0", "L1", "L2", "L3"}
    assert cfg["lanes"]["L0"]["autonomy"] == "spec-and-audit-only"


@pytest.mark.unit
def test_ds03_builder_and_reviewer_use_different_families() -> None:
    cfg = yaml.safe_load((ROOT / "studio.config.yaml").read_text())
    builder = cfg["models"]["builder"]
    reviewer = cfg["models"]["reviewer"]
    assert builder["family"] != reviewer["family"], "DS-03 violation"
    assert builder["alias"] != reviewer["alias"], "D-13: aliases must also differ"


@pytest.mark.unit
def test_ds07_appetite_defaults_are_present_and_non_null() -> None:
    cfg = yaml.safe_load((ROOT / "studio.config.yaml").read_text())
    ap = cfg["appetite_defaults"]
    for key in ("max_cost_usd", "max_attempts", "max_diff_lines", "max_wall_minutes"):
        assert ap.get(key) is not None, f"DS-07: {key} must not be null"
    assert ap["max_attempts"] == 3
    assert ap["max_diff_lines"] == 500


@pytest.mark.unit
def test_sealed_globs_cover_the_test_and_policy_paths() -> None:
    cfg = yaml.safe_load((ROOT / "studio.config.yaml").read_text())
    sealed = set(cfg["sealed_globs"])
    for required in ("tests/acceptance/**", "tests/golden/**", ".github/**"):
        assert required in sealed, f"DS-02: {required} must be sealed"
