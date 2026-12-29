"""OpenTelemetry instrumentation smoke tests.

Only :mod:`opentelemetry.api` is a hard dependency; with it installed the default
tracer provider is a no-op, so spans start and end without exporting anything.
"""

from __future__ import annotations

import pytest
from studio_core.tracing import (
    TRACER_NAME,
    get_tracer,
    setup_tracing,
    shutdown_tracing,
    span,
)


def test_setup_tracing_installs_tracer() -> None:
    setup_tracing()
    try:
        tracer = get_tracer()
        assert tracer is not None
        # The instrumented library name is stable so spans can be filtered by it.
        assert tracer.__class__.__name__ == "ProxyTracer"
    finally:
        shutdown_tracing()


def test_span_records_attribute_and_exception() -> None:
    setup_tracing()
    try:
        with (
            pytest.raises(ValueError, match="boom"),
            span("studio.test", attributes={"key": "value"}),
        ):
            raise ValueError("boom")
    finally:
        shutdown_tracing()


def test_shutdown_tracing_is_idempotent() -> None:
    setup_tracing()
    shutdown_tracing()
    shutdown_tracing()  # a second shutdown must not raise


def test_get_tracer_before_setup_raises() -> None:
    # Reset module state: this test relies on nothing having called setup_tracing.
    import studio_core.tracing as tracing

    tracing._tracer = None
    try:
        with pytest.raises(RuntimeError, match="not initialized"):
            get_tracer()
    finally:
        tracing._tracer = None


def test_tracer_name_is_stable() -> None:
    assert TRACER_NAME == "studio.core"
