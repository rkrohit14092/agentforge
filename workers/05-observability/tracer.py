"""
05 — Observability: trace every model and tool call, or you are guessing.

Modules 01-04 gave the agent a step budget, three MCP tools, a Kafka
pipeline and a validation layer. This module answers the question that
arrives the first time a review is slow, expensive or wrong: what
actually happened inside that run?

An agent run is not one request. It is a tree: a root span for the run,
a child span per model call and per tool call, each with its own
latency, token counts and outcome. Five rules carry the design:

1. One trace_id per run, propagated everywhere — from the Kafka event
   (module 03) through every span, so one ID finds the whole story.
2. A span per model call AND per tool call. "The agent was slow" is
   useless; "search_code took 6.2s of an 8s run" is a fix.
3. Tokens and cost are recorded per model span, from the provider's
   usage block — never estimated after the fact from the prompt text.
4. Failures are spans too, with the error attached. A tool call that
   timed out and was retried must show up twice, not vanish into a
   success average.
5. Redact before you store. Prompts and diffs contain code and
   sometimes secrets; traces keep sizes and hashes, not raw payloads.

No API key needed: a scripted run stands in for the model and tools,
with fixed latencies and token counts, so the trace summary is exact.
Swap in real calls and the span structure does not change.
"""

import hashlib
import uuid
from dataclasses import dataclass, field

# Illustrative per-1M-token prices (USD). Read yours from the provider.
PRICE_IN_PER_1M = 3.00
PRICE_OUT_PER_1M = 15.00
REDACTED_KEYS = {"prompt", "diff", "api_key", "authorization"}


@dataclass
class Span:
    name: str
    kind: str  # "run" | "model" | "tool"
    latency_ms: int
    parent: str | None = None
    tokens_in: int = 0
    tokens_out: int = 0
    error: str | None = None
    attributes: dict = field(default_factory=dict)
    span_id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])

    @property
    def cost_usd(self) -> float:
        return (self.tokens_in * PRICE_IN_PER_1M
                + self.tokens_out * PRICE_OUT_PER_1M) / 1_000_000


class Tracer:
    """Collects spans for one run; redacts payloads before storage."""

    def __init__(self, trace_id: str):
        self.trace_id = trace_id
        self.spans: list[Span] = []

    def record(self, span: Span) -> Span:
        span.attributes = {
            k: (f"sha256:{hashlib.sha256(str(v).encode()).hexdigest()[:12]}"
                f" ({len(str(v))} chars)" if k in REDACTED_KEYS else v)
            for k, v in span.attributes.items()
        }
        self.spans.append(span)
        return span

    def summary(self) -> dict:
        model = [s for s in self.spans if s.kind == "model"]
        tools = [s for s in self.spans if s.kind == "tool"]
        return {
            "trace_id": self.trace_id,
            "spans": len(self.spans),
            "model_calls": len(model),
            "tool_calls": len(tools),
            "tool_errors": sum(1 for s in tools if s.error),
            "tokens_in": sum(s.tokens_in for s in model),
            "tokens_out": sum(s.tokens_out for s in model),
            "cost_usd": round(sum(s.cost_usd for s in model), 4),
            "slowest_span": max(self.spans, key=lambda s: s.latency_ms).name,
            "slowest_ms": max(s.latency_ms for s in self.spans),
            "total_ms": sum(s.latency_ms for s in self.spans
                            if s.kind != "run"),
        }


def scripted_review_run() -> Tracer:
    """One review run: 2 model calls, 4 tool calls, 1 tool timeout+retry."""
    t = Tracer(trace_id="pr-4821-review-1")
    root = t.record(Span("review_run", "run", 0,
                         attributes={"repo_pr": "demo#4821"}))
    t.record(Span("model.plan", "model", 1400, parent=root.span_id,
                  tokens_in=8200, tokens_out=640,
                  attributes={"prompt": "Review this diff... <code omitted>"}))
    t.record(Span("tool.read_file", "tool", 90, parent=root.span_id))
    t.record(Span("tool.search_code", "tool", 6200, parent=root.span_id,
                  error="timeout after 6.2s"))
    t.record(Span("tool.search_code.retry", "tool", 410,
                  parent=root.span_id))
    t.record(Span("tool.list_files", "tool", 60, parent=root.span_id))
    t.record(Span("model.findings", "model", 2100, parent=root.span_id,
                  tokens_in=12400, tokens_out=980,
                  attributes={"diff": "+ idempotency_key = currentTimeMillis()"}))
    return t


if __name__ == "__main__":
    tracer = scripted_review_run()
    for s in tracer.spans:
        line = (f"[{tracer.trace_id}] {s.kind:5} {s.name:24} "
                f"{s.latency_ms:>5}ms")
        if s.kind == "model":
            line += f"  tokens {s.tokens_in}->{s.tokens_out}  ${s.cost_usd:.4f}"
        if s.error:
            line += f"  ERROR: {s.error}"
        print(line)
    print()
    for k, v in tracer.summary().items():
        print(f"{k}: {v}")
    # Sanity checks: the numbers the LinkedIn post quotes.
    s = tracer.summary()
    assert s["model_calls"] == 2 and s["tool_calls"] == 4
    assert s["tool_errors"] == 1 and s["slowest_span"] == "tool.search_code"
    assert s["tokens_in"] == 20600 and s["tokens_out"] == 1620
    assert s["cost_usd"] == 0.0861
    assert all("currentTimeMillis" not in str(sp.attributes)
               for sp in tracer.spans), "raw diff leaked into trace"
    print("\nAll checks passed.")
