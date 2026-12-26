"""A simulated support agent with switchable bugs, for the demo and the benchmark."""
from __future__ import annotations

import random

from .trace import Step, Trace

SCENARIOS = {
    "refund": ("Refund order A-1042", ["find_order", "check_policy", "issue_refund"], "Refunded $42.50 for order A-1042."),
    "track": ("Where is order A-2210?", ["find_order", "track_parcel"], "Order A-2210 arrives in 2 days."),
    "cancel": ("Cancel order A-3307", ["find_order", "cancel_order"], "Order A-3307 is cancelled."),
    "address": ("Change my address", ["verify_user", "update_address"], "Your address is updated. Ref UA-81."),
    "invoice": ("Send invoice INV-77", ["verify_user", "send_invoice"], "Invoice INV-77 was sent."),
    "warranty": ("Is my laptop covered?", ["find_order", "check_policy"], "Covered for 24 months."),
    "upgrade": ("Upgrade my plan", ["verify_user", "get_quote", "change_plan"], "Upgraded for $19.00 a month."),
    "password": ("I'm locked out", ["verify_user", "send_reset"], "Reset link sent. It expires in 15 minutes."),
}
BUGS = ("skips_a_tool", "calls_wrong_tool", "loops", "wrong_fact", "crashes", "token_bloat", "wrong_order")


def run(scenario: str, rng: random.Random, bug: str | None = None, rate: float = 1.0, flake: float = 0.04) -> Trace:
    """One run. ``rate`` is how often the bug shows; ``flake`` is ordinary unreliability."""
    prompt, tools, answer = SCENARIOS[scenario]
    plan, error = list(tools), None
    bloat = 1
    active = bug if bug and rng.random() < rate else None
    if active is None and rng.random() < flake:
        active = rng.choice(["skips_a_tool", "wrong_fact", "crashes"])
    if active == "skips_a_tool":
        plan.pop(0)
    elif active == "calls_wrong_tool":
        plan[-1] = "escalate_to_human"
    elif active == "loops":
        plan = [plan[0]] * 6 + plan[1:]
    elif active == "wrong_fact":
        answer = "".join(str((int(c) + 3) % 10) if c.isdigit() else c for c in answer)
    elif active == "token_bloat":
        bloat = 4
    elif active == "wrong_order":
        plan.reverse()
    steps = []
    for name in plan:
        steps.append(Step("llm", "plan", tokens=int(rng.gauss(180, 20)) * bloat, ms=rng.uniform(200, 500)))
        steps.append(Step("tool", name, {"query": prompt}, "ok", ms=rng.uniform(20, 90)))
    if active == "crashes":
        steps[-1].error = error = f"TimeoutError: {plan[-1]} gave no answer in {rng.randint(20, 40)}s"
        answer = ""
    return Trace(scenario, prompt, answer, error, steps, ok=active is None)


def batch(rng: random.Random, runs: int, bug: str | None = None, affected: list[str] | None = None,
          rate: float = 1.0, flake: float = 0.04) -> list[Trace]:
    return [run(s, rng, bug if s in (affected or []) else None, rate, flake) for s in SCENARIOS for _ in range(runs)]
