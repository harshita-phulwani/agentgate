"""Mine regression checks from traces.

A check is kept only if every known-good trace of the scenario satisfies it.
Checks that also reject a known-bad trace are marked ``catches_known_failure``.
"""
from __future__ import annotations

import math
import re
from collections import defaultdict

from .checks import Check, evaluate
from .trace import Trace

FACT = re.compile(r"[$€£₹]?\d[\d,.]*\d|\b[A-Z]{2,}-?\d+\b|\b\d\b")
HEADROOM = 1.5


def is_good(trace: Trace) -> bool:
    return trace.error is None and trace.ok is not False


def _common_order(good: list[Trace]) -> list[str]:
    """Tools, in first-use order, when every good trace agrees on that order."""
    orders = {tuple(dict.fromkeys(t.tools)) for t in good}
    return list(orders.pop()) if len(orders) == 1 else []


def mine(good: list[Trace], bad: list[Trace]) -> list[Check]:
    checks: list[Check] = [{"type": "no_error"}]
    for tool in sorted(set.intersection(*(set(t.tools) for t in good))):
        checks.append({"type": "tool_called", "value": tool})
    order = _common_order(good)
    if len(order) > 1:
        checks.append({"type": "tool_order", "value": order})
    seen_good = {tool for t in good for tool in t.tools}
    for tool in sorted({tool for t in bad for tool in t.tools} - seen_good):
        checks.append({"type": "tool_not_called", "value": tool})
    facts = set.intersection(*(set(FACT.findall(t.output)) for t in good))
    for fact in sorted(facts):
        checks.append({"type": "output_contains", "value": fact})
    checks.append({"type": "max_steps", "value": math.ceil(HEADROOM * max(len(t.steps) for t in good))})
    tokens = max(t.tokens for t in good)
    if tokens:
        checks.append({"type": "max_tokens", "value": math.ceil(HEADROOM * tokens)})
    for limit in range(1, 100):  # tightest repeat limit the good runs allow
        candidate = {"type": "max_repeats", "value": limit}
        if not any(evaluate(t, [candidate]) for t in good):
            checks.append({"type": "max_repeats", "value": limit + 1})
            break
    kept = [c for c in checks if not any(evaluate(t, [c]) for t in good)]
    for item in kept:
        if any(evaluate(t, [item]) for t in bad):
            item["catches_known_failure"] = True
    return kept


def generate_suite(traces: list[Trace]) -> dict:
    groups: dict[str, list[Trace]] = defaultdict(list)
    for trace in traces:
        groups[trace.scenario].append(trace)
    scenarios, skipped = {}, []
    for name, group in sorted(groups.items()):
        good = [t for t in group if is_good(t)]
        if not good:
            skipped.append(name)
            continue
        bad = [t for t in group if not is_good(t)]
        scenarios[name] = {"input": good[0].input, "mined_from": len(good), "checks": mine(good, bad)}
    return {"version": 1, "scenarios": scenarios, "skipped_without_good_trace": skipped}
