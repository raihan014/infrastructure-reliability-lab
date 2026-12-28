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