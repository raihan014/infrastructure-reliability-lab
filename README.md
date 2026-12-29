# Infrastructure Reliability Lab

This repository documents and implements a single-VM infrastructure reliability and security lab.

## Baseline

The baseline architecture is archived at [docs/archive/Production_Infrastructure_Reliability_Security_Lab_Architecture_v1.1.md](docs/archive/Production_Infrastructure_Reliability_Security_Lab_Architecture_v1.1.md).

## Phase 1: Local API

The app and tests implement the Phase 1 local MVP. Python 3.12 or newer is required.

From PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
$env:LAB_DB_PATH = "$PWD\data\lab.db"
.\.venv\Scripts\lab-init-db.exe
.\.venv\Scripts\uvicorn.exe labapp.main:app --reload
```

Database initialization is a separate, explicit command. Starting the API does not create or migrate a database. The default database path is `/var/lib/lab/lab.db`; set `LAB_DB_PATH` for local development.

Endpoints:

- `GET /health` checks process liveness without opening the database.
- `GET /ready` reads the `schema_version` table and returns 503 if the database is unavailable or uninitialized.
- `GET /metrics` exposes Prometheus application metrics.

Run tests:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```
