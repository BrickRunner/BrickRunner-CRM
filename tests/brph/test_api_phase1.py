"""Integration tests for Phase 1 FastAPI endpoints and Redis Emergency Stop."""

import os
from unittest.mock import patch

import httpx
import pytest

os.environ["BRPH_DB_NULLPOOL"] = "1"

from brph.api.app import app  # noqa: E402
from brph.db.session import engine  # noqa: E402


@pytest.mark.asyncio
async def test_health_and_categories() -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.get("/api/health")
        assert res.status_code == 200
        data = res.json()
        assert data["database"] == "ok"
        assert data["redis"] == "ok"

        cats = await client.get("/api/categories")
        assert cats.status_code == 200
        names = {item["category"] for item in cats.json()}
        assert names == {"shoes", "clothing", "accessories", "theme"}
    await engine.dispose()


@pytest.mark.asyncio
async def test_overview_and_emergency_stop_flow() -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post("/api/safety/emergency-stop", json={"enabled": False})
        assert res.status_code == 200
        assert res.json()["emergency_stop"] is False

        ov = await client.get("/api/overview")
        assert ov.status_code == 200
        assert ov.json()["emergency_stop"] is False

        res = await client.post("/api/safety/emergency-stop", json={"enabled": True})
        assert res.status_code == 200
        assert res.json()["emergency_stop"] is True

        blocked = await client.post(
            "/api/jobs",
            json={
                "category": "clothing",
                "theme": "running",
                "keywords": ["ветровка"],
                "target": "avito",
            },
        )
        assert blocked.status_code == 409

        await client.post("/api/safety/emergency-stop", json={"enabled": False})
    await engine.dispose()


@pytest.mark.asyncio
async def test_create_and_list_jobs_enqueues_dramatiq() -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        await client.post("/api/safety/emergency-stop", json={"enabled": False})
        with patch("brph.api.app.execute_browser_job.send_with_options") as mock_send:
            res = await client.post(
                "/api/jobs",
                json={
                    "job_type": "market_scan",
                    "category": "accessories",
                    "theme": "trail running",
                    "keywords": ["running belt"],
                    "priority": 10,
                    "target": "avito",
                },
            )
            assert res.status_code == 201
            created = res.json()
            assert created["status"] == "pending"
            assert created["config"]["input"]["category"] == "accessories"
            assert created["config"]["input"]["theme"] == "trail running"
            mock_send.assert_called_once()

        listed = await client.get("/api/jobs?limit=5")
        assert listed.status_code == 200
        assert len(listed.json()) >= 1
    await engine.dispose()
