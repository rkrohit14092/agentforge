# 01 — Agent Termination

Part of the **Agentic AI in Production** series.

## The problem
An agent without an explicit stop condition is an infinite while-loop with an
API bill. In demos the model usually declares the task done. In production it
loops — re-calling tools, re-reading its own output — until someone kills it.

## What this shows
Three safeguards, in ~40 lines of loop code:

1. **Hard step budget** — `max_steps` caps total tool calls per task.
2. **Explicit completion signal** — the agent must emit `{"done": true, ...}`;
   silence is never treated as success.
3. **Timeout + escalation** — if the budget or clock runs out, the task is
   escalated to a human with the full transcript, instead of hanging.

## Run it
```bash
python3 agent.py
```

Two scenarios, no API key needed (the LLM is a scripted stand-in so the loop
mechanics are the focus):

- `healthy` — two tool calls, then the completion signal. `status=completed`
- `looping` — the agent re-checks the weather forever. The step budget stops
  it and escalates. `status=step_budget_exhausted`

Swap `make_llm` for a real model call and the safeguards stay identical.

## What I learned
Termination is not a prompting problem, it's a systems problem — the same
reason every distributed system needs timeouts, budgets, and a dead-letter
path. Building the agent is 20% of the work; making it trustworthy is 80%.

<!-- LinkedIn post link goes here after publishing -->
