# Observability

## Baseline

## 5. Observability Architecture

### 5.1 Metrics Taxonomy

Metrics are grouped by the question they answer. The taxonomy follows the draft's observability roadmap [DRAFT §8.1].

| Category | Metric | Source | Labels | Question answered |
| --- | --- | --- | --- | --- |
| Infrastructure | `node_cpu_seconds_total` | Node Exporter | `cpu`, `mode` | Is CPU saturated, and in user, system or iowait? |
| Infrastructure | `node_load1`, `node_load5`, `node_load15` | Node Exporter | none | Is the run queue above the 2 vCPU count? |
| Infrastructure | `node_memory_MemAvailable_bytes`, `node_memory_SwapFree_bytes` | Node Exporter | none | Is memory pressure building, is swapping active? |
| Infrastructure | `node_filesystem_avail_bytes`, `node_filesystem_files_free` | Node Exporter | `mountpoint`, `device` | Space and inode headroom on `/` and `/var/lib/lab/testdata` |
| Infrastructure | `node_disk_io_time_weighted_seconds_total` | Node Exporter | `device` | Is disk latency rising under write load? |
| Infrastructure | `node_network_receive_bytes_total`, `node_network_transmit_bytes_total` | Node Exporter | `device` | Throughput and retransmit context |
| Infrastructure | `node_boot_time_seconds` | Node Exporter | none | Detect reboots and compute uptime |
| Application | `http_requests_total` | App `/metrics` | `route`, `method`, `status` | Request rate and status distribution |
| Application | `http_request_duration_seconds_bucket` | App `/metrics` | `route` | p50, p95, p99 latency per endpoint |
| Application | `http_requests_in_flight` | App `/metrics` | none | Concurrency and queueing |
| Application | `db_query_duration_seconds` | App `/metrics` | `operation` | Dependency latency, the database's contribution |
| Application | `process_resident_memory_bytes`, `process_cpu_seconds_total` | App `/metrics` | none | Per-process footprint for leak detection |
| Service health | `up` | Prometheus | `job` | Is each target scrapeable? |
| Service health | `node_systemd_unit_state` | Node Exporter | `name`, `state` | Are `lab-api`, `nginx`, `prometheus` active? |
| Service health | `lab_api_ready` | Textfile | none | Readiness including the database check |
| Service health | `lab_api_restarts_total` | Textfile | none | Restart loops |
| Service health | `lab_backup_last_success_timestamp`, `lab_backup_size_bytes` | Textfile | none | Backup freshness |
| Kernel/system | `lab_kernel_events_total` | journald parser | `type` (`oom`, `segfault`, `io_error`, `fs_readonly`, `boot`) | Kernel-level symptoms that explain a service failure |
| Security | `lab_ssh_failed_logins_total` | journald parser | none | Brute-force attempts against SSH |
| Security | `lab_nginx_status_total` | Nginx log parser | `status` | 4xx and 5xx distribution, 429 rate-limit hits |

The application exposes `/metrics` and Nginx has its own exporter. The textfile collector covers log-derived and state counters: a 30-second script reads the access log and unit state and writes `.prom` files into `/var/lib/node_exporter/textfile/` [ASSUMPTION].

### 5.2 Log Pipeline

| Source | Destination | Format | Retention |
| --- | --- | --- | --- |
| journald (system, kernel, units) | `/var/log/journal/` | Binary journal, queried with `journalctl` | 500 MB cap [ASSUMPTION] |
| Application stdout | journald via systemd | JSON lines, one per request | Inherits journald cap |
| Nginx access log | `/var/log/nginx/access.log` | Combined format plus `$request_id` | `maxsize 50M`, 3 files; logrotate timer every 5 minutes during tests |
| Nginx error log | `/var/log/nginx/error.log` | Nginx error format | 5 files x 10 MB |
| Experiment output | `experiments/results/<test-id>/` | JSON, CSV, text | Curated, committed without secrets |
| Loki (Phase 5) | `/var/lib/loki` | Chunks indexed by labels | 7 days, 2 GB cap [ASSUMPTION] |

Every application log line uses one schema. Missing optional fields are omitted, never filled with `null` or `-`.

| Field | Type | Required | Example | Source |
| --- | --- | --- | --- | --- |
| `ts` | RFC 3339 timestamp | Yes | `2026-12-23T10:15:04.512Z` | Application |
| `severity` | Enum `DEBUG`, `INFO`, `WARN`, `ERROR` | Yes | `INFO` | Application |
| `service` | String | Yes | `lab-api` | Application |
| `request_id` | String | Yes on request logs | `req_01JCM8Z9K4` | Nginx or application |
| `incident_id` | String | No | `INC-0007` | Operator, injected by environment |
| `method`, `path` | String | Yes on request logs | `GET`, `/api/items` | Application |
| `status` | Integer | Yes on request logs | `200` | Application |
| `duration_ms` | Float | Yes on request logs | `12.4` | Application |
| `db_ms` | Float | No | `3.1` | Application |
| `client` | IP string | Yes | `10.0.2.2` | Nginx |
| `user_agent_sha256` | Hash | No | `9f2c...` | Nginx |
| `msg` | String | No | `database unavailable` | Application |
| `error` | String | No | `sqlite_busy` | Application |

Raw user agents and query strings are not logged because they can carry personal data or secrets; the hash preserves correlation without retention [ASSUMPTION]. Authorization headers, cookies and request bodies are never logged [DRAFT §8.2].

### 5.3 Alerting Model

Alerts are Prometheus rules with a duration window; the notifier delivers them and enforces deduplication and silences [ASSUMPTION A6].

| Alert | Condition | `for` | Severity | Runbook |
| --- | --- | --- | --- | --- |
| `LabApiDown` | `up{job="lab-api"} == 0` | 30 s | Critical | `docs/runbooks/api-down.md` |
| `LabApiRestarted` | `increase(lab_api_restarts_total[5m]) > 0` | 0 s | Warning | `docs/runbooks/api-down.md` |
| `LabProbeFailed` | `probe_success{job="probe"} == 0` | 30 s | Critical | `docs/runbooks/api-down.md` |
| `LabApiRestartLoop` | `increase(lab_api_restarts_total[10m]) >= 3` | 0 s | Critical | `docs/runbooks/restart-loop.md` |
| `LabApiReadinessFailing` | `lab_api_ready == 0` | 60 s | Warning | `docs/runbooks/dependency-down.md` |
| `LabApiHighLatency` | p95 over 5 m > 500 ms | 5 m | Warning | `docs/runbooks/high-latency.md` |
| `LabApiHighErrors` | 5xx ratio over 5 m > 1% | 5 m | Critical | `docs/runbooks/high-errors.md` |
| `LabNginxDown` | `nginx_up == 0` | 30 s | Critical | `docs/runbooks/nginx-down.md` |
| `LabTargetDown` | `up == 0` | 2 m | Warning | `docs/runbooks/target-down.md` |
| `LabDiskFilling` | predicted full within 4 h, or free space below 20% | 5 m | Warning | `docs/runbooks/disk-pressure.md` |
| `LabInodePressure` | free inodes below 15% | 5 m | Warning | `docs/runbooks/disk-pressure.md` |
| `LabMemoryPressure` | available memory below 15% for 2 m | 2 m | Warning | `docs/runbooks/memory-pressure.md` |
| `LabOOMKill` | OOM event counter increased | 0 s | Critical | `docs/runbooks/oom.md` |
| `LabHighCpuLoad` | CPU busy above 85% for 5 m | 5 m | Warning | `docs/runbooks/cpu-saturation.md` |
| `LabSshBruteForce` | more than 10 failed logins in 5 m | 0 s | Warning | `docs/runbooks/ssh-bruteforce.md` |
| `LabCertExpiringSoon` | certificate valid for fewer than 14 days | 1 h | Warning | `docs/runbooks/cert-expiry.md` |
| `LabBackupStale` | newest backup older than 26 h | 1 h | Warning | `docs/runbooks/backup-stale.md` |

Deduplication groups by `alertname` and `instance`; a repeat notification is suppressed for four hours unless severity increases. A maintenance silence is a file, `/var/lib/lab/state/maintenance.silence`, containing an expiry timestamp and the experiment ID; the notifier suppresses matching alerts while it is valid, and the experiment runner deletes it at the end of the window. Silences are themselves logged, so a forgotten silence is visible in the incident timeline [ASSUMPTION].

### 5.4 SLO and Error Budget View

| Objective | Target | Measurement | Window | Budget |
| --- | --- | --- | --- | --- |
| Availability | 99% starting, 99.5% after auto-restart, 99.9% stretch [DRAFT §19] | Average of `probe_success` inside announced lab windows | Lab windows in the last 30 days | 1%, 0.5%, 0.1% of window time; for 40 h of windows: 24, 12, 2.4 min [DERIVED] |
| Latency | p95 below 500 ms at 60% of the measured breakpoint | k6 summary | Per experiment, rolling 7 days | Not applicable |
| Error rate | Below 1% at normal load | `http_requests_total` 5xx ratio | Rolling 7 days | Not applicable |
| Crash recovery | Under 30 s | Time from process exit to first successful `/health` | Per incident | Not applicable |
| VM reboot recovery | Under 3 min | Time from reboot command to first successful `/ready` | Per incident | Not applicable |
| Data loss | RPO at most 24 h | Age of newest validated backup | Continuous | Not applicable |

Availability is only measured inside announced lab windows, and host sleep or shutdown is reported separately [DRAFT §19]. This prevents a closed laptop lid from being counted as an application outage, and it keeps the metric honest about what a single VM can demonstrate.

### 5.5 Dashboard Inventory

| Dashboard | Panels | Refresh | Purpose |
| --- | --- | --- | --- |
| Lab Infrastructure | CPU by mode, load versus 2 vCPU, memory and swap, disk space and inodes, disk I/O latency, network throughput, systemd unit states, boot markers | 15 s | Answer "is the machine healthy" during an experiment |
| Lab Application | Request rate, p50/p95/p99 by route, status code distribution, in-flight requests, database latency, restarts, readiness state | 15 s | Answer "is the service meeting its objective" |
| Lab Experiment (Phase 8) | Active test, load step, latency, error rate, resource saturation, stop condition | 5 s | Watch a limit test and decide when to stop |

Two dashboards are the minimum required by the draft's acceptance criteria [DRAFT §15]. More dashboards are added only when a panel answers a question the existing ones cannot.

### 5.6 Correlation Strategy

Correlation rests on four keys and one rule.

1. **Time.** All components use chrony-synced UTC; the experiment record stores start and end timestamps with millisecond precision.
2. **Service.** Every log line carries `service`, every metric carries `job`, so a query can span journald, Nginx and the application without guessing.
3. **Severity.** Alerts are ordered critical, warning, info; an incident is opened on the first critical or on three warnings in ten minutes [ASSUMPTION].
4. **Request ID and incident ID.** Nginx generates `X-Request-ID` when absent and the application echoes it in logs and error responses. When an incident is opened, the operator exports `LAB_INCIDENT_ID=INC-0007`, and the application includes it in every subsequent log line [ASSUMPTION]. This makes "show me everything about this incident" a single grep.

The rule is that correlation is tested during the incident-response drill: if a request ID cannot be followed from the Nginx access log to the application log and to a metric panel within five minutes, the pipeline is considered incomplete.

---

## Proposed Additions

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