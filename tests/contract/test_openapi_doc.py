"""The committed OpenAPI document must match the app that serves it.

The document only earns its place if it is current. This fails the build when a handler's
contract changes without ``make codegen`` being re-run, which is the difference between a
schema that describes the API and one that describes what the API used to be.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from studio_api import export_openapi

DOC_PATH = Path(__file__).resolve().parents[2] / "apps" / "api" / "openapi.json"


@pytest.mark.unit
def test_committed_openapi_document_matches_the_app() -> None:
    assert DOC_PATH.exists(), "apps/api/openapi.json is missing; run `make codegen`"
    committed = json.loads(DOC_PATH.read_text(encoding="utf-8"))
    live = json.loads(export_openapi.render())
    assert committed == live, "apps/api/openapi.json is stale; run `make codegen`"


@pytest.mark.unit
def test_document_describes_the_real_routes() -> None:
    """A schema with no paths would match trivially and prove nothing."""
    paths = json.loads(export_openapi.render())["paths"]
    assert "/tickets/{ticket_id}/transition" in paths
    assert "/audit/verify" in paths
    assert "/healthz" in paths
