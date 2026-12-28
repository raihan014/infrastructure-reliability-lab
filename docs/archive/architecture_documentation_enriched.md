# Architecture

<!-- [PRESERVE EXISTING BASELINE] Retain all original sections verbatim from repository: Non-Goals; Resource Envelope by Phase table; Port Map; Key Filesystem Paths; System Context Diagram. -->

## Trust Boundaries Diagram `[SYNTHESIS]`

The Mermaid diagram below models the lab's non-human identity trust boundaries, translating NIST SP 800-207 enforcement points onto existing single-VM primitives (Nginx, systemd, UFW, loopback binds) without introducing a service mesh or external KMS.

```mermaid
flowchart LR
    subgraph EXT["External / Host Zone (192.168.56.1)"]
        OP["Operator / Browser / k6"]
        WD["Watchdog Dead-Man Listener"]
    end

    subgraph VM["Ubuntu Server 24.04 LTS VM (2 vCPU / 4 GB RAM)"]
        subgraph EDGE["Edge Mediation (Host-Only 192.168.56.10)"]
            NGX["Nginx Reverse Proxy (:80/:443)<br/>Rate Limits + TLS"]
            PROM["Prometheus (:9090)<br/>Host-Only Bind"]
            GRAF["Grafana (:3000)<br/>Host-Only Bind"]
        end

        subgraph LOOP["Loopback Boundary (127.0.0.1)"]
            API["FastAPI Service (:8000)<br/>/health & /metrics"]
            LOKI["Loki (:3100)<br/>Structured JSON Logs"]
            DB[("SQLite WAL / PostgreSQL<br/>Read-Only Role for Agent")]
        end

        subgraph AGENT["Agent Sandbox (UID: labapp / systemd strict)"]
            RULE["Deterministic Python Engine<br/>(24/7 Rule/PromQL Triage)"]
            LLM["Optional Local Q4 1B LLM<br/>(Async, Bounded Context)"]
            POL["Root-Owned Tool Policy<br/>(/opt/lab/agent-policy/current)"]
        end
    end

    OP -->|"HTTPS / k6"| NGX
    OP -->|"UI / Query"| GRAF
    NGX -->|"127.0.0.1"| API
    API --> DB
    API --> LOKI
    PROM -->|"Scrape /metrics"| API
    PROM -->|"Watchdog Heartbeat"| WD
    RULE -->|"Read-Only Queries"| DB
    RULE -->|"Read-Only Telemetry"| PROM
    RULE -.->|"Enforced Read-Only"| POL
    RULE -.->|"Async Optional (if RAM >= 350MB)"| LLM
    AGENT -.->|"UFW Deny-by-Default Egress"| EXT
```

## Case Study Synthesis `[SYNTHESIS]`

| Case Study / Source | Core Pattern | Lab Transferability (2 vCPU / 4 GB RAM) | Out-of-Scope Elements |
| :--- | :--- | :--- | :--- |
| **Wazuh + MCP Agentic IR** (Shahin & Damindarov, IEEE SVCC 2026) | Custom MCP server separating 15 read-only tools (Phase 1) from 7 active-response tools (Phase 2); controlled AWS evaluation reporting analysis time (10.04 → 1.23 → 0.15 min), MTTR (804 → 222 → 15.2 min), dwell time (846 → 13.9 min), precision (87.50%), FPR (8.33%) | **High (pattern level):** Adopt strict read-only vs. active-response tool separation, save raw alerts for reproducible metric computation, and track MTTD/MTTA/MTTR | Full Wazuh Manager + OpenSearch Indexer stack (exceeds 4 GB RAM with monitoring); AWS multi-host deployment; unreviewed auto-blocking in MVP |
| **n8n + Wazuh Local-LLM Triage Workflows** (Community, 2026) | Webhook alert intake, severity filter, static/file-backed infrastructure context block, local Ollama verdict, and incident receipt (rule ID, host, context version, verdict, recommended command, approver) | **High (design pattern):** Store host/service role context in a read-only JSON/YAML file on the VM; emit structured incident receipts even for "no-page" false positives | n8n orchestration container/Node runtime (`[DEFERRED — out of lab scope]` to stay on systemd + Python); cloud API calls (e.g., GPT-4o-mini/Claude) |
| **HermesSOC (IEEE, 2026) & University SOC 96.8% Recall Study** | Requested in research brief | **Unverified — no primary publication retrieved:** Not cited as empirical evidence until primary papers are supplied | Any unverified benchmark claims or architectures |

### Local-LLM Memory & CPU Envelope

Because the full lab stack already consumes ~2,100 MB RAM (leaving ~1,996 MB, or ~1.9 GB, headroom on a 4,096 MB VM), default `llama3.2:1b` (`Q8_0`, 1.3 GB download, ~1.4–1.7 GB loaded with context cache) leaves only ~300–600 MB free—unsafe for 24/7 operation alongside Prometheus, Grafana, and Loki. Quantized 4-bit options such as `llama3.2:1b-instruct-q4_K_M` (808 MB download), `gemma3:1b Q4_K_M` (~0.9–1.2 GB loaded), or `Qwen2.5-1.5B-Instruct` (~2–5 tokens/s on 2 vCPU / 4 GB) fit only when invoked asynchronously with bounded context and with Grafana/Loki stopped during peak testing. Accordingly, MVP 24/7 detection relies on deterministic Python rules and PromQL alerts (<150 MB overhead `[SYNTHESIS]`), treating local Q4 LLM inference as an optional, gated, async enrichment step `[PROPOSED]`. Multi-agent orchestration, GPU serving, and vector/RAG databases (LLM08:2025) are `[DEFERRED — out of lab scope]`.