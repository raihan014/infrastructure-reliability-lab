# Resilience and Runbooks

## Baseline

## 7. Resilience and Failure Architecture

### 7.1 Failure Domain Analysis

| Failure domain | Includes | Blast radius | Recovery |
| --- | --- | --- | --- |
| Host | Power, sleep, hibernation, host disk exhaustion, VirtualBox failure | Whole VM and all experiments | Restore snapshot on the same host; reboot host |
| Virtual network | NAT engine, host-only adapter, Windows firewall | All connectivity, services keep running | Restart adapter or VM; verify with `ip` and `ping` |
| Guest kernel and OS | OOM killer, kernel panic, read-only filesystem, full disk | All services | Reboot, then snapshot restore if unclean |
| Service manager | systemd unit failure, restart loop | One service | `systemctl restart`, then rollback |
| Application process | Crash, hang, leak, bad deployment | Application only | systemd restart or release rollback |
| Data | Database file corruption, accidental deletion, failed migration | Application data | Restore from backup |
| Edge | Nginx crash, bad config, expired certificate | All external access | Restart or restore known-good config |
| Observability | Prometheus, Grafana or Loki failure | Blind spots, not an outage | Restart; fall back to journald and textfile metrics |

The single-VM design means every domain except the host collapses into the same physical machine. That is accepted: the lab demonstrates detection and recovery, not redundancy [DRAFT §19].

### 7.2 Failure Matrix

| ID | Scenario | Simulation | Primary detection | Recovery | Stop condition |
| --- | --- | --- | --- | --- | --- |
| F1 | Application crash | `systemctl kill -s KILL lab-api` | `LabApiRestarted`, restart counter | systemd restart | 3 restarts in 60 s |
| F2 | Web service failure | `systemctl stop nginx` or validated bad config | `LabNginxDown` | Start or restore config | Two failed reloads |
| F3 | Database unavailable | Point app at a bad DB path, or rename the file | Readiness 503, DB errors in logs | Restore path or file | Any corruption sign |
| F4 | Memory pressure | `stress-ng --vm` inside a cgroup cap | `LabMemoryPressure`, swap activity | Stop stress | Available memory below 200 MB or OOM |
| F5 | CPU saturation | `stress-ng --cpu 2` at 25/50/75/100% | Load above 2, latency rise | Stop stress | p95 above 1 s for 60 s |
| F6 | Disk pressure | Fill capped test volume to 85% | `LabDiskFilling` | Delete test file | 85% full |
| F7 | Network interruption | `tc netem` loss or `ip link set down` on `enp0s8` | k6 errors and timeouts | Restore link or rule | 60 s maximum |
| F8 | VM reboot | Planned `systemctl reboot` | Target down, boot event | systemd startup ordering | Not ready in 3 min |
| F9 | Certificate expiry | Issue a one-day certificate and let it expire | `LabCertExpiringSoon`, TLS errors | Reissue and reload | Not applicable |
| F10 | Bad deployment | Deploy a release that fails readiness | Post-deploy smoke test | Rollback symlink | Two failed rollbacks |

### 7.3 Scenario Cards

#### F1 Application crash

| Field | Detail |
| --- | --- |
| Simulation | `sudo systemctl kill -s KILL lab-api`, or an application route that calls `os._exit(1)` behind a test flag [ASSUMPTION] |
| Expected symptoms | Nginx returns 502 for a few seconds; `/health` fails; systemd logs a failure and restarts the unit |
| Detection signal | `LabApiRestarted`, 502 spike in the access log. A 2 s restart is too short for `LabApiDown` |
| Recovery mechanism | `Restart=always` with `RestartSec=2`; Nginx resumes proxying when the upstream answers |
| Evidence to capture | `journalctl -u lab-api -n 200`, `systemctl show lab-api -p NRestarts`, 502 count, time from kill to first healthy response |
| Stop condition | Three restarts within 60 s, or any sign that the crash was caused by the host rather than the application |

#### F2 Web service failure

| Field | Detail |
| --- | --- |
| Simulation | `sudo systemctl stop nginx`, then separately a deliberately invalid site file validated with `nginx -t` before any reload |
| Expected symptoms | Port 80 refuses connections; the application remains healthy on loopback; browser shows connection refused |
| Detection signal | `LabNginxDown`, probe failure on port 80, `systemctl is-active nginx` returning `failed` |
| Recovery mechanism | `systemctl start nginx`; for a bad config, restore the known-good file from the config backup and reload |
| Evidence to capture | `systemctl status nginx`, `nginx -t` output, error log tail, config diff against baseline |
| Stop condition | Two consecutive failed reloads, or the config backup itself fails validation |

#### F3 Database unavailable

| Field | Detail |
| --- | --- |
| Simulation | SQLite: stop the application, rename `/var/lib/lab/lab.db`, start it. The app opens it with `mode=rw`, so no empty file is created. PostgreSQL later: `systemctl stop postgresql` |
| Expected symptoms | `/ready` returns 503 while `/health` stays 200; write endpoints return 500; logs show `unable to open database file` or `SQLITE_BUSY` |
| Detection signal | `LabApiReadinessFailing`, database error counter, 5xx ratio |
| Recovery mechanism | Restore the file or path, restart the application, confirm readiness returns to 200 |
| Evidence to capture | Readiness responses before and during, error log lines, time to recovery |
| Stop condition | Any indication of file corruption, or a failed integrity check after restore |

#### F4 Memory pressure

| Field | Detail |
| --- | --- |
| Simulation | `sudo systemd-run --scope -p MemoryMax=3G stress-ng --vm 1 --vm-bytes 85% --vm-keep --timeout 240s` |
| Expected symptoms | Available memory falls, swap activity rises, latency increases, the OOM killer may target the application or the stress process |
| Detection signal | `LabMemoryPressure`, swap in/out in `vmstat`, `LabOOMKill` |
| Recovery mechanism | Stop the stress scope; systemd restarts a killed application; verify with a smoke test |
| Evidence to capture | `free -h` and `vmstat 1` before, during and after; `journalctl -k` OOM lines; latency before and during |
| Stop condition | Available memory below 200 MB, any OOM kill, or latency above 1 s for 60 s |

#### F5 CPU saturation

| Field | Detail |
| --- | --- |
| Simulation | `stress-ng --cpu 2 --cpu-load 25` for 60 s, repeated at 50 and 75%; run the 100% step for 420 s so `LabHighCpuLoad` can fire |
| Expected symptoms | Run queue stays above 2, p99 latency climbs, health checks slow but succeed |
| Detection signal | `LabHighCpuLoad`, load averages, CPU by mode, request latency |
| Recovery mechanism | Stop the stress process; latency returns to baseline within seconds |
| Evidence to capture | `mpstat -P ALL 1`, load averages, p50/p95/p99 at each step |
| Stop condition | p95 above 1 s for 60 s, or health check failures |

#### F6 Disk pressure

| Field | Detail |
| --- | --- |
| Simulation | `fallocate -l 3.4G /var/lib/lab/testdata/fill.file` inside the 4 GB capped volume, then a small write workload; hold for 6 minutes so the alert can fire |
| Expected symptoms | Free space on the test volume falls; application writes still succeed until the volume fills; `df -i` may show inode pressure before space pressure |
| Detection signal | `LabDiskFilling`, `node_filesystem_avail_bytes`, write errors in the application log |
| Recovery mechanism | Delete the fill file, verify free space, run a write smoke test |
| Evidence to capture | `df -h` and `df -i` before, during and after; application write results |
| Stop condition | 85% full, or the first write error |

#### F7 Network interruption

| Field | Detail |
| --- | --- |
| Simulation | `tc qdisc add dev enp0s8 root netem loss 100%`, or `ip link set enp0s8 down` for a short window; run from the VM console, because this also cuts SSH [DRAFT §14] |
| Expected symptoms | k6 requests fail with timeouts; Nginx still serves local traffic; Prometheus cannot scrape if the path crosses the link |
| Detection signal | k6 error rate and timeouts (the loopback probe does not cross this link) |
| Recovery mechanism | Remove the netem rule or bring the link up; confirm with `ping` and a smoke test |
| Evidence to capture | k6 summary, `ip -s link`, `tc qdisc show`, time to recovery |
| Stop condition | 60 s maximum, or loss of console access |

#### F8 VM reboot

| Field | Detail |
| --- | --- |
| Simulation | Planned `sudo systemctl reboot` from the operator session |
| Expected symptoms | All endpoints down, then services return in dependency order; Prometheus records a target-down period |
| Detection signal | `up == 0` across jobs, `node_boot_time_seconds` change, boot markers in the journal |
| Recovery mechanism | Enabled units start at boot; Nginx waits for the network; the application waits for its data directory |
| Evidence to capture | `systemd-analyze`, `systemd-analyze blame`, time from reboot command to first successful `/ready`, unit states |
| Stop condition | Not ready within 3 minutes, or a unit in failed state after boot |

#### F9 Certificate expiry

| Field | Detail |
| --- | --- |
| Simulation | Issue a lab certificate with `-days 1`, serve it on 443, and let it expire |
| Expected symptoms | Browsers and clients reject the certificate; HTTP continues to work if redirection is not forced |
| Detection signal | `LabCertExpiringSoon` at 14 days, TLS handshake failures in Nginx |
| Recovery mechanism | Reissue with the lab CA, install, validate with `nginx -t`, reload |
| Evidence to capture | `openssl s_client -connect localhost:443`, certificate dates, alert timestamps |
| Stop condition | Not applicable; this is a configuration experiment, not a resource experiment |

#### F10 Bad deployment

| Field | Detail |
| --- | --- |
| Simulation | Deploy a release where `/ready` returns 500, or where the process exits during startup |
| Expected symptoms | Smoke test fails; `LabApiReadinessFailing` or `LabApiRestartLoop`; old traffic may still succeed if the old workers are draining |
| Detection signal | Post-deploy smoke gate, readiness probe, restart counter |
| Recovery mechanism | Repoint `/opt/lab/current` to the previous release and restart; if that fails, restore snapshot S1 |
| Evidence to capture | Deploy log, smoke output, release IDs, rollback duration |
| Stop condition | Two failed rollbacks, then snapshot restore |

### 7.4 Recovery Objectives

| Objective | Target | Mechanism | How measured |
| --- | --- | --- | --- |
| Service crash recovery | Under 30 s [DRAFT §19] | `Restart=always`, `RestartSec=2`, start limit | Kill timestamp to first healthy `/health` |
| VM reboot recovery | Under 3 min [DRAFT §19] | Enabled units, dependency ordering, Nginx waiting for the network | Reboot command to first successful `/ready` |
| Data loss | RPO at most 24 h [DRAFT §19] | Daily 02:00 backup, `Persistent=true` [ASSUMPTION A8] | Age of newest validated backup |
| Restore time | Under 15 min [ASSUMPTION] | Restore script plus smoke test | Start of restore to passing smoke test |
| Configuration recovery | Under 1 min | Config backup and reload | Change to verified service state |

### 7.5 Hardware Failure Statement

A VirtualBox VM simulates software, service, resource and virtual-network failures. It cannot faithfully reproduce physical RAM-cell, SSD-controller, motherboard, power-supply or thermal failures [DRAFT §8.3]. Every memory, disk, CPU and network scenario in this document is therefore a **simulated symptom**, not a genuine hardware-failure test. Physical temperatures, SSD health and real CPU frequency must be read on the Windows host with tools such as LibreHardwareMonitor or `windows_exporter` [DRAFT §17], and they are recorded as context, not as guest measurements.
---

## Proposed Additions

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