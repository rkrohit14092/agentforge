# 05 — Observability

Part of the **Agentic AI in Production** series.

## The problem
Modules 01–04 gave the agent a step budget, three MCP tools, a Kafka
pipeline and a validation layer. The first time a review is slow,
expensive or wrong, one question matters: what actually happened inside
that run? An agent run is not one request — it is a tree of model calls
and tool calls, and a single log line per run cannot explain any of them.

## What this shows
A span per model call and per tool call, under one trace_id:

1. **One trace_id per run**, propagated from the Kafka event (module 03)
   through every span, so one ID finds the whole story.
2. **A span per model call AND per tool call** — "the agent was slow"
   becomes "search_code took 6.2s of a 10.3s run".
3. **Tokens and cost per model span**, from the provider's usage block,
   never estimated afterwards from prompt text.
4. **Failures are spans too**, error attached. A timed-out tool call and
   its retry both show up; neither vanishes into a success average.
5. **Redact before you store** — prompts and diffs are kept as size +
   hash, not raw payloads. Traces are not a second copy of your codebase.

## Run it
```bash
python3 tracer.py
```

A scripted run — 2 model calls, 4 tool calls, 1 tool timeout and retry —
prints the span tree and a summary: 20,600 tokens in, 1,620 out,
$0.0861 for the run, slowest span the search_code timeout at 6.2s of
10.26s total. Swap in real calls and the span structure does not change.

## What I learned
You cannot tune what you cannot see. Step budgets, tool design and
validation all assume you can observe a run after the fact — latency,
cost and failures, attributed to the exact call that caused them.

<!-- LinkedIn post link goes here after publishing -->
