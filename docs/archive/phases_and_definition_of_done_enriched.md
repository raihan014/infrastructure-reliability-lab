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