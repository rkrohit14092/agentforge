# 03 — Kafka Event Pipeline

Part of the **Agentic AI in Production** series.

## The problem
The code-review agent takes tens of seconds. A GitHub webhook expects a
fast 2xx and redelivers on timeout. Calling the agent from the webhook
handler means timeouts, duplicate reviews, and lost work when a deploy
restarts the process mid-review. The webhook must publish an event and
return; the agent consumes at its own pace.

## What this shows
Kafka's contract, modelled with an in-memory broker (zero dependencies,
runs anywhere — swap in a real producer/consumer and the consumer logic
does not change):

1. **Keyed partitioning** — key = `repo#pr_number`, so one PR's events
   stay ordered on one partition; different PRs parallelise.
2. **At-least-once delivery** — offsets commit only after the handler
   succeeds. Crash mid-review = redelivery, not lost work.
3. **Idempotent consumer** — dedupe on `event_id` before any expensive
   or visible work. Duplicates are guaranteed; double reviews are not.
4. **Dead-letter topic** — malformed events and repeatedly failing
   handlers are dead-lettered and committed past, so one poison
   message never blocks its partition.

## Run it
```bash
python3 pipeline.py
```

Publishes four PR events (including one webhook redelivery) plus one
malformed event, then consumes: 3 review tasks created, duplicate
suppressed, poison message dead-lettered, second poll redelivers
nothing.

## What I learned
An agent is a slow, fallible, expensive consumer. That is exactly what
event pipelines were built for — the agent did not need a new
architecture, it needed the one backend engineers already trust:
validate, dedupe, handle, commit, in that order.

<!-- LinkedIn post link goes here after publishing -->
