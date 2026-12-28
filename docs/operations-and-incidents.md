# Operations and Incidents

## Baseline

## 11. Incident Response Architecture

### 11.1 Nine-Step Workflow

The draft defines nine steps [DRAFT §11]. Each is mapped to components, data sources and a concrete operator action.

| Step | Inputs | Components | Data sources | Operator action | Output |
| --- | --- | --- | --- | --- | --- |
| 1. Detect | Alert or user-visible symptom | Prometheus, notifier, Nginx | Alert payload, access log, health overview | Acknowledge, open an incident ID | Incident record with timestamp |
| 2. Triage | Incident record | Health overview, dashboards | Metrics, unit states, recent deployments | Classify severity, scope and affected components; declare maintenance if planned | Severity, scope, initial impact |
| 3. Preserve evidence | Incident ID | Journald, Prometheus, Nginx, deploy log | Logs, metric snapshots, request IDs, release IDs | Run `lab diagnostics --incident <id>` | Evidence bundle and manifest |
| 4. Form hypotheses | Evidence bundle | Runbooks, knowledge base | Prior incidents, dependency map | List two or three ranked hypotheses | Hypothesis list |
| 5. Test hypotheses | Hypotheses | Prometheus queries, log search | Correlated metrics and logs | Query independent signals; reject or confirm each hypothesis | Confirmed cause or next hypothesis |
| 6. Mitigate | Confirmed cause | Nginx, application, systemd, data layer | Live metrics | Apply one action: rate limit, rollback, restart, fail over, scale, or disable a feature | Mitigation action and timestamp |
| 7. Verify | Mitigation applied | Smoke tests, k6 check | Health, readiness, latency | Run `lab smoke` and a short load check | Verification result |
| 8. Analyse | Incident record | Postmortem template | Timeline, evidence, measurements | Write root cause, contributing factors and detection gaps | Postmortem document |
| 9. Prevent | Postmortem | Alerts, tests, automation | Gap list | Add alerts, tests, automation or design changes; track as issues | Prevention actions with owners |

### 11.2 Evidence Bundle

The diagnostic bundle produced in step 3 contains:

- The last 30 minutes of journald for `lab-api`, `nginx`, `prometheus` and the kernel.
- Nginx access and error log excerpts with request IDs.
- Prometheus alert history and a snapshot of key series at the incident window.
- Unit states, restart counts, boot time and `systemd-analyze` output.
- Deployment history and the configuration hash manifest.
- `df -h`, `df -i`, `free -h`, `ss -s` and `ip -s link` output.
- A manifest listing every file with its SHA-256, and a statement of what was deliberately excluded.

Secrets are excluded by construction and the bundle is scanned before it leaves the VM [ASSUMPTION].

### 11.3 Roles and Handoffs

| Role | Responsibility | Handoff |
| --- | --- | --- |
| Operator (single person in this lab) | Detect, triage, mitigate, verify, write the postmortem | Hands the postmortem to the reviewer |
| Reviewer (future, or the same person after a pause) | Challenge the root cause and the prevention actions | Approves or returns the postmortem |
| Project owner | Accepts residual risk and approves architecture changes | Records decisions as ADRs |

The single-operator reality is why the workflow emphasizes evidence preservation before mitigation: there is no second person to reconstruct what happened afterwards.
---

## Proposed Additions

# Operations and Incidents

<!-- [PRESERVE EXISTING BASELINE] Retain all original sections verbatim from repository: lab CLI commands; 9-step incident workflow. -->

## Incident Classification: Agent-Caused vs. Agent-Observed `[PROPOSED]`

Tag every incident record with exactly one primary origin so reliability metrics and security-detection metrics stay separated `[SYNTHESIS]`:

- **Agent-Caused:** The security agent triggers degradation, a policy violation, false suppression, credential exhaustion, a restart loop (F11–F14), or unwanted mutation (LLM06:2025 / ASI02 / ASI08 / ASI10). *Always triggers a postmortem.*
- **Agent-Observed:** External faults, attack simulations, or service degradations that the agent detects and triages, evaluated via MTTD, MTTA, MTTR, precision, false-positive rate, and completeness of the incident receipt.

## Incident Record vs. Lesson Record `[SYNTHESIS]`

Drawing on Google SRE Workbook postmortem practices, separate the raw factual ledger from the reusable learning artifact:

| Artifact | Purpose | Lifetime / Audience | Required Fields |
| :--- | :--- | :--- | :--- |
| **Incident Record** | Immutable factual ledger of what happened during a single event (including "agent decided not to page" receipts) | Permanent audit/portfolio artifact; sanitized (<50 MB, zero secrets) | Incident ID, origin (`agent-caused`/`agent-observed`), UTC timestamps (detect/ack/mitigate/resolve), SLI/SLO impact, linked F* ID, exact commands executed, evidence bundle hash |
| **Lesson Record (Postmortem)** | Blameless systemic analysis of why the system allowed it and what changes prevent recurrence | Reviewed before closing; drives backlog tickets (P0/P1/P2) and rule/prompt updates | Trigger, contributing causes (5 Whys), detection gap, what worked/failed, owned prioritized action items, follow-up verification date |

## Blameless Postmortem Template `[PROPOSED]`

Adapted from the Google SRE Book and Workbook template for single-operator and portfolio review:

```markdown
# Postmortem: [INC-YYYY-MM-DD-NN] — Short Descriptive Title

- **Date / UTC Window:** YYYY-MM-DD HH:MM–HH:MM UTC
- **Origin Tag:** `agent-caused` | `agent-observed`
- **Severity / Trigger:** user/SLO impact | data loss | rollback/intervention | slow resolution | monitoring failure
- **Single Accountable Owner:** [Name/Handle]
- **Status:** Draft | Reviewed | Closed (all P0/P1 actions linked)
- **Related IDs:** F-card: `F__` | ADR: `ADR-___` | Evidence Bundle: `path/sha256` (<50 MB, secret-scanned)

## Summary
One paragraph: what degraded, for whom, how long, and how it was resolved (system-focused, no personal blame).

## Impact (Quantitative)
- **MTTD / MTTA / MTTR:** __ min / __ min / __ min
- **SLI/SLO Breached:** e.g., API error ratio __%, p95 latency __ ms, agent tool timeout count __
- **False Positive / False Negative Note:** (if security alert)

## Trigger & Contributing Causes
- **Trigger:** Immediate event that initiated the failure.
- **Systemic Factors:** Why existing controls allowed it (e.g., missing `for:` clause, unbounded retry, prompt/data boundary gap, missing `Watchdog` check).

## Detection & Response Evaluation
- What alerted? Did `Watchdog` / metamonitoring fire?
- Did `--dry-run`, rollback, and kill switch work as expected?

## Timeline (UTC)
| Time (UTC) | Event / Observation / Action |
| :--- | :--- |
| HH:MM | First anomaly / alert fired |
| HH:MM | Agent triage receipt emitted (or missed) |
| HH:MM | Mitigation / rollback applied |
| HH:MM | Service recovered & verified |

## Prioritized Action Items (System Improvements Only)
| ID | Priority | Concrete System Action | Owner | Tracking Issue | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| AI-1 | P1 | e.g., Add hard timeout + rule-only fallback to tool wrapper | ... | ... | Open |
| AI-2 | P2 | e.g., Update golden eval set with prompt-injection log sample | ... | ... | Open |
```