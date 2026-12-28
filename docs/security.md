# Security

## Baseline

## 6. Security Architecture

### 6.1 Asset and Port Inventory

| Asset | Location | Exposure | Protection |
| --- | --- | --- | --- |
| SSH access | Guest port 22 | Host-only subnet | Key-only authentication, `AllowUsers`, failed-login alerting |
| Grafana and Prometheus | Ports 3000 and 9090 | Host-only subnet | Bound to host-only address, firewall, admin credentials in `grafana.env` |
| Nginx entry point | Ports 80 and 443 | Host via NAT forward | Rate limits, size limits, TLS, no admin paths |
| Application | Port 8000 | Loopback only | Not reachable from outside the VM |
| SQLite database | `/var/lib/lab/lab.db` | Filesystem | `labapp` ownership, 0750 directory, backup |
| Secrets | `/etc/lab/lab.env` | Filesystem | 0640 root:lab, excluded from Git and from diagnostic bundles |
| TLS private key | `/etc/lab/tls/` | Filesystem | 0700 root, short validity, reissuable |
| Backups | `/var/backups/lab/` | Filesystem | 0700 root, integrity checked, restore-tested |
| Git repository | GitHub | Public or private per owner choice | Secret scanning, no VM images or logs [DRAFT §5] |
| VM disk image and snapshots | Windows host SSD | Host filesystem | Full-disk encryption on the host [ASSUMPTION], no secrets beyond the SSH key |

### 6.2 Least Privilege Model

| Account | Role | Permissions | Explicitly denied |
| --- | --- | --- | --- |
| `labop` | Operator | SSH login; sudo for `systemctl restart lab-api`, `systemctl status`, `journalctl`, `/usr/local/bin/lab` | Root shell, arbitrary package installation, editing `/etc/lab/lab.env` without sudo |
| `labadmin` | Setup and maintenance | SSH key login; full sudo with password; used for installs, unit, Nginx and firewall changes | Daily operation, running services |
| `labapp` | Application | Owns `/var/lib/lab`, reads `/etc/lab/lab.env`, writes `/var/log/lab` | Login shell, sudo, reading TLS private keys, writing `/opt/lab/releases` |
| `www-data` | Nginx | Reads certificates, writes Nginx logs | Reading `/var/lib/lab`, sudo |
| `prometheus` | Metrics | Reads its data directory, scrapes loopback endpoints | Shell, sudo, reading application secrets |
| `node_exporter` | Metrics | Reads `/proc` and `/sys`, writes textfile directory | Shell, sudo, writing elsewhere |

Sudo is command-scoped rather than blanket. The operator cannot edit the environment file directly; a privileged helper script with an audit log performs that change [ASSUMPTION]. This is more restrictive than a typical home lab and is deliberate: the draft requires restricted sudo and minimal file permissions [DRAFT §8.2].

### 6.3 SSH Hardening and Failed-Login Monitoring

| Control | Setting | Why |
| --- | --- | --- |
| Root login | `PermitRootLogin no` | Removes the highest-value account from network reach |
| Password authentication | `PasswordAuthentication no` | Keys only; no brute-force surface |
| Keyboard-interactive | `KbdInteractiveAuthentication no` | Prevents fallback to PAM passwords |
| Allowed users | `AllowUsers labop@192.168.56.* labadmin@192.168.56.*` | Binds both accounts to the host-only network |
| Attempt limits | `MaxAuthTries 3`, `LoginGraceTime 20` | Slows guessing and limits held connections |
| Forwarding | `X11Forwarding no`, `AllowTcpForwarding no` | Grafana is reached over host-only, so tunnels are unnecessary |
| Session timeout | `ClientAliveInterval 300`, `ClientAliveCountMax 2` | Closes abandoned sessions |
| Monitoring | journald parser increments `lab_ssh_failed_logins_total` | Feeds `LabSshBruteForce` |

Failed-login monitoring reads `journalctl -u ssh` on a timer, counts failures by source address, and exports the counter to the textfile collector. Fail2ban is an acceptable optional replacement, but it adds a daemon and a ruleset for a threat that is already blocked by key-only authentication on a private interface [ASSUMPTION].

### 6.4 Host Firewall Rules

| # | Direction | Interface | Port | Source | Purpose |
| --- | --- | --- | --- | --- | --- |
| 1 | In | `enp0s8` | 22 | `192.168.56.0/24` | Operator SSH |
| 2 | In | `enp0s8` | 80, 443 | `192.168.56.0/24` | k6 limit tests over host-only |
| 3 | In | `enp0s8` | 3000, 9090 | `192.168.56.0/24` | Grafana and Prometheus for the operator |
| 4 | In | `enp0s3` | 80, 443 | `10.0.2.2` | NAT-forwarded HTTP from the host |
| 5 | In | Any | Any | Any | Deny and log |
| 6 | Out | Any | 53, 80, 443, and 123/udp | Any | DNS, package updates and time sync |

Rules 3 and 4 keep the draft's requirement that admin and monitoring interfaces stay private [DRAFT §8.2]. The default deny with logging is what turns a misconfiguration into a detectable event rather than a silent exposure. `ufw` is the front end; the rendered `nft` ruleset is captured in the config baseline so drift is visible.

### 6.5 Secrets Hygiene and Patch Tracking

| Control | Implementation | Evidence |
| --- | --- | --- |
| No secrets in Git | `.gitignore` excludes `.env`, keys, VM images and large logs [DRAFT §5]; pre-commit secret scan [ASSUMPTION] | Clean scan report in Phase 0 |
| Placeholder template | `.env.example` with names only | Repository inspection |
| File permissions | `/etc/lab/lab.env` 0640 root:lab | `stat` output in the security checklist |
| Log redaction | Application redacts `Authorization`, cookies and secret fields before logging | Log sample review |
| Diagnostic bundle | Secrets are excluded and the bundle is scanned before export | Bundle manifest |
| Patch currency | `unattended-upgrades` for security updates; weekly `apt list --upgradable` report | Update log |
| Dependency tracking | Pinned dependencies, `pip-audit` in the test pipeline, monthly review | Audit report |

### 6.6 Rate Limiting and Request Limits

| Control | Setting | Layer | Effect |
| --- | --- | --- | --- |
| Request rate | `limit_req_zone $limit_key zone=perip:10m rate=10r/s`, burst 20, `nodelay`, `limit_req_status 429` | Nginx | One client cannot consume the whole application budget |
| Concurrent connections | `limit_conn_zone $limit_key zone=connperip:10m`, limit 20, `limit_conn_status 429` | Nginx | Connection-exhaustion resistance |
| Request body | `client_max_body_size 64k` | Nginx | Blocks memory and disk abuse |
| Header size | `large_client_header_buffers 4 8k` | Nginx | Bounds header parsing |
| Timeouts | `client_body_timeout 10s`, `send_timeout 10s`, `proxy_connect_timeout 3s`, `proxy_read_timeout 10s` | Nginx | Prevents slow-client resource pinning |
| Response limit | Application caps result sets at 100 rows | Application | Prevents accidental large responses |

The key is empty, and therefore unlimited, for loopback and for the k6 host during capacity runs:

```nginx
geo $limited { default 1; 127.0.0.1 0; 192.168.56.1 0; }
map $limited $limit_key { 0 ""; 1 $binary_remote_addr; }
```

Remove the `192.168.56.1` entry when testing the rate limit, connection limits or load shedding, and record its state with every result.

Rate limiting is tested explicitly: the Phase 8 connection-exhaustion experiment raises concurrency until 429 or 503 appears, and the load-shedding test checks that good requests still meet the latency objective while excess requests are rejected [DRAFT §16].

### 6.7 Audit Logging and Integrity Checks

| Mechanism | What it records | Review cadence |
| --- | --- | --- |
| journald persistent storage | All unit output, kernel messages, SSH events | Continuous, 500 MB cap |
| sudo log | Privileged commands with arguments | Weekly |
| Package history | `/var/log/apt/history.log` | Monthly |
| Configuration manifest | SHA-256 of `/etc/lab`, Nginx, Prometheus and systemd files | Daily diff via `lab config diff` |
| Deployment log | Release ID, timestamp, operator, smoke result | Per deployment |
| Optional auditd | File access to secrets and configuration [ASSUMPTION] | On demand |

The configuration manifest is the integrity control that matters most: it detects a changed Nginx limit, a widened firewall rule or an edited unit file before an experiment produces confusing results.

### 6.8 Backup and Restore Validation

Backups run nightly at 02:00 VM time [ASSUMPTION A8]. The job uses SQLite's online backup API, which produces a consistent copy while the database is in use, and archives the configuration tree with a hash manifest.

| Item | Design |
| --- | --- |
| Scope | SQLite database, `/etc/lab`, Nginx site configuration, Prometheus rules, Grafana dashboards |
| Destination | `/var/backups/lab/daily/<date>/` and `weekly/<week>/` |
| Retention | 7 daily, 4 weekly |
| Integrity | `PRAGMA integrity_check` on the produced file; SHA-256 recorded in the manifest |
| Restore drill | Monthly restore into `/srv/lab-restore/`, row-count comparison, smoke test against the restored copy |
| Evidence | Drill report in `experiments/registry/`, timestamp and result in the restore reminder |

Backups on the VM disk are lost with that disk. At least weekly, `labadmin` archives the newest backup and copies it to the Windows host with `scp`; the archive holds secrets, so keep it on the encrypted host drive and out of Git.

A backup that has never been restored is treated as unvalidated, which is the draft's position [DRAFT §8.2]. The restore reminder is a scheduled operator prompt, not an automated claim of recoverability.

### 6.9 Threat Assumptions and Out of Scope

The sandbox has a narrow threat model. It assumes a single trusted operator, synthetic data and no public exposure.

| Threat | Likelihood | Impact | Control |
| --- | --- | --- | --- |
| Accidental exposure of an admin or monitoring port | Medium | High | Host-only binding, firewall default deny, port audit in preflight |
| Secret committed to Git | Medium | Medium | Template-only repository, pre-commit scanning, history review |
| Compromised dependency | Low to medium | High | Pinned versions, audit tooling, minimal dependency set |
| SSH brute force | Low on host-only | Medium | Key-only authentication, user restriction, alerting |
| Operator experiment destroys the VM | Medium | Medium | Snapshots, capped test volume, stop conditions, dry-run mode |
| Laptop theft | Low | High | Host full-disk encryption [ASSUMPTION], no long-lived cloud credentials |
| Configuration drift | Medium | Medium | Hash baseline, daily diff, preflight gate |

Explicitly out of scope: advanced persistent threats, distributed denial of service, multi-tenant isolation, regulatory compliance, zero-day exploitation and physical security. No claim of being hacker-proof or failure-proof is made anywhere in this architecture [DRAFT §1, §14].

---

## Proposed Additions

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