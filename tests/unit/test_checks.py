"""Check definitions and scanner output parsing.

Parsing matters more than it looks: a scanner that crashes and is read as "0 findings"
silently converts a broken gate into a passing one.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from studio_core.enums import CheckKind
from studio_evals.checks import (
    checkset_for,
    detect_language,
    parse_bandit,
    parse_bandit_json,
    parse_gitleaks,
    parse_semgrep,
    python_checkset,
    typescript_checkset,
)

pytestmark = pytest.mark.unit


def test_python_checkset_covers_every_documented_kind() -> None:
    kinds = set(python_checkset().kinds())
    assert {
        CheckKind.SECRETS,
        CheckKind.LINT,
        CheckKind.TYPECHECK,
        CheckKind.UNIT,
        CheckKind.ACCEPTANCE,
        CheckKind.SAST,
    } <= kinds


def test_secrets_check_runs_first() -> None:
    """Ordering is a cost decision: a leaked key must be caught in a second."""
    specs = python_checkset().specs
    assert specs[0].kind is CheckKind.SECRETS


def test_acceptance_check_is_not_expect_failure_during_the_gate() -> None:
    """At gate time acceptance must pass; expect_failure is for pre-build verification."""
    acc = next(s for s in python_checkset().specs if s.kind is CheckKind.ACCEPTANCE)
    assert acc.expect_failure is False


def test_sast_can_be_disabled() -> None:
    kinds = set(python_checkset(run_sast=False).kinds())
    assert CheckKind.SAST not in kinds


def test_typescript_checkset_uses_the_repo_scripts() -> None:
    specs = typescript_checkset().specs
    names = {s.name for s in specs}
    assert "tsc" in names
    assert "eslint" in names


def test_every_spec_has_a_bounded_timeout() -> None:
    for spec in (*python_checkset().specs, *typescript_checkset().specs):
        assert 0 < spec.timeout_s <= 300


def test_detect_language(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text("[project]\n")
    assert detect_language(tmp_path) == "python"

    ts = tmp_path / "ts"
    ts.mkdir()
    (ts / "package.json").write_text("{}")
    assert detect_language(ts) == "typescript"

    both = tmp_path / "both"
    both.mkdir()
    (both / "pyproject.toml").write_text("")
    (both / "package.json").write_text("{}")
    # Ambiguous repos take the stricter check set.
    assert detect_language(both) == "python"

    assert checkset_for(tmp_path).name == "python"


# --- parsers ------------------------------------------------------------------


def test_gitleaks_parses_a_finding_count() -> None:
    summary = parse_gitleaks("...\nleaks found: 3\n")
    assert summary.findings == 3
    assert summary.parsed


def test_gitleaks_recognises_a_clean_run() -> None:
    summary = parse_gitleaks("no leaks found.")
    assert summary.findings == 0
    assert summary.parsed


def test_gitleaks_marks_unparsable_output() -> None:
    """A crashed scanner must not be indistinguishable from a clean one."""
    summary = parse_gitleaks("Traceback (most recent call last):\nboom")
    assert summary.parsed is False


def test_semgrep_parses_findings() -> None:
    assert parse_semgrep("5 findings in 3 files").findings == 5


def test_semgrep_recognises_no_findings() -> None:
    summary = parse_semgrep("no findings reported")
    assert summary.findings == 0
    assert summary.parsed


def test_bandit_collects_rule_ids() -> None:
    out = "Issue: [B101:assert_used] ...\nIssue: [B105:hardcoded_password] ...\n"
    summary = parse_bandit(out)
    assert summary.findings == 2
    assert summary.rules == ("B101", "B105")


def test_bandit_json_parsing() -> None:
    payload = '{"results": [{"test_id": "B602"}, {"test_id": "B101"}, {"test_id": "B101"}]}'
    summary = parse_bandit_json(payload)
    assert summary.findings == 3
    assert summary.rules == ("B101", "B602")


def test_bandit_json_survives_bad_input() -> None:
    assert parse_bandit_json("not json").parsed is False
