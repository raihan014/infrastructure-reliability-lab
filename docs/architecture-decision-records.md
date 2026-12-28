# Architecture Decision Records

## Baseline Assumptions

#### Assumptions register

| ID | Assumption | Justification | Reversal cost |
| --- | --- | --- | --- |
| A1 | Application stack is Python 3.12 + FastAPI + Uvicorn [ASSUMPTION] | Draft allows any familiar stack and mentions Python tooling; FastAPI gives typed routes, Pydantic validation and pytest integration with two processes | Medium: rewrite the app, keep the architecture |
| A2 | Application binds `127.0.0.1:8000`; Nginx is the only public listener [ASSUMPTION] | Standard reverse-proxy pattern; prevents accidental direct access | Low |
| A3 | Host-only subnet is `192.168.56.0/24`, guest `192.168.56.10` [ASSUMPTION] | VirtualBox default range; deterministic runbooks | Low |
| A4 | NAT port forwards are host `127.0.0.1:8080 -> guest 80` and `127.0.0.1:8443 -> guest 443` [ASSUMPTION] | Avoids clashing with host services on 80/443 | Low |
| A5 | Hostname `lab-vm`, operator `labop`, app user `labapp` [ASSUMPTION] | Deterministic naming for scripts and runbooks | Low |
| A6 | Alert delivery is a small notifier script polling the Prometheus ALERTS API, with a maintenance flag file [ASSUMPTION] | Adds no daemon; delivers the draft's deduplication and silence requirements at near-zero memory | Medium: replace with Alertmanager at Phase 9 |
| A7 | TLS uses a lab-local CA and short-lived certificates issued by a script [ASSUMPTION] | No public domain; supports the certificate-expiry experiment | Low |
| A8 | Backups run daily at 02:00 VM time via systemd timer [ASSUMPTION] | Meets the 24 h RPO with a simple, inspectable mechanism | Low |

## Baseline ADRs

## 15. Architecture Decision Records

### ADR-001: systemd instead of Docker Compose for the MVP

| Field | Detail |
| --- | --- |
| Status | Accepted |
| Context | The draft allows either systemd or Docker Compose and asks for one choice [DRAFT §6, §7]. The VM has 4 GB RAM and 2 vCPU. |
| Decision | Run the application as a systemd unit with sandboxing; keep Compose as an option for Phase 9+ monitoring containers. |
| Alternatives | Docker Compose for everything; supervisord; manual process start |
| Consequences | Lower memory, direct exposure to units and journal, simpler rollback via symlink. No image-level reproducibility, so package versions must be pinned in documentation. |

### ADR-002: SQLite first, PostgreSQL later

| Field | Detail |
| --- | --- |
| Status | Accepted |
| Context | The draft specifies SQLite for the earliest MVP and PostgreSQL when database monitoring and failure scenarios are needed [DRAFT §6, §7]. |
| Decision | SQLite in WAL mode for Phases 1–6; PostgreSQL from Phase 7 with a connection pool. |
| Alternatives | PostgreSQL from day one; SQLite with a second writer process; a file-based store without SQL |
| Consequences | Near-zero footprint and simple backups, but a single-writer ceiling and no network database metrics until migration. The ceiling becomes a limit-test result rather than a surprise. |

### ADR-003: NAT plus host-only adapter

| Field | Detail |
| --- | --- |
| Status | Accepted |
| Context | The draft requires NAT initially and warns that NAT port forwarding can become the bottleneck for limit tests [DRAFT §3, §17]. |
| Decision | NAT for outbound updates and smoke tests; host-only adapter for SSH, dashboards and k6 limit tests. |
| Alternatives | Bridged networking; NAT only; two NAT adapters |
| Consequences | Two interfaces to firewall and document. The guest is never directly reachable from the LAN, and limit tests measure the application rather than the NAT engine. |

### ADR-004: Prometheus and Grafana footprint on a 4 GB VM

| Field | Detail |
| --- | --- |
| Status | Accepted |
| Context | The draft allocates about 700 MB to Prometheus and Grafana and warns that monitoring must not distort experiments [DRAFT §17]. |
| Decision | Add Node Exporter and Prometheus at Phase 4, Grafana immediately after; cap retention at 15 days and 2 GB; stop Grafana and Loki during CPU and memory experiments. |
| Alternatives | Grafana from day one; remote Prometheus on the host; no long-term metrics |
| Consequences | Dashboards arrive after the MVP. Memory stays near the budgeted figure, but dashboards must be few and refresh rates modest. |

### ADR-005: k6 on the host, not in the guest

| Field | Detail |
| --- | --- |
| Status | Accepted |
| Context | The draft requires that the load generator not steal VM CPU [DRAFT §17]. |
| Decision | Run k6 on Windows against the host-only adapter for limit tests and against the NAT forward for smoke tests. |
| Alternatives | k6 inside the guest; a second VM as generator; cloud load testing |
| Consequences | The guest's 2 vCPU are reserved for the workload. Host CPU becomes a shared variable that must be recorded with every result. |

### ADR-006: Log retention strategy

| Field | Detail |
| --- | --- |
| Status | Accepted |
| Context | At 220 rps and 1 KB per request, logs grow by about 19 GB per day [DERIVED, DRAFT §18]. The VM has 40–50 GB. |
| Decision | Cap journald at 500 MB, rotate Nginx and application logs daily with small retention, defer Loki to Phase 5 with a 7-day and 2 GB cap. |
| Alternatives | Loki from day one; ship all logs to the host; no rotation during experiments |
| Consequences | Log search is `journalctl` and `grep` until Phase 5. Retention is days, not months, which is acceptable for a lab whose evidence is curated into reports. |

### ADR-007: One application instance, two workers

| Field | Detail |
| --- | --- |
| Status | Accepted |
| Context | The draft's capacity model assumes two workers on 2 vCPU [DRAFT §18], and horizontal scaling is a Phase 8 comparison, not a starting design. |
| Decision | One Uvicorn process group with two workers behind Nginx; a second instance is introduced only for the scale-out measurement. |
| Alternatives | Two instances from day one; four workers; async workers |
| Consequences | Minimal blast radius and simplest recovery. The architecture cannot claim horizontal scalability until the Phase 8 comparison produces evidence. |

### ADR-008: Secrets in a permissioned environment file

| Field | Detail |
| --- | --- |
| Status | Accepted |
| Context | The draft requires that credentials stay out of source control and logs, and provides only an `.env.example` [DRAFT §5, §8.2]. There is no cloud account or multi-host trust boundary. |
| Decision | Secrets live in `/etc/lab/lab.env` with 0640 root:lab, are never committed, and are excluded from diagnostic bundles. |
| Alternatives | Docker secrets; HashiCorp Vault; systemd credentials; plaintext in unit files |
| Consequences | Simple and proportionate. Rotation is manual and documented; access is limited by filesystem permissions and sudo policy. |

---

## Proposed Additions

# Architecture Decision Records (ADRs)

<!-- [PRESERVE EXISTING BASELINE] Retain all original ADRs (ADR-001 through ADR-008) and Assumptions (A1 through A8) verbatim from repository. -->

## ADR-009: Autonomy Tier and Human-Oversight Policy `[PROPOSED]`

- **Decision:** Classify the lab security agent at **Tier 2 (Constrained Autonomy)** per the CSA Agentic NIST AI RMF Profile, enforcing autonomous read-only monitoring/triage, pre-approved reversible containment only via explicit allow-list with TTL auto-expiry, and mandatory human approval (`--yes`) for all destructive or privileged actions.
- **Context:** Unconstrained autonomy risks Excessive Agency (LLM06:2025), Rogue Agents (ASI10), and cascading failures (ASI08). Conversely, requiring human approval for every read/triage step forfeits MTTR benefits observed in controlled agentic IR evaluations (e.g., 88% faster analysis in Phase 1 read-only AI-assisted triage). Because human-approval fatigue erodes oversight—a vendor-reported study (Claude blog, Aug 2026; $n = 1,053$) observed only 13.6% detection of disguised dangerous commands, falling to about 5% after 50 prompts—human review must be paired with deterministic policy bounds and emergency shutdown (Govern 1.7).
- **Consequences:**
  - *Positive:* Bounded blast radius, auditable incident receipts for both escalated and suppressed alerts, and a clean evidence-based path to adjust autonomy after Phases 7–8.
  - *Negative:* Higher MTTR for novel destructive containment than Tier 3/4 automation; requires maintaining explicit action-tier definitions and running shutdown drills.
- **Rollback/Stop:** Set `AGENT_MODE=read_only` in `/etc/lab/lab.env` (dry-run compatible config change) or run `systemctl stop lab-agent`; rollback via `docs/deployment-and-rollback.md`.

## ADR-010: Tool-Use Allow-List and Deny-by-Default Egress `[PROPOSED]`

- **Decision:** Implement an explicit, root-owned tool allow-list (read-only wrappers only in MVP; no open-ended shell/URL tools) paired with host-level deny-by-default egress via UFW/systemd sandbox restrictions rather than relying on in-prompt instructions or a service mesh.
- **Context:** OWASP LLM06:2025 and ASI02 explain how over-broad tools turn prompt injection into real system compromise. NIST SP 800-207 requires explicit verification at a policy enforcement point outside the untrusted execution context, because hijacked agent code will not honor self-enforced checks. Service meshes and external egress proxies with Vault/KMS attestation exceed the 4 GB VM budget (`[DEFERRED — out of lab scope]`).
- **Consequences:**
  - *Positive:* Eliminates arbitrary command execution (ASI05) via prompt injection and enforces least agency (ASI02) using low-overhead OS primitives (UFW, systemd, Unix permissions).
  - *Negative:* Every new agent capability requires an explicit policy update, unit test, and dry-run check before deployment.
- **Rollback/Stop:** Revert the tool-policy file from the Git-pinned release (independent of API code rollback) and reload the unit; stop condition: any denied egress or tool-policy violation triggers `LabAgentPolicyViolation`.

## ADR-011: Local-Only Inference for Agent Reasoning (No External LLM Calls in MVP) `[PROPOSED]`

- **Decision:** Prohibit external cloud LLM API calls in the MVP; restrict any LLM-based alert enrichment to optional, local-only CPU inference using a small quantized model (1B–1.5B `Q4_K_M`, ~0.8–1.2 GB), with deterministic rule-based triage serving as the always-on fallback.
- **Context:** Sending raw server logs, internal IPs (`192.168.56.10`), or HTTP headers to external SaaS LLM endpoints conflicts with the lab's non-public-exposure posture and introduces secret-leakage risk (LLM02:2025), third-party supply-chain dependency (ASI04), and unbounded cost (LLM10:2025). Local small models fit within the 4 GB envelope only when memory-budgeted and invoked asynchronously rather than inline on the FastAPI request path.
- **Consequences:**
  - *Positive:* Zero external data egress, zero API token cost, reproducible offline testing, and resilient fallback if the model daemon crashes or OOMs.
  - *Negative:* Lower reasoning and tool-calling accuracy than frontier cloud models (`llama3.2:1b` selected the correct tool 24/39 times, or 61.5%, in a 4-vCPU practitioner benchmark) and ~2–5+ tokens/s CPU latency.
- **Deferred Alternatives:** Cloud LLMs, vLLM clusters, GPU passthrough, and Ollama multi-model serving (`[DEFERRED — out of lab scope]`).