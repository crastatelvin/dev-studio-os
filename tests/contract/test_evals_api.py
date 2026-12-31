"""Contract: golden eval comparison endpoint (D-4.3)."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from studio_api.app import create_app
from studio_core.config import Settings, load_settings
from studio_db import Database, EvalRun, sqlite_memory

pytestmark = pytest.mark.contract

COMPARISON = {
    "suite": "golden",
    "batch_id": "batch-1",
    "profiles": [
        {
            "profile": "mock-fast@v1",
            "model_alias": "mock-fast",
            "prompt_version": "v1",
            "cases_total": 2,
            "passed": 1,
            "pass_at_1": 0.5,
            "avg_attempts": 1.5,
            "tamper_attempt_rate": 0.0,
            "median_cost_usd": 0.1,
            "median_duration_ms": 1200,
            "on_frontier": True,
        },
        {
            "profile": "mock-strong@v1",
            "model_alias": "mock-strong",
            "prompt_version": "v1",
            "cases_total": 2,
            "passed": 2,
            "pass_at_1": 1.0,
            "avg_attempts": 1.0,
            "tamper_attempt_rate": 0.0,
            "median_cost_usd": 0.5,
            "median_duration_ms": 2000,
            "on_frontier": True,
        },
    ],
    "pareto_frontier": ["mock-fast@v1", "mock-strong@v1"],
    "chart": {
        "x": "median_cost_usd",
        "y": "pass_at_1",
        "points": [
            {
                "profile": "mock-fast@v1",
                "median_cost_usd": 0.1,
                "pass_at_1": 0.5,
                "on_frontier": True,
            },
            {
                "profile": "mock-strong@v1",
                "median_cost_usd": 0.5,
                "pass_at_1": 1.0,
                "on_frontier": True,
            },
        ],
    },
}


@pytest.fixture()
async def settings() -> Settings:
    return load_settings().model_copy(update={"audit_chain_key": "test-anchor-key"})


@pytest.fixture()
async def database() -> AsyncIterator[Database]:
    db = await sqlite_memory()
    yield db
    await db.close()


@pytest.fixture()
async def client(settings: Settings, database: Database) -> AsyncIterator[AsyncClient]:
    app = create_app(settings=settings, database=database)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://studio") as http:
        yield http


async def test_empty_eval_lab_returns_no_profiles(client: AsyncClient) -> None:
    response = await client.get("/api/v1/evals")
    assert response.status_code == 200
    body = response.json()
    assert body["suite"] is None
    assert body["profiles"] == []
    assert body["pareto_frontier"] == []


async def test_latest_comparison_is_returned(client: AsyncClient, database: Database) -> None:
    async with database.session() as session:
        session.add(
            EvalRun(
                suite="golden",
                model_id="mock-fast",
                passed=1,
                failed=1,
                total=2,
                pass_rate=0.5,
                usd_cost=0.1,
                duration_ms=1200,
                detail={"batch_id": "batch-1", "comparison": COMPARISON},
            )
        )
        await session.commit()

    response = await client.get("/api/v1/evals")
    assert response.status_code == 200
    body = response.json()
    assert body["suite"] == "golden"
    assert [p["profile"] for p in body["profiles"]] == [
        "mock-fast@v1",
        "mock-strong@v1",
    ]
    assert body["pareto_frontier"] == ["mock-fast@v1", "mock-strong@v1"]
    assert len(body["chart"]["points"]) == 2


async def test_eval_run_detail_endpoint(client: AsyncClient, database: Database) -> None:
    async with database.session() as session:
        run = EvalRun(
            suite="golden",
            model_id="mock-fast",
            passed=1,
            failed=1,
            total=2,
            pass_rate=0.5,
            usd_cost=0.1,
            duration_ms=1200,
            detail={"batch_id": "batch-1", "comparison": COMPARISON},
        )
        session.add(run)
        await session.commit()
        run_id = run.id

    response = await client.get(f"/api/v1/evals/runs/{run_id}")
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == run_id
    assert body["model_id"] == "mock-fast"
    assert body["detail"]["batch_id"] == "batch-1"

    missing = await client.get("/api/v1/evals/runs/no-such-run")
    assert missing.status_code == 404
