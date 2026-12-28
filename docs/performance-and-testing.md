# Performance and Testing

## Baseline

## 8. Performance and Scalability Architecture

### 8.1 Baseline Methodology

A baseline is a measurement taken under fixed, recorded conditions, before any change. Without it, an optimization cannot be distinguished from noise.

| Step | Action | Record |
| --- | --- | --- |
| 1. Prepare | Reboot the VM, confirm all units active, stop unrelated processes, confirm no snapshots are being written | VM state, boot time, unit states |
| 2. Fix conditions | 2 vCPU, 4 GB, NAT or host-only, k6 on the host, one k6 script version, fixed seed | VM settings, k6 version, script hash |
| 3. Warm up | Run 60 s of low load to populate caches and JIT paths | Warm-up duration |
| 4. Measure | 5 minutes at the target load, three repetitions | RPS, p50/p95/p99, error rate, CPU, memory, DB latency |
| 5. Record | Store results, environment and configuration hashes in the experiment registry | Result files, config manifest |
| 6. Compare | Report median of three runs and the spread; a change smaller than the spread is not a result | Before and after table |

The baseline is captured before Phase 7 failure testing and before any Phase 8 optimization [DRAFT §4, §8.4]. The same procedure is used for the vertical-scaling comparison and for the scale-out comparison, so the numbers are comparable.

### 8.2 Load Model

All load is generated against the local lab only, with low intensity and no third-party targets [DRAFT §14].

| Profile | Pattern | Duration | Purpose | Abort condition |
| --- | --- | --- | --- | --- |
| Smoke | 1 virtual user, sequential requests | 1 min | Verify the critical path after deploy or recovery | Any error |
| Load | Ramp to 60% of measured breakpoint, then steady | 5 min | Behaviour under expected demand | Error rate above 1% |
| Stress | Ramp beyond capacity in steps | 10–20 min | Find the breaking point and the first bottleneck | `abortOnFail` on p95 or errors |
| Spike | 0 to 2x normal in 10 s, hold 1 min, release | 5 min | Queueing and recovery after a burst | Error rate above 5% |
| Soak | 60% of breakpoint, sustained | 8 h | Memory growth, log growth, restart behaviour | Memory growth above 10% per hour, disk above 85% |
| Breakpoint ladder | `ramping-arrival-rate`, step every 2 min | Until breach | Exact RPS at which the SLO fails | p95 above 500 ms or errors above 1% [DRAFT §16] |

The breakpoint ladder is the reference test: it produces the number that every other profile is expressed against. Load, stress, spike and soak are all defined as fractions of that breakpoint, which is why the baseline must be measured first.

### 8.3 Capacity Planning Model

The draft's figures are planning estimates, not measurements [DRAFT §18]. They assume 2 vCPU, a 70% CPU ceiling (1.4 cores), 0.3 core reserved for the OS, Nginx and monitoring, 2 application workers, and one request per active user every 5 seconds. Requests per second equal 1.1 divided by CPU seconds per request; active users equal requests per second times 5.

| Workload | Assumed CPU time | Requests/s | Active users |
| --- | --- | --- | --- |
| Health or cached response | 2 ms | about 550 | about 2,750 |
| Typical database read | 5 ms | about 220 | about 1,100 |
| Heavier write or logic | 20 ms | about 55 | about 275 |
| CPU-heavy, for example password hashing | 100 ms | about 11 | about 55 |

| Planning figure | Value | Status |
| --- | --- | --- |
| Application CPU available | 1.1 cores | [DERIVED] from 1.4 minus 0.3 |
| Normal operating load | 60% of measured breakpoint | [DRAFT §18] |
| Expected first bottleneck | SQLite single writer or virtual CPU | [DRAFT §18] |
| Replacement of estimates | Breakpoint results | Required after Phase 8 |

These numbers are replaced by measured values as soon as the breakpoint test runs. Until then they are used only to size the load profiles, never to claim capacity.

### 8.4 Scaling Path

| Stage | Change | Expected effect | Risk | When |
| --- | --- | --- | --- | --- |
| 0. Baseline | One instance, two workers | Reference point | None | Phase 8 |
| 1. Vertical | Increase to 4 vCPU and 6 GB if the host allows | Higher RPS before saturation, if the bottleneck is CPU | Host RAM is 16 GB; other applications must close; measurements change character | Phase 8, only if host headroom exists |
| 2. Horizontal | Two application instances behind Nginx upstream | Better use of 2 vCPU if one instance is blocked on I/O | More memory, sticky state, SQLite contention across processes | Phase 8 |
| 3. Caching | In-process TTL cache for read-heavy endpoints | Lower database latency and CPU per request | Stale data, cache invalidation bugs, memory growth | Phase 8 |
| 4. Database | Move to PostgreSQL with indexes and a connection pool | Removes the single-writer ceiling | Operational complexity, backup change, migration risk | Phase 7+ |
| 5. Asynchronous | Queue slow work out of the request path | Lower p99 for interactive requests | Queue depth, drain time, failure handling | Optional, after Phase 8 |

The path is deliberately ordered so that each stage is measured before the next. A second instance behind Nginx is only justified if the first instance is CPU-bound; if it is blocked on SQLite, horizontal scaling makes contention worse, not better.

### 8.5 Storage and Bandwidth Model

| Item | Figure | Consequence |
| --- | --- | --- |
| Log growth at 220 rps, 1 KB per request | about 0.8 GB per hour, about 19 GB per day [DERIVED, consistent with DRAFT §18] | Rotation and sampling are mandatory before any soak test |
| Log growth at 60 rps | about 0.2 GB per hour, about 4.9 GB per day [DERIVED] | Fills a 500 MB journald cap in about 2.5 hours |
| Response bandwidth at 220 rps, 5 KB body | about 1.1 MB/s, about 8.8 Mbit/s [DERIVED] | Far below NAT capacity; NAT is not the bandwidth bottleneck |
| Guest disk budget | about 16.5 GB used of 40–50 GB [DERIVED] | Leaves room for test data and unexpected growth |
| Snapshot storage on host | about 9 GB for three deltas [DERIVED] | Host SSD is the real constraint on snapshot retention |
| Prometheus 15-day retention | about 0.4–0.5 GB [DERIVED] | Fits comfortably; retention is capped at 2 GB as a guardrail |

The binding storage constraint is not the guest disk but the host SSD: the 50 GB virtual disk plus snapshots plus Windows itself must fit. The capped test volume and the snapshot deletion rule exist to protect that constraint [DRAFT §3, §14].

### 8.6 Limit-Testing Feature Map

Each feature pushes one resource until the service objective breaks, then records the breaking point and recovery. One at a time, inside the VM, after a snapshot [DRAFT §16].

| Feature | Tool | Resource pushed | Stop condition | Evidence |
| --- | --- | --- | --- | --- |
| Breakpoint test | k6 `ramping-arrival-rate`, step every 2 min | CPU and downstream latency | p95 above 500 ms or errors above 1% | RPS at breach, latency curve |
| CPU ladder | `stress-ng` at 25, 50, 75, 100% | CPU | Latency at each step | Latency versus load table |
| Memory leak drill | Test endpoint that allocates and retains | Memory | OOM kill or `MemoryMax` breach | RSS curve, kill time, restart time |
| Connection exhaustion | k6 with slow clients against Nginx | File descriptors and sockets | Refused connections | `ss -s`, FD count, 429/503 rate |
| DB pool and lock stress | Concurrent writes, small pool | Database locks | Lock waits and timeouts | Wait events, error rate |
| Disk I/O and inode limit | `fio` on the capped volume; many small files | Disk IOPS and inodes | 85% full or I/O errors | IOPS, latency, inode usage |
| Network ceiling | `iperf3` host to VM; `tc netem` delay and loss | Virtual NIC and NAT | Throughput plateau or retries | Mbit/s, retransmits |
| Load shedding | In-flight limit returning 429 or 503 | Application concurrency | Good requests still meet target | Status distribution, p95 of accepted requests |
| Circuit breaker and queue | Fail or slow the database; queue slow jobs | Dependency latency | Queue drain time above target | Queue depth, drain time, open state |
| Scale-out comparison | 1, 2 and 4 workers or instances behind Nginx | CPU and architecture | Diminishing returns | Max RPS per setup |
| Soak and recovery | 60% of breakpoint for 8 h | Time | Memory or log growth, restarts | Growth curves, restart count |

---

## 10. Testing Architecture

### 10.1 Test Levels

| Level | Scope | Tooling | Environment | Entry criteria | Exit criteria | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| Unit | Input validation, business rules, log formatting | pytest | Local or VM | Code committed | All tests pass, coverage reported | JUnit XML, coverage report |
| API and integration | Endpoint contracts, error handling, dependency failure | pytest with HTTP client; Postman or Newman optional | VM | Unit tests pass | Valid and invalid requests return expected status; DB-unavailable path returns 503 | Test report, request/response samples |
| Smoke | Critical path after deploy, restart or recovery | `lab smoke` | VM | Service started | `/health` 200, `/ready` 200, one API call 200, TLS valid | Smoke log with timings |
| Load | Expected demand at 60% of breakpoint | k6 | VM, host generator | Baseline captured | p95 within objective, error rate below 1% | k6 summary, resource snapshots |
| Stress | Capacity limit | k6 | VM, host generator | Load test passed | First bottleneck identified, safe stop | Latency curve, RPS at breach |
| Spike | Burst behaviour | k6 | VM, host generator | Load test passed | Recovery within 60 s of burst end | Error and latency timeline |
| Soak | Long-duration stability | k6 | VM, host generator | Stress test passed | 8 h without restart, memory growth under 10% per hour | Resource trend, restart count, log growth |
| Resilience | Detection and recovery | Fault scripts, alert rules | VM with snapshot | Alert rules loaded | Failure detected, alert fired, recovery verified | Alert timestamps, recovery time, unit states |
| Security baseline | Exposure and configuration | Port scan, permission audit, patch report | VM | Phase 6 checklist ready | No unexpected open ports, no world-readable secrets, patches current | Checklist with command output |

Load, stress, spike and soak tests run against the local lab only, never against third-party targets [DRAFT §14]. The security baseline is a configuration test, not a penetration test.

### 10.2 Test Evidence and Gates

| Gate | When | Blocks | Artifact |
| --- | --- | --- | --- |
| Commit | Every push | Merge | Unit tests, secret scan |
| Deploy | Every release | Service start | Smoke test, config diff |
| Pre-experiment | Before fault injection | Experiment start | Snapshot ID, registry entry, stop condition |
| Post-experiment | After fault injection | Closing the experiment | Evidence bundle, recovery verification |
| Release | Phase completion | Phase exit | Test report, dashboard screenshots, runbook links |

Evidence is named by test ID and stored under `experiments/results/<test-id>/`. Each directory contains the workload definition, environment record, raw results and a conclusion. Large logs stay out of Git; a summary and a hash are committed instead [DRAFT §5].

---

## Proposed Additions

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