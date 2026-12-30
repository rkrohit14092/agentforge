# Architecture

```
GitHub PR ──webhook──▶ Spring Boot API ──▶ Kafka (review-tasks)
                                              │
                                              ▼
                                    Python agent worker
                                    ├─ step budget + stop signal (01)
                                    ├─ MCP tools: diff, files, search (02)
                                    ├─ guardrails + escalation (06)
                                    └─ traces + cost ──▶ PostgreSQL
                                              │
                        review comments ◀─────┘
                                              │
                                    Next.js dashboard (08)
```

Design rules:
- Every agent run has a step budget, a timeout, and an escalation path.
- Tools are APIs: narrow inputs, predictable outputs, no overlap.
- Tool calls fail like network calls: idempotent, bounded retries, dead-letter.
- Everything is traced: latency, tokens, cost per task.
