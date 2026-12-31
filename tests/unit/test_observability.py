"""Observability (D-4.7): the full ticket trace tree and alert rule coverage."""

from __future__ import annotations

from pathlib import Path

import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from studio_core.config import load_settings
from studio_core.enums import CheckKind
from studio_core.tracing import setup_tracing, shutdown_tracing, span
from studio_evals.gate import CheckSpec, Gate, LocalRunner
from studio_routing.mcp_registry import McpRegistry
from studio_routing.router import MockLLMProvider, ModelRouter

pytestmark = pytest.mark.unit


async def test_full_trace_tree_is_nested(tmp_path: Path) -> None:
    exporter = InMemorySpanExporter()
    setup_tracing(exporter=exporter)
    settings = load_settings()
    router = ModelRouter(settings, provider=MockLLMProvider())
    registry = McpRegistry()
    gate = Gate(
        runner=LocalRunner(),
        worktree=tmp_path,
        specs=[CheckSpec(kind=CheckKind.UNIT, name="smoke", command="true")],
    )
    try:
        with (
            span("ticket", {"studio.ticket_id": "ticket-1"}),
            span("stage_run", {"studio.stage": "builder"}),
        ):
            await router.complete("builder", "system prompt", "user prompt")
            registry.invoke("builder", "code.write", path="src/app.py")
            results = await gate.run()
            assert Gate.verdict(results)
    finally:
        shutdown_tracing()

    spans = {s.name: s for s in exporter.get_finished_spans()}
    assert {"ticket", "stage_run", "gen_ai.chat", "mcp.tool", "gate_check"} <= set(spans)
    root = spans["ticket"]
    stage = spans["stage_run"]
    assert root.parent is None
    assert stage.parent is not None
    assert stage.parent.span_id == root.context.span_id
    for child_name in ("gen_ai.chat", "mcp.tool", "gate_check"):
        child = spans[child_name]
        assert child.parent is not None
        assert child.parent.span_id == stage.context.span_id
    assert spans["gen_ai.chat"].attributes["gen_ai.request.model"] == (
        settings.models.builder.model_id
    )
    assert spans["gate_check"].attributes["gate.check_count"] == 1


def test_prometheus_alert_rules_cover_required_signals() -> None:
    text = (Path(__file__).resolve().parents[2] / "observability/prometheus/alerts.yml").read_text()
    for expression in (
        "studio_tamper_attempts_total > 0",
        "studio_audit_chain_valid == 0",
        "studio_egress_dropped_total > 0",
        "studio_budget_utilization_ratio > 0.75",
        "studio_budget_utilization_ratio > 0.90",
        "studio_budget_utilization_ratio >= 1.0",
    ):
        assert expression in text
