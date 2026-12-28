# Deployment and Rollback

<!-- [PRESERVE EXISTING BASELINE] Retain all original sections verbatim from repository: Snapshot table (S0 / S1 / S2); Rollback matrix (config / release / data / VM). -->

## Independent Agent Policy, Prompt & Model Rollback Level `[PROPOSED]`

Following NIST AI RMF MANAGE 2.4 / 4.1 and versioned-procedure practices—where agent behavior changes are versioned and reversed independently of API code or model weights—add a fifth rollback level alongside config, release, data, and VM:

| Rollback Level | What Changes | Versioned Artifact | Dry-Run Check | Rollback Command / Procedure | Verification & Stop Condition |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Agent Policy / Prompt / Model Rollback** (independent of API release) | Tool allow-list JSON/YAML, system prompt template, triage threshold rules, optional local model tag (e.g., `llama3.2:1b-instruct-q4_K_M`) | Git-tracked release tag under `/opt/lab/agent-policy/vX.Y.Z` (symlinked read-only to `current`, root-owned) | `sudo lab agent policy-rollback --target vX.Y.Z --dry-run` (validates schema, tool allow-list diff, hash, and model presence) | Repoint `/opt/lab/agent-policy/current` symlink to previous verified tag (`--yes` required if live mutating mode active); run `sudo systemctl reload lab-agent` (API `/health` process remains untouched) | Run 1-min golden triage check (`agent_tool_calls_total{outcome="denied"} == 0` for valid fixtures; policy violation tests remain blocked). **Stop:** if policy schema fails validation or unit fails to start twice, force `AGENT_MODE=read_only` and escalate to Release / S1 / S2 rollback. |

Changing prompt text or tool allow-lists never requires DB schema migrations or FastAPI worker restarts. Every rollback writes an immutable record into the Phase 9 experiment/change registry capturing old hash, new hash, reason, operator, and UTC timestamp.