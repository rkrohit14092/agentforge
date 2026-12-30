"""
01 — Agent termination: step budgets, stop signals, and escalation.

A minimal agent loop that demonstrates the three production safeguards
from Post 1 of the "Agentic AI in Production" series:

1. A hard step budget — the agent cannot loop forever.
2. An explicit "task complete" signal the agent must emit.
3. A timeout + escalation path instead of silently hanging.

No API key needed: the "LLM" is a scripted stand-in so the loop
mechanics are the focus. Swap `scripted_llm` for a real model call
and the safeguards stay exactly the same.
"""

import time
from dataclasses import dataclass, field


@dataclass
class AgentResult:
    status: str  # "completed" | "step_budget_exhausted" | "timeout_escalated"
    steps_used: int
    transcript: list = field(default_factory=list)


# --- Tools: narrow inputs, predictable outputs, no overlap -----------------

def get_weather(city: str) -> str:
    return f"{city}: 18°C, clear"


def get_calendar(date: str) -> str:
    return f"{date}: 2 meetings, first at 10:00"


TOOLS = {"get_weather": get_weather, "get_calendar": get_calendar}


# --- Scripted LLM stand-in --------------------------------------------------
# Each call returns either a tool call or the completion signal.
# Scenario A finishes cleanly. Scenario B never finishes — the exact
# failure that broke the demo agent in production.

def make_llm(scenario: str):
    calls = {"n": 0}

    def llm(history: list) -> dict:
        calls["n"] += 1
        if scenario == "healthy":
            if calls["n"] == 1:
                return {"tool": "get_weather", "args": {"city": "Noida"}}
            if calls["n"] == 2:
                return {"tool": "get_calendar", "args": {"date": "2026-12-29"}}
            return {"done": True, "answer": "Clear day in Noida, first meeting 10:00."}
        # "looping": keeps re-checking the weather, never declares done
        return {"tool": "get_weather", "args": {"city": "Noida"}}

    return llm


# --- The agent loop with safeguards ----------------------------------------

def run_agent(llm, max_steps: int = 5, timeout_s: float = 10.0) -> AgentResult:
    history, transcript = [], []
    started = time.monotonic()

    for step in range(1, max_steps + 1):
        if time.monotonic() - started > timeout_s:
            transcript.append(f"step {step}: TIMEOUT -> escalating to human")
            return AgentResult("timeout_escalated", step - 1, transcript)

        action = llm(history)

        if action.get("done"):
            transcript.append(f"step {step}: DONE -> {action['answer']}")
            return AgentResult("completed", step, transcript)

        tool = TOOLS[action["tool"]]
        result = tool(**action["args"])
        transcript.append(f"step {step}: {action['tool']}({action['args']}) -> {result}")
        history.append(result)

    # Budget exhausted without a completion signal: escalate, don't hang.
    transcript.append(f"step budget ({max_steps}) exhausted -> escalating to human")
    return AgentResult("step_budget_exhausted", max_steps, transcript)


if __name__ == "__main__":
    for scenario in ("healthy", "looping"):
        print(f"\n=== scenario: {scenario} ===")
        result = run_agent(make_llm(scenario))
        print("\n".join(result.transcript))
        print(f"status={result.status} steps_used={result.steps_used}")
