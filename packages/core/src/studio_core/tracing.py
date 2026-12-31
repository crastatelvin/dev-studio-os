"""OpenTelemetry instrumentation for Dev Studio OS.

Every tenant-critical operation (ticket runs, employee stages, model calls, MCP tool
invocations and gate checks) opens a span so an operator can trace a ticket end to end.
By default the tracer is the API's no-op tracer: spans start and end without exporting
anything. Passing an exporter or setting ``OTEL_EXPORTER_OTLP_ENDPOINT`` (for Langfuse
or Arize Phoenix, which accept OTLP/HTTP) installs an SDK provider that exports there.

``setup_tracing`` must be called once at process startup (the FastAPI lifespan does
this). ``shutdown_tracing`` flushes exporters on shutdown.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, cast

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter
from opentelemetry.util.types import AttributeValue

TRACER_NAME: str = "studio.core"
"""Instrumentation library name used for every span created in this package."""

__all__ = [
    "TRACER_NAME",
    "get_tracer",
    "setup_tracing",
    "shutdown_tracing",
    "span",
]

_tracer: trace.Tracer | None = None
_provider: TracerProvider | None = None
"""Module-level tracer and SDK provider, set by :func:`setup_tracing`."""


def setup_tracing(
    *,
    exporter: SpanExporter | None = None,
    provider: TracerProvider | None = None,
    service_name: str = "dev-studio-os",
) -> None:
    """Install the module tracer.

    With no exporter, provider or OTLP endpoint the default API tracer is a no-op: spans
    start and end but nothing is exported. Setting ``OTEL_EXPORTER_OTLP_ENDPOINT`` (or
    passing an exporter/provider explicitly) wires an SDK provider with an OTLP/HTTP
    processor, which Langfuse and Phoenix both accept.
    """
    global _tracer, _provider
    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT") or os.environ.get(
        "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"
    )
    active = provider
    if active is None and (exporter is not None or endpoint):
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        active = TracerProvider(resource=Resource.create({"service.name": service_name}))
        active.add_span_processor(
            SimpleSpanProcessor(exporter if exporter is not None else OTLPSpanExporter())
        )
    _provider = active
    if active is not None:
        _tracer = active.get_tracer(TRACER_NAME)
    else:
        _tracer = trace.get_tracer(TRACER_NAME)


def shutdown_tracing() -> None:
    """Flush all span processors so exported spans reach their backend."""
    provider = _provider or trace.get_tracer_provider()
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
    Before ``setup_tracing`` the default API tracer is used, which is a safe no-op.
    """
    tracer = _tracer if _tracer is not None else trace.get_tracer(TRACER_NAME)
    with tracer.start_as_current_span(name) as current:
        if attributes:
            for key, value in attributes.items():
                current.set_attribute(key, cast(AttributeValue, value))
        try:
            yield
        except BaseException as exc:
            current.record_exception(exc)
            raise
