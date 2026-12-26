"""Checks are plain dicts, so suites can be reviewed and edited as JSON."""
from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any, Callable

from .trace import Trace

Check = dict[str, Any]
CHECKS: dict[str, Callable[[Trace, Any], str | None]] = {}


def check(name: str):
    def register(fn):
        CHECKS[name] = fn
        return fn
    return register


@check("no_error")
def _no_error(t: Trace, _: Any) -> str | None:
    if t.error:
        return f"run failed: {t.error}"
    if t.steps and t.steps[-1].error:
        return f"last step failed: {t.steps[-1].error}"
    return None


@check("output_contains")
def _contains(t: Trace, text: str) -> str | None:
    return None if text.lower() in t.output.lower() else f"output is missing {text!r}"


@check("output_excludes")
def _excludes(t: Trace, text: str) -> str | None:
    return f"output contains {text!r}" if text.lower() in t.output.lower() else None


@check("output_matches")
def _matches(t: Trace, pattern: str) -> str | None:
    return None if re.search(pattern, t.output) else f"output does not match /{pattern}/"


@check("tool_called")
def _called(t: Trace, name: str) -> str | None:
    return None if name in t.tools else f"tool {name!r} was not called"


@check("tool_not_called")
def _not_called(t: Trace, name: str) -> str | None:
    return f"forbidden tool {name!r} was called" if name in t.tools else None


@check("tool_order")
def _order(t: Trace, names: list[str]) -> str | None:
    remaining = iter(t.tools)
    ok = all(name in remaining for name in names)
    return None if ok else f"tools did not run in order {' > '.join(names)}"


@check("max_steps")
def _max_steps(t: Trace, limit: int) -> str | None:
    return None if len(t.steps) <= limit else f"{len(t.steps)} steps, limit {limit}"


@check("max_tokens")
def _max_tokens(t: Trace, limit: int) -> str | None:
    return None if t.tokens <= limit else f"{t.tokens} tokens, limit {limit}"


@check("max_repeats")
def _max_repeats(t: Trace, limit: int) -> str | None:
    """The same tool with the same arguments, over and over, is a loop."""
    calls = Counter(
        (s.name, json.dumps(s.args, sort_keys=True, default=str))
        for s in t.steps if s.kind == "tool"
    )
    if calls:
        (name, _), count = calls.most_common(1)[0]
        if count > limit:
            return f"tool {name!r} repeated {count} times with the same arguments"
    return None


def evaluate(trace: Trace, checks: list[Check]) -> list[tuple[Check, str]]:
    """Return the failed checks with a readable reason for each."""
    failures = []
    for item in checks:
        fn = CHECKS.get(item["type"])
        if fn is None:
            raise ValueError(f"unknown check type {item['type']!r}; known: {', '.join(CHECKS)}")
        reason = fn(trace, item.get("value"))
        if reason:
            failures.append((item, reason))
    return failures
