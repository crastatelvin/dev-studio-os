"""OpenTelemetry instrumentation for Dev Studio OS.

Every tenant-critical operation (ticket transitions, patch applications, seal
verifications) starts a span so an operator can trace a request end to end across the
control plane. Only :mod:`opentelemetry.api` is a hard dependency here: the default
tracer provider is a no-op, so spans start and end without exporting anything unless
the operator installs an SDK (e.g. ``opentelemetry-sdk``) and wires an exporter
through ``OTEL_EXPORTER_OTLP_ENDPOINT``.

``setup_tracing`` must be called once at process startup (the FastAPI lifespan in
``studio_api.app`` does this). ``shutdown_tracing`` flushes exporters on shutdown.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, cast

from opentelemetry import trace
from opentelemetry.util.types import AttributeValue

TRACER_NAME: str = "studio.core"
"""Instrumentation library name used for every span created in this package."""

__all__ = ["TRACER_NAME", "get_tracer", "setup_tracing", "shutdown_tracing", "span"]

_tracer: trace.Tracer | None = None
"""Module-level tracer, set by :func:`setup_tracing`."""


def setup_tracing() -> None:
    """Install the module tracer.

    With only :mod:`opentelemetry.api` installed the default provider is a no-op:
    spans start and end but nothing is exported. An operator who wants real traces
    installs an SDK, configures ``OTEL_EXPORTER_OTLP_ENDPOINT`` (or another exporter),
    and calls :func:`trace.set_tracer_provider` before this function so the custom
    provider is already active.
    """
    global _tracer
    _tracer = trace.get_tracer(TRACER_NAME)


def shutdown_tracing() -> None:
    """Flush all span processors so exported spans reach their backend.

    A no-op when only the API package is installed, since the default provider
    exports nothing. Called from the FastAPI lifespan on shutdown.
    """
    provider = trace.get_tracer_provider()
    shutdown = getattr(provider, "shutdown", None)
    if callable(shutdown):
        cast(Any, shutdown)()


def get_tracer() -> trace.Tracer:
    """Return the module tracer, raising if tracing was never set up."""
    if _tracer is None:
        raise RuntimeError("studio.tracing not initialized: call setup_tracing() first")
    return _tracer


@contextmanager
def span(name: str, attributes: dict[str, object] | None = None) -> Iterator[None]:
    """Start a span with optional attributes and yield control while it is open.

    The span always ends (success or failure) when the ``with`` block exits. Any
    exception raised inside the block is recorded on the span before re-raising.
    """
    tracer = get_tracer()
    with tracer.start_as_current_span(name) as current:
        if attributes:
            for key, value in attributes.items():
                current.set_attribute(key, cast(AttributeValue, value))
        try:
            yield
        except BaseException as exc:
            current.record_exception(exc)
            raise
