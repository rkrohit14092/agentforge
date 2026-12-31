"""
03 — Kafka event pipeline: PR opened -> review task.

The code-review agent is slow (tens of seconds of model + tool calls).
A GitHub webhook is not: it expects a fast 2xx and redelivers on
timeout. So the webhook must never call the agent directly. It
publishes an event; the agent consumes at its own pace.

This module models the Kafka semantics that matter, with an in-memory
broker so it runs anywhere with zero dependencies:

1. Keyed partitioning — key = "repo#pr_number", so every event for one
   PR lands on one partition and stays in order (opened before
   synchronize before closed). Different PRs parallelise freely.
2. At-least-once delivery — offsets commit only AFTER the handler
   succeeds, so a crash mid-review redelivers instead of losing work.
3. Idempotent consumer — at-least-once means duplicates are normal
   (webhook redelivery, consumer rebalance). Dedupe on event_id
   before doing any expensive or visible work.
4. Poison messages go to a dead-letter topic — a malformed event or a
   handler that keeps failing must not block its partition forever.

Swap InMemoryBroker for a real Kafka producer/consumer
(confluent-kafka / kafka-python) and none of the consumer logic
changes: validate, dedupe, handle, commit — in that order.
"""

import hashlib
import json
from dataclasses import dataclass, field

TOPIC = "review-tasks"
DLQ_TOPIC = "review-tasks-dlq"
REQUIRED_FIELDS = {"event_id", "repo", "pr_number", "action", "head_sha"}


# --- Producer side: webhook -> event ---------------------------------------
# The webhook handler does exactly this and returns 202. No agent call,
# no waiting on the model, nothing to time out and redeliver.

def pr_event(event_id: str, repo: str, pr_number: int, action: str,
             head_sha: str) -> dict:
    return {
        "event_id": event_id,          # GitHub delivery id: dedupe key
        "repo": repo,
        "pr_number": pr_number,
        "action": action,              # opened | synchronize | closed
        "head_sha": head_sha,
    }


def partition_key(event: dict) -> str:
    """One PR, one partition, strict order. Hash only for placement."""
    return f"{event['repo']}#{event['pr_number']}"


# --- In-memory broker with Kafka's contract ---------------------------------

@dataclass
class Record:
    topic: str
    partition: int
    offset: int
    key: str
    value: str  # JSON, exactly as it would travel over the wire


@dataclass
class InMemoryBroker:
    partitions: int = 4
    log: dict = field(default_factory=dict)       # (topic, partition) -> [Record]
    committed: dict = field(default_factory=dict)  # (group, topic, partition) -> next offset

    def produce(self, topic: str, key: str, value: str) -> Record:
        partition = int(hashlib.md5(key.encode()).hexdigest(), 16) % self.partitions
        bucket = self.log.setdefault((topic, partition), [])
        record = Record(topic, partition, len(bucket), key, value)
        bucket.append(record)
        return record

    def poll(self, group: str, topic: str) -> list:
        """Uncommitted records, partition by partition, offset order."""
        out = []
        for partition in range(self.partitions):
            start = self.committed.get((group, topic, partition), 0)
            out.extend(self.log.get((topic, partition), [])[start:])
        return out

    def commit(self, group: str, record: Record) -> None:
        self.committed[(group, record.topic, record.partition)] = record.offset + 1

    def dlq(self) -> list:
        return [r for (t, _), rs in self.log.items() if t == DLQ_TOPIC for r in rs]


# --- Consumer side: validate -> dedupe -> handle -> commit ------------------

class ReviewTaskConsumer:
    def __init__(self, broker: InMemoryBroker, handler, group: str = "review-agents",
                 max_attempts: int = 3):
        self.broker, self.handler, self.group = broker, handler, group
        self.max_attempts = max_attempts
        self.seen_event_ids: set = set()  # in production: a DB unique key
        self.attempts: dict = {}

    def run_once(self) -> list:
        """One poll cycle. Returns a transcript of what happened."""
        transcript = []
        for record in self.broker.poll(self.group, TOPIC):
            outcome = self._process(record)
            transcript.append(f"p{record.partition}@{record.offset} {record.key}: {outcome}")
        return transcript

    def _process(self, record: Record) -> str:
        # 1. Validate. A poison message must never block the partition:
        #    dead-letter it and commit past it.
        try:
            event = json.loads(record.value)
            missing = REQUIRED_FIELDS - event.keys()
            if missing:
                raise ValueError(f"missing fields: {sorted(missing)}")
        except (json.JSONDecodeError, ValueError) as exc:
            self._dead_letter(record, f"invalid event: {exc}")
            self.broker.commit(self.group, record)
            return f"DLQ (invalid: {exc})"

        # 2. Dedupe. At-least-once delivery guarantees duplicates;
        #    reviewing the same PR twice (and commenting twice) is the
        #    visible failure this prevents.
        if event["event_id"] in self.seen_event_ids:
            self.broker.commit(self.group, record)
            return "duplicate skipped (already processed)"

        # 3. Handle, THEN commit. Commit first and a crash loses the
        #    task; commit after and a crash just redelivers it.
        try:
            self.handler(event)
        except Exception as exc:
            attempts = self.attempts.get(event["event_id"], 0) + 1
            self.attempts[event["event_id"]] = attempts
            if attempts >= self.max_attempts:
                self._dead_letter(record, f"handler failed {attempts}x: {exc}")
                self.seen_event_ids.add(event["event_id"])
                self.broker.commit(self.group, record)
                return f"DLQ (handler failed {attempts}x)"
            return f"retry {attempts}/{self.max_attempts} (offset NOT committed)"

        self.seen_event_ids.add(event["event_id"])
        self.broker.commit(self.group, record)
        return f"review task created for {event['repo']}#{event['pr_number']}@{event['head_sha'][:7]}"

    def _dead_letter(self, record: Record, reason: str) -> None:
        payload = json.dumps({"reason": reason, "key": record.key,
                              "original_value": record.value})
        self.broker.produce(DLQ_TOPIC, record.key, payload)


if __name__ == "__main__":
    broker = InMemoryBroker()

    # Webhook side: publish and return. Note the duplicate delivery of
    # evt-1 (GitHub redelivered) and one malformed event.
    for event in [
        pr_event("evt-1", "acme/api", 42, "opened", "a1b2c3d4"),
        pr_event("evt-1", "acme/api", 42, "opened", "a1b2c3d4"),  # redelivery
        pr_event("evt-2", "acme/api", 42, "synchronize", "e5f6a7b8"),
        pr_event("evt-3", "acme/web", 7, "opened", "99aa88bb"),
    ]:
        broker.produce(TOPIC, partition_key(event), json.dumps(event))
    broker.produce(TOPIC, "acme/web#8", '{"event_id": "evt-4", "repo": "acme/web"}')  # poison

    reviewed = []
    consumer = ReviewTaskConsumer(broker, handler=reviewed.append)
    print("\n".join(consumer.run_once()))
    print(f"\nreview tasks created: {len(reviewed)} (duplicate suppressed)")
    print(f"dead-lettered: {len(broker.dlq())} (poison message, partition unblocked)")

    # Second poll: everything committed, nothing redelivers.
    print(f"second poll redelivers: {len(consumer.run_once())} records")
