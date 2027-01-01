# AgentForge

A production-grade platform for running AI agents reliably — with an
AI code-review agent as the flagship workload.

GitHub PR opened → Kafka event → agent reviews the diff using MCP tools →
structured review comments → full trace on the dashboard.

Built in public, one module at a time, as part of the LinkedIn series
**Agentic AI in Production**. No hype, just the engineering: termination,
tool design, failure handling, observability, cost.

## Stack
- **Java 21 / Spring Boot** — API, agent registry, task management
- **Python** — agent workers, MCP tool servers
- **Kafka** — task, tool-call, failure and escalation events
- **PostgreSQL + pgvector** — runs, traces, memory, codebase RAG
- **Next.js** — dashboard: live runs, cost per task, failure traces
- **Docker Compose** — one-command local stack

## Roadmap
| # | Module | Status |
|---|--------|--------|
| 01 | [Agent termination](workers/01-agent-termination/) — step budgets, stop signals, escalation | ✅ |
| 02 | [MCP tool server](mcp-tools/code-tools/) — read_file, search_code, list_files | ✅ |
| 03 | [Kafka event pipeline](workers/03-kafka-event-pipeline/) — keyed partitioning, idempotent consumer, DLQ | ✅ |
| 04 | [Code-review agent v1](workers/04-code-review-agent/) — structured findings, diff-anchored validation, fail closed | ✅ |
| 05 | [Observability](workers/05-observability/) — trace_id, spans, token/cost per span, redaction | ✅ |
| 06 | Guardrails + human-in-the-loop | ⏳ |
| 07 | RAG over codebase | ⏳ |
| 08 | Dashboard | ⏳ |
| 09 | Cost optimisation | ⏳ |
| 10 | Multi-agent review | ⏳ |
| 11 | Evals | ⏳ |
| 12 | Hardening + demo | ⏳ |

By [Rohit Kumar](https://www.linkedin.com/in/rkrohit14092/) — Software Engineer
building backend and AI infrastructure. Java, Python, Kafka, distributed systems.
