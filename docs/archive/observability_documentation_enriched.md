# Observability

<!-- [PRESERVE EXISTING BASELINE] Retain all original sections verbatim from repository: Metric names; Log schema fields; Alert names; SLO table. -->

## Symptom vs. Cause Alert Classification `[SYNTHESIS]`

Applying Prometheus alerting best practices—paging only on user-facing symptoms, routing underlying causes to dashboards or tickets, adding `for:` durations to prevent flapping, and verifying the monitoring pipeline with metamonitoring:

| Alert Category | Examples (Align to Existing `Lab*` Rule Names) | Classification | Routing / Actionability |
| :--- | :--- | :--- | :--- |
| API Availability / 5xx Ratio | `LabApiDown`, `LabHighErrorRate` (5xx ratio > SLO threshold) | Symptom | Page / Immediate Alert (`for: 2m–5m`); directly reflects user/operator impact |
| API Latency SLO Burn | `LabHighLatencyP95` / `LabHighLatencyP99` | Symptom | Page / Immediate Alert (`for: 5m`); captures slow experience regardless of cause |
| Monitoring Pipeline Failure | `LabTargetMissing` (`up == 0`), `Watchdog` (`expr: vector(1)`) | Metamonitoring (Symptom of Blindness) | Page / External Heartbeat; dead man's switch alerts externally if silence >5 min |
| CPU / Memory / Disk Utilization | `LabHighCpu`, `LabHighMemory`, `LabDiskSpaceLow` (>80%) | Cause (Leading Indicator) | Ticket / Dashboard (do not page unless paired with imminent exhaustion/OOM) |
| Service Restart / Agent Policy | `LabServiceRestartLoop`, `LabAgentPolicyViolation` `[PROPOSED]` | Cause / Security Signal | Dashboard + Operator Notification; escalates to page if agent enters F13 crash loop |

For lightweight metamonitoring without extra infrastructure, define an always-firing `Watchdog` rule (`expr: vector(1)`, `labels: { severity: "none" }`) and route it to a host-side listener/timer on the Windows host (`192.168.56.1`) so a crashed VM Prometheus or notifier cannot mask its own failure `[PROPOSED]`. Keep every `for:` duration at least two scrape intervals to eliminate transient flapping.

## Proposed Agent Metrics `[PROPOSED]`

Expose via the existing FastAPI `/metrics` endpoint using `prometheus_client` (<5 MB RAM overhead; OpenTelemetry tracing remains `[DEFERRED — out of lab scope]`):

| Metric Name | Type | Labels | Purpose / Framework Link |
| :--- | :--- | :--- | :--- |
| `agent_tool_calls_total` | Counter | `tool`, `mode` (`read`/`dry_run`/`write`), `outcome` (`ok`/`denied`/`timeout`/`error`) | Detects Excessive Agency attempts, tool loops (LLM10:2025), and F11 timeouts |
| `agent_decision_latency_seconds` | Histogram | `path` (`rule`/`local_llm`), `outcome` | Tracks triage speed against the 60%-of-breakpoint latency budget and SVCC 2026 analysis-time baseline |
| `agent_autonomy_escalations_total` | Counter | `reason` (`out_of_scope`/`destructive`/`low_confidence`/`policy_deny`) | Measures Tier 2 boundary hits and human approval load |
| `agent_behavioral_drift_score` | Gauge | `window` (`1h`/`24h`) | Tracks deviation of tool-call distribution / false-positive rate vs. golden baseline (MEASURE) |
| `agent_notifier_last_success_timestamp_seconds` | Gauge | `channel` | Feeds dead-man check for F14 (alert-notifier silence) |

Keep label cardinality strictly bounded—never place raw IP addresses, HTTP paths, or alert text inside Prometheus labels—to protect the 4 GB RAM envelope.