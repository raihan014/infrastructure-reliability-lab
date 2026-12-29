"""FastAPI application for the Infrastructure Reliability Lab."""

import json
import logging
import sqlite3
import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Request, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)

from labapp.db import check_database_ready, configured_db_path

logger = logging.getLogger("lab-api")

HTTP_REQUESTS = Counter(
    "http_requests_total",
    "Total HTTP requests.",
    ("route", "method", "status"),
)
HTTP_REQUEST_DURATION = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration in seconds.",
    ("route",),
)
HTTP_REQUESTS_IN_FLIGHT = Gauge(
    "http_requests_in_flight",
    "Number of HTTP requests currently being handled.",
)
DB_QUERY_DURATION = Histogram(
    "db_query_duration_seconds",
    "Database query duration in seconds.",
    ("operation",),
)

app = FastAPI(title="Infrastructure Reliability Lab API")


@app.middleware("http")
async def log_and_measure_request(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    request_id = uuid.uuid4().hex
    started_at = time.perf_counter()
    status_code = 500
    HTTP_REQUESTS_IN_FLIGHT.inc()

    try:
        response = await call_next(request)
        status_code = response.status_code
        response.headers["X-Request-ID"] = request_id
        return response
    finally:
        duration_seconds = time.perf_counter() - started_at
        route = request.scope.get("route")
        route_name = getattr(route, "path", "unmatched")
        HTTP_REQUESTS.labels(
            route=route_name,
            method=request.method,
            status=str(status_code),
        ).inc()
        HTTP_REQUEST_DURATION.labels(route=route_name).observe(duration_seconds)
        HTTP_REQUESTS_IN_FLIGHT.dec()

        log_record = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace(
                "+00:00", "Z"
            ),
            "severity": "INFO" if status_code < 500 else "ERROR",
            "service": "lab-api",
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "status": status_code,
            "duration_ms": round(duration_seconds * 1000, 3),
        }
        db_ms = getattr(request.state, "db_ms", None)
        if db_ms is not None:
            log_record["db_ms"] = db_ms
        logger.info(json.dumps(log_record, separators=(",", ":")))


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
def readiness(request: Request) -> dict[str, str]:
    started_at = time.perf_counter()
    try:
        check_database_ready(configured_db_path())
    except (OSError, ValueError, sqlite3.Error) as error:
        raise HTTPException(status_code=503, detail="database is not ready") from error
    finally:
        duration_seconds = time.perf_counter() - started_at
        request.state.db_ms = round(duration_seconds * 1000, 3)
        DB_QUERY_DURATION.labels(operation="readiness").observe(duration_seconds)
    return {"status": "ready"}


@app.get("/metrics")
def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
