# Performance and Testing

<!-- [PRESERVE EXISTING BASELINE] Retain all original sections verbatim from repository: Load profiles; Test gates. -->

## Agent-Path Load Profile (Tool-Call-Heavy Workload) `[PROPOSED]`

Execute `k6` from the Windows host (`192.168.56.1`) against Nginx (`192.168.56.10`) with Grafana and Loki stopped during CPU/memory experiments to avoid measurement distortion. Confirm snapshot `S2` exists before breakpoint ramps.

| Profile Name | Mix / Workload | Duration & VUs | Target Telemetry Observed |
| :--- | :--- | :--- | :--- |
| **Agent-Read-Heavy (Baseline)** | 70% read-only diagnostic/alert-list endpoints, 20% `/health` + `/metrics` scrape emulation, 10% structured log-query endpoints (no LLM call) | 10 min steady at 60% of API breakpoint VU | `agent_tool_calls_total`, API p95/p99, SQLite WAL lock wait / PG pool, VM `MemAvailable` |
| **Agent-Triage-Burst (Async LLM Optional)** | Baseline traffic + 1–2 async triage jobs/min (simulating alert storm feeding local Q4 1B model, capped concurrency = 1) | 10 min | `agent_decision_latency_seconds`, CPU saturation (2 vCPU), OOM proximity (`MemAvailable` floor) |
| **Prompt-Injection / Malformed-Input Smoke** | Synthetic benign + adversarial log/header payloads (LLM01:2025 test fixtures) hitting ingestion path | 2 min low rate (5 VUs) | Confirm 0 policy violations, 0 out-of-scope tool calls, intact JSON schema |

### Agent Overhead Gate (at 60% of Breakpoint) `[PROPOSED]`

- **Deterministic rule/triage latency:** Targets **p95 $\le$ 500 ms** without causing API p95 regression above **+15%** relative to the agent-disabled baseline `[SYNTHESIS]`.
- **Optional async local-LLM triage:** Enforces a bounded queue (no unbounded backlog, LLM10:2025) with a single-job CPU budget up to **$\le$ 30 s p95**—calibrated to CPU-only 1B–2B speeds (~2–9 tokens/s depending on vCPU and quantization)—provided API `/health` stays <100 ms and `MemAvailable` stays $\ge$ 350 MB.
- **Stop condition:** Abort the `k6` run immediately if VM RAM drops below 350 MB, API 5xx exceeds 5% for 30 s, or F11/F13 triggers.
- **Rollback:** Set `AGENT_LLM_ENABLED=0` or revert to `read_only` mode via `docs/deployment-and-rollback.md`.