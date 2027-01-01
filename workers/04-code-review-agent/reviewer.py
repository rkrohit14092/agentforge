"""
04 — Code-review agent v1: structured comments, validated before posting.

Modules 01-03 gave the agent a step budget, three MCP tools, and a Kafka
pipeline that delivers review tasks reliably. This module is the first
actual review — and the lesson is that the model's output is untrusted
input, exactly like a webhook payload.

The model does not write free-text comments. It returns structured
findings, and deterministic code decides what is allowed to reach the PR:

1. Schema first — every finding must carry file, line, severity,
   confidence, title and evidence. Anything else is rejected, not
   repaired by guessing.
2. Anchor to the diff — a finding may only point at a line that was
   actually added in this PR. Hallucinated files and lines outside the
   diff are dropped before anyone sees them.
3. Filter by severity and confidence — low-confidence nits are how
   review bots get muted. v1 posts only findings worth interrupting a
   human for.
4. Dedupe and cap — the same issue reported three times is one comment;
   more than MAX_COMMENTS findings means a summary, not a flood.
5. Fail closed — if validation throws, post nothing. A missing review
   is recoverable; a confident wrong review on someone's PR is not.

No API key needed: `scripted_model` stands in for the LLM and
deliberately returns one hallucinated file, one out-of-diff line, one
low-confidence nit and one duplicate, so the filters are visible.
Swap it for a real model call and the validation layer does not change.
"""

import re
from dataclasses import dataclass

MAX_COMMENTS = 10
MIN_CONFIDENCE = 0.7
SEVERITIES = {"blocker", "major", "minor"}  # "nit" never posts in v1
REQUIRED = {"file", "line", "severity", "confidence", "title", "evidence"}


# --- Diff parsing: which lines may a comment anchor to? ---------------------

def added_lines(diff: str) -> dict:
    """Map file -> set of new-file line numbers added by this diff."""
    anchors, current, lineno = {}, None, 0
    for raw in diff.splitlines():
        if raw.startswith("+++ b/"):
            current = raw[6:]
            anchors.setdefault(current, set())
        elif raw.startswith("@@"):
            m = re.search(r"\+(\d+)", raw)
            lineno = int(m.group(1)) if m else 0
        elif current and raw.startswith("+") and not raw.startswith("+++"):
            anchors[current].add(lineno)
            lineno += 1
        elif current and not raw.startswith("-"):
            lineno += 1
    return anchors


# --- Validation: the model proposes, deterministic code disposes ------------

@dataclass
class Review:
    comments: list
    dropped: list  # (finding, reason) — kept for the trace, never posted


def validate(findings: list, anchors: dict) -> Review:
    comments, dropped, seen = [], [], set()
    for f in findings:
        if not isinstance(f, dict) or REQUIRED - f.keys():
            dropped.append((f, "schema: missing fields"))
            continue
        if f["severity"] not in SEVERITIES:
            dropped.append((f, f"severity '{f['severity']}' does not post"))
            continue
        if not isinstance(f["confidence"], (int, float)) \
                or f["confidence"] < MIN_CONFIDENCE:
            dropped.append((f, f"confidence {f['confidence']} below {MIN_CONFIDENCE}"))
            continue
        if f["line"] not in anchors.get(f["file"], set()):
            dropped.append((f, "not an added line in this diff"))
            continue
        key = (f["file"], f["line"], f["title"].strip().lower())
        if key in seen:
            dropped.append((f, "duplicate"))
            continue
        seen.add(key)
        comments.append(f)
    # Worst first, and never flood the PR: overflow becomes summary-only.
    order = {"blocker": 0, "major": 1, "minor": 2}
    comments.sort(key=lambda f: (order[f["severity"]], -f["confidence"]))
    for extra in comments[MAX_COMMENTS:]:
        dropped.append((extra, f"over {MAX_COMMENTS}-comment cap"))
    return Review(comments[:MAX_COMMENTS], dropped)


def run_review(diff: str, model) -> Review:
    """Fail closed: any error in validation means post nothing."""
    try:
        return validate(model(diff), added_lines(diff))
    except Exception as exc:  # noqa: BLE001 - deliberate fail-closed boundary
        return Review([], [({"error": str(exc)}, "validation failed, posting nothing")])


# --- Scripted model stand-in -------------------------------------------------
# A real model would receive the diff plus MCP tool access (module 02)
# and return the same shape. Note the four findings that must NOT post.

SAMPLE_DIFF = """\
diff --git a/src/PaymentService.java b/src/PaymentService.java
--- a/src/PaymentService.java
+++ b/src/PaymentService.java
@@ -40,6 +40,9 @@ public class PaymentService {
     public Receipt charge(Order order) {
+        String key = order.id() + System.currentTimeMillis();
+        gateway.charge(order.amount(), key);
+        return receiptStore.save(order);
     }
diff --git a/src/OrderController.java b/src/OrderController.java
--- a/src/OrderController.java
+++ b/src/OrderController.java
@@ -12,3 +12,5 @@ public class OrderController {
+    @GetMapping("/orders/{id}")
+    public Order get(@PathVariable String id) { return service.find(id); }
"""


def scripted_model(diff: str) -> list:
    return [
        {"file": "src/PaymentService.java", "line": 41, "severity": "blocker",
         "confidence": 0.92,
         "title": "Idempotency key changes on every retry",
         "evidence": "Key includes currentTimeMillis(), so a retried charge "
                     "looks new to the gateway and can double-charge."},
        {"file": "src/PaymentService.java", "line": 41, "severity": "blocker",
         "confidence": 0.88,
         "title": "Idempotency key changes on every retry",
         "evidence": "Duplicate of the finding above."},
        {"file": "src/PaymentService.java", "line": 42, "severity": "nit",
         "confidence": 0.4,
         "title": "Consider renaming gateway",
         "evidence": "Low-confidence style preference."},
        {"file": "src/SecurityConfig.java", "line": 9, "severity": "major",
         "confidence": 0.95,
         "title": "Endpoint is unauthenticated",
         "evidence": "Hallucinated file: not in this diff at all."},
        {"file": "src/OrderController.java", "line": 99, "severity": "major",
         "confidence": 0.9,
         "title": "Missing authorisation check",
         "evidence": "Real file, invented line: not an added line."},
        {"file": "src/OrderController.java", "line": 13, "severity": "major",
         "confidence": 0.81,
         "title": "No ownership check before returning an order",
         "evidence": "find(id) returns any order by ID; check the caller "
                     "owns it before responding."},
    ]


if __name__ == "__main__":
    review = run_review(SAMPLE_DIFF, scripted_model)
    print(f"model returned 6 findings -> posting {len(review.comments)}")
    for c in review.comments:
        print(f"\n[{c['severity']}] {c['file']}:{c['line']} "
              f"(confidence {c['confidence']})")
        print(f"  {c['title']}\n  {c['evidence']}")
    print(f"\ndropped {len(review.dropped)} before posting:")
    for finding, reason in review.dropped:
        label = finding.get("title", finding) if isinstance(finding, dict) else finding
        print(f"  - {label}: {reason}")
