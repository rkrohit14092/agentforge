# 04 — Code-Review Agent v1

Part of the **Agentic AI in Production** series.

## The problem
Modules 01–03 gave the agent a step budget, three MCP tools, and a Kafka
pipeline that delivers review tasks reliably. This module is the first
actual review — and the model's output is untrusted input, exactly like
a webhook payload. A model that writes free-text comments will
eventually comment on a file that is not in the PR, at a line that does
not exist, with total confidence. That is how review bots get muted.

## What this shows
The model returns structured findings; deterministic code decides what
may reach the PR:

1. **Schema first** — file, line, severity, confidence, title, evidence,
   or the finding is rejected, not repaired by guessing.
2. **Anchor to the diff** — a finding may only point at a line actually
   added in this PR. Hallucinated files and invented lines are dropped.
3. **Severity + confidence filter** — v1 posts no nits and nothing below
   0.7 confidence. Only findings worth interrupting a human for.
4. **Dedupe and cap** — the same issue three times is one comment; more
   than 10 findings becomes a summary, not a flood.
5. **Fail closed** — if validation throws, post nothing. A missing
   review is recoverable; a confident wrong review is not.

## Run it
```bash
python3 reviewer.py
```

A scripted model stand-in returns 6 findings — including a duplicate, a
low-confidence nit, a hallucinated file and an invented line. Exactly 2
survive validation and would post; the other 4 are dropped with reasons
kept for the trace. Swap in a real model call and the validation layer
does not change.

## What I learned
The model proposes, deterministic code disposes. Structured output is
not a formatting nicety — it is the contract that lets you validate an
agent's work before it becomes visible to anyone.

<!-- LinkedIn post link goes here after publishing -->
