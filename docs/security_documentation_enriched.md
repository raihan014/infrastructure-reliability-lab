# Security

<!-- [PRESERVE EXISTING BASELINE] Retain all original sections verbatim from repository: Account matrix; SSH directives; UFW rules; Rate limits; Backup schedule. -->

## Governance & Threat Model `[SYNTHESIS]`

Mapping existing lab controls against NIST AI RMF (1.0 + CLTC/CSA Agentic Extensions), OWASP LLM Top 10 (2025) / Agentic Top 10 (2026), and MITRE ATLAS (2025–2026):

| Lab Control (Existing) | Framework Control Mapping | Threat / Risk Addressed | Status & Residual Gap / Mitigation `[PROPOSED]` |
| :--- | :--- | :--- | :--- |
| Least-privilege accounts (`labapp`) & `/etc/lab/lab.env` (`0640 root:lab`) | NIST AI RMF GOVERN 2.1; OWASP LLM06:2025, ASI03; SP 800-207 Tenet 3 | Identity & privilege abuse; credential leakage | **Satisfied (baseline).** Gap: no short-lived per-request token rotation (`[DEFERRED — out of lab scope]` — requires Vault/KMS). Mitigation `[PROPOSED]`: scope `labapp` DB role to read-only tables for triage views. |
| UFW host firewall + host-only bind (`192.168.56.10`) | NIST SP 800-53 SC-7(5) / SP 800-207 egress control; ATLAS Exfiltration via Tool Invocation | Unauthorized outbound C2 / data exfiltration | **Partial.** Gap: verify explicit outbound deny-by-default rules for `labapp` UID (`iptables`/`ufw` output rule) so agent cannot reach NAT internet (`enp0s3`) `[PROPOSED]`. |
| Nginx rate limits (`:80/:443`) | OWASP LLM10:2025 Unbounded Consumption; ASI08 Cascading Failures | Request flooding, CPU/RAM exhaustion, retry storms | **Partial.** Gap: Nginx limits client-to-API traffic, not agent-to-tool call loops. Mitigation `[PROPOSED]`: add per-minute tool-call cap and circuit breaker in agent runner. |
| Stop conditions + S0/S1/S2 snapshots + dry-run/`--yes` | NIST AI RMF GOVERN 1.7, MANAGE 2.4; CLTC tiered thresholds | Rogue agent (ASI10), irreversible destructive error | **Satisfied (procedural).** Gap `[PROPOSED]`: schedule a timed manual kill-switch drill recording time-to-halt. |
| JSON structured logs & Loki (Phase 5+) | NIST AI RMF MEASURE 1.1/3.2; ATLAS runtime detection | Lack of decision-level auditability | **Partial.** Gap `[PROPOSED]`: add decision-level fields (`agent_id`, `tool_name`, `policy_result`, `context_version`, `approval_ref`). |

### Priority Agent-Specific Threats

1. **Indirect prompt injection via logs and HTTP headers (LLM01:2025 / ASI01 / AML.T0051):** Attackers embed instructions in `User-Agent`, `X-Forwarded-For`, request bodies, or SSH auth usernames that the agent ingests during triage. *Mitigation `[PROPOSED]`:* Strip control characters, truncate field lengths prior to prompt assembly, place untrusted strings inside explicitly delimited data blocks (never concatenated into system instructions), and validate all LLM output against a strict JSON schema before alerting.
2. **Excessive agency via over-broad tool permissions (LLM06:2025 / ASI02 / ASI05):** Over-broad permissions turn hallucinations or injections into RCE or data loss when agents hold shell access, write access to `/etc/lab/`, or unrestricted DB rights. *Mitigation:* Separate read-only diagnostic tools from mutating tools, prohibit arbitrary shell strings, keep policy files root-owned (`0644 root:root`), and require human `--yes` confirmation for mutations.
3. **Human-agent trust exploitation (ASI09):** Fluent, confident false-positive verdicts can lull operators into approving harmful commands or muting real alerts. *Mitigation `[PROPOSED]`:* Every triage receipt must surface raw evidence fields, the matched policy rule ID, and exact command diffs rather than prose confidence alone.

## Agentic Zero Trust `[SYNTHESIS]`

Translating NIST SP 800-207 onto single-VM primitives (without service mesh, hardware TEE attestation, or KMS):

| Zero Trust Principle | Lab Primitive Implementation | Infeasible on 4 GB RAM (`[DEFERRED — out of lab scope]`) |
| :--- | :--- | :--- |
| **Verify Explicitly (Unique Non-Human Identity)** | Dedicated OS user (`labapp`, no login shell) separate from operator account; distinct DB role for agent reads | Hardware TPM/TEE attestation and signed build provenance documents |
| **Least Privilege & Task Scoping** | systemd sandboxing (`NoNewPrivileges=true`, `ProtectSystem=strict`, `ProtectHome=true`, `PrivateTmp=true`, `RestrictAddressFamilies=AF_INET AF_UNIX`); root-owned read-only tool allow-list | Dynamic per-request OAuth token brokering via external IdP/KMS |
| **Deny-by-Default Egress & Microsegmentation** | Loopback binds (`127.0.0.1`) for API/Loki/DB/exporters; host-only (`192.168.56.10`) for Prometheus/Grafana; UFW outbound deny rule for `labapp` UID except explicit local targets | Envoy/Istio service mesh or dedicated inline ML egress proxy container |
| **Continuous Verification & Assume Breach** | Immutable releases, append-only JSON audit logs, S0/S1/S2 VM snapshots, non-AI deterministic fallback | Cross-cluster HA SIEM/SOAR correlation |

## CIS-Aligned Control Mapping (Ubuntu 24.04 LTS) `[SYNTHESIS]`

Aligned with the CIS Ubuntu Linux 24.04 LTS Benchmark v1.0.0 (Level 1 Server subset). Note that CIS now publishes v2.0.0 and Tenable marks its v1.0.0 Level 1 Server audit file deprecated; re-baseline against v2.0.0 during the Phase 6 security audit. Before altering SSH or PAM configuration, keep a VirtualBox console session open, validate with `sshd -t`, and confirm snapshot `S0` exists for rollback (dry-run review + rollback path in `docs/deployment-and-rollback.md`).

| CIS Recommendation (v1.0.0 Section) | Current Lab Control | Status | Rationale |
| :--- | :--- | :--- | :--- |
| `1.1.1.x` Disable unused filesystem kernel modules (`cramfs`, `freevxfs`, `hfs`, `jffs2`, `usb-storage`) | Default Ubuntu 24.04 VM modules | Deferred `[PROPOSED]` | Low lockout risk; blacklist in `/etc/modprobe.d/` during Phase 6 hardening audit. |
| `1.1.2.x` Restrictive mount options (`nodev,nosuid,noexec`) on `/tmp`, `/var/tmp`, `/dev/shm` | Single dynamic 40–50 GB VM disk | Partial | Separate partitions may not exist on a dynamic lab disk; apply `nodev,nosuid,noexec` to `/dev/shm` and `/tmp` where compatible with Python/Uvicorn execution. |
| `1.3.1.x` AppArmor installed and profiles enforced | Default Ubuntu 24.04 AppArmor | Partial | Verify `aa-status` in Phase 6; keep bundled profiles enforced; custom `labapp` profile optional (systemd sandboxing covers core isolation). |
| `1.5.x` Process hardening (`kernel.randomize_va_space=2`, `ptrace_scope`, core dump limits) | OS defaults | Satisfied / Verify | Confirm via `sysctl` in Phase 6; low overhead, zero lockout risk. |
| `2.2.x` Remove unnecessary clients/services (`telnet`, `ftp`, unused DNS) | Minimal Ubuntu Server 24.04 install | Satisfied | Minimal attack surface aligns with non-goals. |
| `4.x / 6.x` `auditd` rules (`-e 2` immutable) & `journald` compression / `rsyslog` permissions | `journald` + Loki (Phase 5+) | Partial | Add lightweight `auditd` rules for `/etc/sudoers`, `/etc/passwd`, `/etc/shadow`, and `/etc/lab/lab.env` in Phase 6; skip full-disk AIDE initialization (`usg fix` can stall 90+ min on small VMs). |
| `5.1.x / 5.2.x` SSH hardening (`PermitRootLogin no`, `PasswordAuthentication no`, `X11Forwarding no`, `MaxAuthTries 3`, `AllowTcpForwarding no`, `ClientAliveInterval 300`) | Phase 2 SSH hardening | Satisfied | Place in `/etc/ssh/sshd_config.d/00-lab.conf` (first match wins over `50-cloud-init.conf`); verify a second session before closing the first. |
| `5.3.x / 5.4.x` Password policy (`pam_pwquality minlen=14, minclass=3`, `pam_pwhistory`, `chage` aging) | Key-only SSH + local sudo password | Partial `[PROPOSED]` | Configure `libpam-pwquality` for the interactive operator account only; exempt non-login service accounts (`chage --maxdays -1`) to prevent service expiration. |
| USG Automation (`usg audit cis_level1_server` with tailored XML) | Manual checklist | Deferred `[PROPOSED]` | Ubuntu Pro is free for 5 machines or fewer; optional Phase 6 audit-only pass (do not run `usg fix` unattended without tailoring out `aide_build_database` and desktop checks). |