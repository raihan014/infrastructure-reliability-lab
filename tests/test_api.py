import asyncio
import json
import logging
import sqlite3

import httpx

from labapp import db, main
from labapp.db import initialize_database


def get(path: str) -> httpx.Response:
    async def request() -> httpx.Response:
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            return await client.get(path)

    return asyncio.run(request())


def test_health_does_not_access_database(monkeypatch, tmp_path):
    database_path = tmp_path / "not-created.db"
    monkeypatch.setenv("LAB_DB_PATH", str(database_path))

    def fail_if_database_is_checked(_db_path):
        raise AssertionError("health must not access the database")

    monkeypatch.setattr(db, "connect_existing_database", fail_if_database_is_checked)

    response = get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert not database_path.exists()


def test_readiness_returns_503_without_creating_missing_database(
    monkeypatch, tmp_path
):
    database_path = tmp_path / "missing.db"
    monkeypatch.setenv("LAB_DB_PATH", str(database_path))

    response = get("/ready")

    assert response.status_code == 503
    assert response.json() == {"detail": "database is not ready"}
    assert not database_path.exists()


def test_readiness_reads_schema_version_from_initialized_database(
    monkeypatch, tmp_path
):
    database_path = tmp_path / "lab.db"
    initialize_database(str(database_path))
    monkeypatch.setenv("LAB_DB_PATH", str(database_path))

    response = get("/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_initializer_creates_real_schema_version_table(tmp_path):
    database_path = tmp_path / "nested" / "lab.db"

    initialize_database(str(database_path))

    with sqlite3.connect(database_path) as connection:
        row = connection.execute(
            "SELECT version FROM schema_version"
        ).fetchone()
    assert row == (1,)


def test_request_logs_are_structured_json(caplog):
    with caplog.at_level(logging.INFO, logger="lab-api"):
        response = get("/health")

    record = json.loads(caplog.records[-1].message)
    assert response.headers["X-Request-ID"] == record["request_id"]
    assert record["service"] == "lab-api"
    assert record["method"] == "GET"
    assert record["path"] == "/health"
    assert record["status"] == 200


def test_metrics_endpoint_exposes_application_metrics():
    get("/health")

    response = get("/metrics")

    assert response.status_code == 200
    assert "http_requests_total" in response.text
    assert "http_request_duration_seconds" in response.text
