# Phases and Definition of Done

## Baseline

## 12. Phased Implementation Architecture

The draft defines eleven phases [DRAFT §12]. The table shows what exists at each phase, what is added, how the architecture changes and what the exit condition proves.

| Phase | Components present | Added in this phase | Architecture change | Exit condition |
| --- | --- | --- | --- | --- |
| 0. Repository | None in the VM | Repository, README, scope, architecture, issue board, safety policy | Version-controlled plan; no runtime yet | Plan committed and reviewed [DRAFT §12] |
| 1. MVP | Application only, on the developer machine | REST API, `/health`, structured logs, unit and API tests | Application layer exists standalone | MVP runs locally and tests pass |
| 2. Ubuntu sandbox | Ubuntu Server in VirtualBox | VM, updates, operator account, SSH hardening, firewall baseline, snapshot S0 | OS and host layers exist; nothing is deployed yet | Clean VM with snapshot and documented settings |
| 3. Deploy | Ubuntu, systemd, application, optional Nginx | `lab-api.service`, release layout, Nginx site, smoke test, snapshot S1 | Deployment and edge layers appear; the service is reachable from the host | Reproducible deployment and passing smoke test |
| 4. Monitoring | Above plus Node Exporter, Prometheus, Grafana | Scrape configs, alert rules, two dashboards, notifier | Observability layer appears; alerts become possible | Metrics dashboard and initial alerts working |
| 5. Log analysis | Above plus journald parsing and diagnostics | Log schema enforcement, diagnostic bundle, traffic report | Log pipeline becomes a product rather than a by-product | Searchable evidence and traffic report |
| 6. Security baseline | Above plus firewall review, least privilege, backups | Sudoers policy, secrets handling, patch process, restore drill | Security controls are evidenced rather than assumed | Security checklist with evidence and a passing restore |
| 7. Failure tests | Above plus fault scripts | Bounded crash, resource, disk and network experiments | Failure matrix is validated; recovery paths are measured | Failure matrix and recovery runbooks |
| 8. Performance | Above plus k6, stress-ng, fio, iperf3, tc | Baseline, load profiles, breakpoint ladder, scaling comparison | Performance becomes measurable; capacity model is replaced by results | Repeatable performance report |
| 9. QoL automation | Above plus `lab` CLI and registry | Preflight, health overview, incident timeline, maintenance mode, config diff | Operator layer consolidates the other layers | Operator-friendly workflow demonstrated |
| 10. Portfolio | All of the above | Clean documentation, screenshots, dashboards, postmortems | Architecture is documented and reproducible by a stranger | Public repository with no secrets or private data |

The architecture changes character twice. Between Phase 3 and Phase 4 it gains a control plane that can observe the workload. Between Phase 7 and Phase 8 it gains the ability to explain and predict its own limits. Everything before Phase 3 is deliberately boring: one process, one port, one log stream.

---

## 16. Definition of Done for the Architecture

The architecture itself is done when every statement below is true and evidenced, independent of whether the implementation is complete.

| # | Criterion | Evidence |
| --- | --- | --- |
| 1 | Every component traces to a draft section or carries an `[ASSUMPTION]` tag | Traceability table in section 3.1 |
| 2 | Every layer has a purpose, components, interfaces, data flows, failure modes and deferred scope | Section 2 |
| 3 | Every draft failure scenario has a simulation, symptom, detection, recovery, evidence and stop condition | Section 7.2 and 7.3 |
| 4 | Every QoL feature in the draft has an owner, interface, priority and acceptance criterion | Section 9.1 |
| 5 | Every limit-testing feature in the draft has a tool, stop condition and evidence artifact | Section 8.6 |
| 6 | The resource envelope is respected at every phase, and any design that would exceed it is rejected with a staged alternative | Section 2.10 |
| 7 | MVP scope excludes Grafana, Loki, PostgreSQL and tracing | Section 12 and ADR-004 |
| 8 | All diagrams render as valid Mermaid | Section 13 |
| 9 | All ports, paths and service names are consistent across sections | Sections 4.2 and 4.3 |
| 10 | Security scope states what is out of scope and makes no hacker-proof or failure-proof claim | Section 6.9 |
| 11 | Hardware failures are explicitly described as simulated symptoms | Section 7.5 |
| 12 | Every decision has an ADR with alternatives and consequences | Section 15 |
| 13 | Derived numbers are reproducible from the draft figures | Calculation notes in sections 2.10 and 8.5 |
| 14 | A one-page summary exists and matches the body | Section 17 |

---

## Proposed Additions

# Phases and Definition of Done

<!-- [PRESERVE EXISTING BASELINE] Retain all original sections verbatim from repository: Phases 0–10 list; Architecture DoD checklist. -->

## Agentic Governance & Resilience DoD Additions (Phases 9–10) `[PROPOSED]`

Add these verifiable exit criteria before declaring the autonomous security agent lab complete (mapped to NIST AI RMF, OWASP Agentic Top 10, SRE postmortem discipline, and SVCC 2026 evaluation methodology):

- [ ] **Autonomy tier formally documented:** Tier 2 (Constrained Autonomy) scope, continuous vs. escalated vs. stopped action matrix, and emergency kill-switch owner recorded in `AGENTS.md` and `ADR-009`.
- [ ] **Tool allow-list enforced and adversarially tested:** Root-owned policy verified outside `labapp` write access; negative tests confirm arbitrary shell/URL calls and out-of-policy egress fail closed (LLM06:2025, ASI02, `ADR-010`).
- [ ] **Local-only / offline inference boundary verified:** Zero outbound calls to external LLM APIs observed during triage runs (`ADR-011`); deterministic rule-only fallback verified when local model is stopped (F11).
- [ ] **Kill-switch & dead-man-switch drill completed:** Timed drill proving `systemctl stop lab-agent` / `AGENT_MODE=read_only` halts actions cleanly (Govern 1.7) and stopping Prometheus triggers the Windows-host `Watchdog` silence alert (F14).
- [ ] **Behavioral-drift baseline recorded:** Baseline `agent_tool_calls_total`, `agent_decision_latency_seconds`, `agent_autonomy_escalations_total`, and golden-set false-positive rate recorded with repeatable raw alert artifacts (echoing SVCC 2026 reproducibility).
- [ ] **Agent incident postmortem completed:** At least one reviewed, blameless lesson record covering an F11–F14 simulation (or real near miss) published under `docs/postmortems/` with prioritized P1/P2 system action items tracked to closure.
- [ ] **Independent policy/prompt rollback tested:** Verified dry-run + live symlink rollback of `/opt/lab/agent-policy/current` without restarting FastAPI or corrupting SQLite/PostgreSQL.