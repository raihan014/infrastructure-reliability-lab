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