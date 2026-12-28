# Resilience and Runbooks

<!-- [PRESERVE EXISTING BASELINE] Retain the existing F1–F10 failure matrix table schema and all F1–F10 rows verbatim from repository. -->

## Agent-Specific Failure Scenarios (F11–F14) `[PROPOSED]`

Extends the baseline failure matrix using the exact required columns (`ID`, `Scenario`, `Primary Detection`, `Recovery`, `Stop Condition`). Prerequisite: snapshot `S2` taken, Grafana/Loki stopped during CPU/memory stress runs to avoid measurement distortion, dry-run mode verified, and stop conditions armed.

| ID | Scenario | Primary Detection | Recovery | Stop Condition |
| :--- | :--- | :--- | :--- | :--- |
| **F11** | Agent tool / local-LLM call timeout (hung subprocess, DB lock, or CPU-saturated inference exceeding timeout budget) | `agent_tool_calls_total{outcome="timeout"}` spike; `agent_decision_latency_seconds` p95 > timeout budget; `LabHighLatencyP95` | Cancel hung call via hard timeout; fall back automatically to deterministic rule-based triage; keep API `/health` green; inspect lock/CPU (`journalctl -u lab-agent`) | 3+ consecutive timeouts or VM available RAM <350 MB triggers `AGENT_MODE=rule_only` |
| **F12** | Credential / permission exhaustion (expired/corrupted `/etc/lab/lab.env`, missing read key, DB connection pool exhaustion, or HTTP 401/403 burst) | `agent_tool_calls_total{outcome="denied"}` / HTTP 401/403 surge; `pg_stat_activity` saturation (Ph 7+) or SQLite busy errors | Halt retrying worker (exponential backoff + circuit breaker); restore `/etc/lab/lab.env` from verified backup (`0640 root:lab`, never log secret values); validate with `lab doctor --dry-run` | Retry storm >20 denials/min or DB error rate >5% for 2 min triggers `systemctl stop lab-agent` |
| **F13** | Agent restart loop under load (OOM-kill from concurrent LLM + k6 load, or bad prompt/policy config causing crash-on-start) | `LabServiceRestartLoop`; systemd `NRestarts` rising; `dmesg` OOM-killer entries; `node_memory_MemAvailable_bytes` cliff | systemd `StartLimitBurst=3` / `StartLimitIntervalSec=60` stops crash loop; disable LLM enrichment (`AGENT_LLM_ENABLED=0`); roll back tool-policy/prompt version (`docs/deployment-and-rollback.md`); restore `S2` if host unstable | >3 restarts in 60 s or host swap/OOM thrashing halts agent while preserving API |
| **F14** | Alert-notifier silence / metamonitoring failure (broken webhook, muted silence rule, stopped notifier, or Prometheus evaluator stall) | Missing `Watchdog` (`expr: vector(1)`) heartbeat at Windows host listener >5 min; stale `agent_notifier_last_success_timestamp_seconds` | Verify Prometheus target/rules (`up == 1`), inspect Alertmanager/notifier silences (`amtool` if present) and webhook logs; send synthetic test alert (`--dry-run` first, then live test); record monitoring-failure postmortem | Silent window >10 min during active experiment aborts experiment and switches to manual console watch |

## Agent Incident Runbook `[PROPOSED]`

Execute this sequential workflow whenever F11–F14 triggers, `LabAgentPolicyViolation` fires, or suspicious autonomous behavior (ASI01/ASI10) is suspected:

1. **Stabilize First (Kill Switch, Govern 1.7):** Run dry-run mode switch (`sudo lab agent mode --set read_only --dry-run`); if a policy violation or crash loop is active, immediately run `sudo systemctl stop lab-agent` (the API continues serving `/health` on `127.0.0.1:8000`).
2. **Preserve Evidence (<50 MB, No Secrets):** Capture a sanitized bundle containing `journalctl -u lab-agent --since "30m ago"`, Prometheus range queries for `agent_*` metrics, the active tool-policy SHA-256 hash, and SQLite/PostgreSQL incident receipt rows. Verify `/etc/lab/lab.env` and tokens are excluded.
3. **Classify Failure Mode:** Tag whether the event is **agent-caused** (bad tool call, loop, OOM) or **agent-observed** (legitimate security alert detected by agent) and map to F11–F14.
4. **Apply Minimum Safe Recovery:** For bad policy or prompt edits, execute the independent policy/prompt rollback in `docs/deployment-and-rollback.md`. For resource exhaustion, stop Grafana/Loki during triage and set `AGENT_LLM_ENABLED=0`. Only revert the VM to snapshot `S2` (with explicit `--yes`) if host OS state is corrupted.
5. **Verify & Resume:** Run smoke checks on `/health`, confirm `Watchdog` heartbeat resumes, verify `agent_tool_calls_total` stays within baseline for 10 minutes, and open a blameless postmortem in `docs/operations-and-incidents.md`.