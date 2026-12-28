# Deployment and Rollback

## Baseline

## 4. Deployment Architecture

### 4.1 Deployment Topology

The topology is one VM on one host. The VM has two virtual network interfaces: `enp0s3` on NAT for outbound updates and HTTP port forwards, and `enp0s8` on a host-only network for SSH, Grafana, Prometheus and k6 limit tests [DRAFT §17]. The host-only adapter is required from Phase 2, because SSH uses it.

Inside the guest, Nginx is the only listener on a non-loopback address. The application, Node Exporter, the other exporters and Loki bind to loopback; Prometheus and Grafana bind to the host-only address because the operator's browser needs it. This gives three concentric exposure levels: public-to-host (Nginx via NAT forward), operator-private (SSH, Grafana, Prometheus over host-only), and internal-only (app, exporters, database).

### 4.2 Port Map

| Service | Guest port | Bind address | Reachable from | Exposure rationale |
| --- | --- | --- | --- | --- |
| sshd | 22 | 0.0.0.0 | Host-only subnet only (ufw) | Administration; never forwarded over NAT [DRAFT §14] |
| Nginx HTTP | 80 | 0.0.0.0 | Host via NAT forward 8080; host-only | Single application entry point |
| Nginx HTTPS | 443 | 0.0.0.0 | Host via NAT forward 8443; host-only | TLS once certificates are introduced |
| lab-api | 8000 | 127.0.0.1 | Nginx only | Never reachable from outside the VM [ASSUMPTION A2] |
| Nginx stub_status | 8090 | 127.0.0.1 | Nginx exporter | Active-connection metric without public exposure |
| Nginx exporter | 9113 | 127.0.0.1 | Prometheus | Job `nginx`, reads `stub_status` |
| Blackbox exporter | 9115 | 127.0.0.1 | Prometheus | Job `probe`, readiness through Nginx |
| node_exporter | 9100 | 127.0.0.1 | Prometheus | Metrics, not an admin surface |
| Prometheus | 9090 | 192.168.56.10 | Operator browser over host-only | Private monitoring [DRAFT §14] |
| Grafana | 3000 | 192.168.56.10 | Operator browser over host-only | Private dashboard |
| Loki | 3100 | 127.0.0.1 | Prometheus and Grafana | Later phase, internal only |
| PostgreSQL | 5432 | 127.0.0.1 | Application | Later phase, no network exposure |
| k6 | none | Host process | Not applicable | Load generator, not a service |

### 4.3 Filesystem Layout

| Path | Owner | Mode | Purpose |
| --- | --- | --- | --- |
| `/opt/lab/releases/<timestamp>/` | root:root | 0755 | Immutable release directories; rollback is a symlink change |
| `/opt/lab/current` | root:root | 0777 (symlink) | Pointer to the active release |
| `/opt/lab/app` | root:lab | 0755 | Working tree checkout used only for local runs |
| `/etc/lab/` | root:lab | 0750 | Configuration root |
| `/etc/lab/lab.env` | root:lab | 0640 | Environment file including the application secret |
| `/etc/lab/tls/` | root:root | 0700 | Lab CA and server certificates |
| `/var/lib/lab/` | labapp:labapp | 0750 | SQLite database, WAL, application state |
| `/var/lib/lab/testdata/` | root:root | 0755 | Loop-mounted 4 GB volume for disk and inode experiments [ASSUMPTION] |
| `/var/lib/node_exporter/textfile/` | node_exporter:node_exporter | 0755 | Generated `.prom` files for log-derived and state counters |
| `/var/log/lab/` | root:lab | 0750 | Script logs, experiment output |
| `/var/backups/lab/` | root:root | 0700 | Database and configuration backups |
| `/srv/lab-restore/` | labapp:labapp | 0750 | Restore-drill target; never the live path |

The capped test directory is a 4 GB image file formatted ext4 and loop-mounted at `/var/lib/lab/testdata`. The cap is therefore enforced by the filesystem, not by operator discipline: a runaway `fio` job can fill at most 4 GB before it fails, and the host SSD is protected [DRAFT §14].

### 4.4 systemd versus Docker Compose

| Criterion | systemd | Docker Compose | Weight |
| --- | --- | --- | --- |
| Memory overhead | None beyond the process | Container runtime about 100–200 MB | High at 4 GB |
| Learning value | Direct exposure to units, targets, dependencies, sandboxing | Exposure to images, networks, compose semantics | Draft favours the Linux path [DRAFT §6] |
| Reproducibility | Depends on documented package versions | Depends on pinned image digests | Compose slightly better |
| Isolation | systemd sandboxing directives | Namespace and cgroup isolation | Compose better |
| Rollback granularity | Symlink plus restart | Image tag plus `up -d` | Equal |
| Secret handling | Environment file with 0600 | Env file or secrets, similar | Equal |
| Operational complexity | One supervisor | Runtime plus compose plus unit | systemd lower |
| Phase 8 scaling | Second unit file or second worker | Second container | Equal |

**Chosen path:** systemd for the application and the infrastructure packages (ADR-001). Compose remains available for Phase 9+ if the monitoring stack grows, with profiles so that only the needed containers run. The decision is revisited if the project moves to a cloud VPS, where a container image improves reproducibility.

### 4.5 Configuration Management

Configuration is file-based and versioned in Git except for secrets. The repository contains `deploy/`, `monitoring/` and `.env.example`; the VM contains the instantiated files.

| Item | In Git | On VM | Notes |
| --- | --- | --- | --- |
| systemd unit | `deploy/systemd/lab-api.service` | `/etc/systemd/system/lab-api.service` | Installed by the deploy script |
| Nginx site | `deploy/nginx/lab.conf` | `/etc/nginx/sites-available/lab` | `nginx -t` before reload |
| Prometheus rules | `monitoring/prometheus/rules/*.yml` | `/etc/prometheus/rules/` | `promtool check rules` in preflight |
| Grafana dashboards | `monitoring/grafana/dashboards/*.json` | Provisioned at startup | Version-controlled JSON |
| Environment template | `.env.example` | Not deployed | Placeholder names only [DRAFT §5] |
| Secrets | Never | `/etc/lab/lab.env` (0640 root:lab) | Scanned by pre-commit hook [ASSUMPTION] |
| Configuration baseline | `deploy/config-manifest.sha256` | Regenerated by `lab config diff` | Detects drift |

Three rules keep the configuration honest. A secret is never committed, and a pre-commit secret scan plus a documented `.gitignore` entry is the control [ASSUMPTION]. Every deploy records the hash of the configuration it deployed. Every experiment starts with `lab config diff`, so a result can be tied to an exact configuration state.

### 4.6 Snapshot Strategy

| Snapshot | Contents | Taken | Retention |
| --- | --- | --- | --- |
| S0 clean OS | Ubuntu installed, updated, operator created, SSH hardened, firewall baseline, no application | End of Phase 2 | Kept for the project lifetime |
| S1 configured server | S0 plus Nginx, application release, monitoring, backups configured | End of Phase 3 and after each major config change | Replaced on each major change |
| S2 pre-experiment | S1 plus the exact experiment configuration under test | Before every fault-injection batch | Deleted after the experiment report is written |

Snapshots live on the host SSD as delta files, so they consume host disk rather than guest disk. With about 3 GB per delta, retaining three snapshots costs about 9 GB on the host [DERIVED]. The runner refuses to start a destructive experiment unless S2 exists, and the operator deletes S2 after the report is published. This satisfies the draft's rule that snapshots precede experiments affecting boot, storage, networking or service configuration [DRAFT §14].

### 4.7 Deployment Runbook Outline

1. Create the VM with 2 vCPU, 4 GB RAM, 50 GB dynamically allocated disk, NAT with port forwards 8080 and 8443 bound to host IP `127.0.0.1`, and a host-only adapter on `192.168.56.0/24` [DRAFT §3].
2. Install Ubuntu Server 24.04 LTS, apply updates, set the hostname to `lab-vm` and enable chrony.
3. Create `labadmin` (setup, full sudo), `labop` (operator, scoped sudo) and `labapp` (system user, no shell, no sudo); disable root SSH login and password authentication.
4. Apply the firewall baseline: default deny inbound, allow 22, 80, 443, 3000 and 9090 from the host-only subnet, allow 80 and 443 from `10.0.2.2` on NAT, permit outbound DNS, HTTP, HTTPS and NTP, enable logging (section 6.4).
5. Configure journald limits (`SystemMaxUse=500M`) and logrotate for Nginx.
6. Take snapshot S0.
7. Install Nginx, create the lab site, validate with `nginx -t`, enable and start.
8. Create `/opt/lab/releases/<timestamp>`, copy the application, set ownership, create the `current` symlink.
9. Install `lab-api.service` with the sandboxing directives, write `/etc/lab/lab.env` from the template with real values, enable and start the unit.
10. Run `lab preflight` and the smoke tests; verify from the host through the NAT forward.
11. Install Node Exporter, Prometheus and Grafana; import the two baseline dashboards; confirm targets are `up`.
12. Take snapshot S1 and record the configuration hashes in the experiment registry.

### 4.8 Rollback Strategy

| Level | Trigger | Action | Expected time | Verification |
| --- | --- | --- | --- | --- |
| Configuration | A config change breaks a service | `lab config restore <baseline>` then reload the affected unit | Under 1 min | `lab preflight` and smoke test |
| Release | A new application version fails smoke tests or readiness | Repoint `/opt/lab/current` to the previous release and `systemctl restart lab-api` | Under 1 min | `/health`, `/ready`, smoke suite |
| Data | Corruption or a failed migration | Stop the app, restore the latest backup into `/var/lib/lab/lab.db`, verify integrity, start | Under 10 min | Row count, `PRAGMA integrity_check`, smoke test |
| Whole VM | Boot, storage or network experiment leaves the guest unusable | Restore snapshot S1 or S2 in VirtualBox | 5–15 min | `lab preflight`, service state, smoke test |

Rollback is rehearsed, not assumed: the Phase 6 restore drill exercises the data level, and the Phase 7 experiments exercise the VM level at least once.
---

## Proposed Additions

# Deployment and Rollback

<!-- [PRESERVE EXISTING BASELINE] Retain all original sections verbatim from repository: Snapshot table (S0 / S1 / S2); Rollback matrix (config / release / data / VM). -->

## Independent Agent Policy, Prompt & Model Rollback Level `[PROPOSED]`

Following NIST AI RMF MANAGE 2.4 / 4.1 and versioned-procedure practices—where agent behavior changes are versioned and reversed independently of API code or model weights—add a fifth rollback level alongside config, release, data, and VM:

| Rollback Level | What Changes | Versioned Artifact | Dry-Run Check | Rollback Command / Procedure | Verification & Stop Condition |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Agent Policy / Prompt / Model Rollback** (independent of API release) | Tool allow-list JSON/YAML, system prompt template, triage threshold rules, optional local model tag (e.g., `llama3.2:1b-instruct-q4_K_M`) | Git-tracked release tag under `/opt/lab/agent-policy/vX.Y.Z` (symlinked read-only to `current`, root-owned) | `sudo lab agent policy-rollback --target vX.Y.Z --dry-run` (validates schema, tool allow-list diff, hash, and model presence) | Repoint `/opt/lab/agent-policy/current` symlink to previous verified tag (`--yes` required if live mutating mode active); run `sudo systemctl reload lab-agent` (API `/health` process remains untouched) | Run 1-min golden triage check (`agent_tool_calls_total{outcome="denied"} == 0` for valid fixtures; policy violation tests remain blocked). **Stop:** if policy schema fails validation or unit fails to start twice, force `AGENT_MODE=read_only` and escalate to Release / S1 / S2 rollback. |

Changing prompt text or tool allow-lists never requires DB schema migrations or FastAPI worker restarts. Every rollback writes an immutable record into the Phase 9 experiment/change registry capturing old hash, new hash, reason, operator, and UTC timestamp.