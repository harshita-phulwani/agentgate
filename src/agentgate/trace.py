"""Trace model and a small recorder you can wrap around any agent."""
from __future__ import annotations

import json
import time
import uuid
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator


@dataclass
class Step:
    kind: str  # "tool" or "llm"
    name: str
    args: dict[str, Any] = field(default_factory=dict)
    output: Any = None
    error: str | None = None
    ms: float = 0.0
    tokens: int = 0


@dataclass
class Trace:
    scenario: str
    input: str = ""
    output: str = ""
    error: str | None = None
    steps: list[Step] = field(default_factory=list)
    ok: bool | None = None  # optional human or downstream label
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    @property
    def tools(self) -> list[str]:
        return [s.name for s in self.steps if s.kind == "tool"]

    @property
    def tokens(self) -> int:
        return sum(s.tokens for s in self.steps)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Trace":
        data = dict(raw)
        data["steps"] = [Step(**s) for s in data.get("steps", [])]
        return cls(**data)


class Tracer:
    """Collects traces. Exceptions are recorded, then re-raised."""

    def __init__(self) -> None:
        self.traces: list[Trace] = []

    @contextmanager
    def run(self, scenario: str, input: str = "") -> Iterator["Recorder"]:
        trace = Trace(scenario=scenario, input=input)
        self.traces.append(trace)
        try:
            yield Recorder(trace)
        except Exception as exc:
            trace.error = f"{type(exc).__name__}: {exc}"
            raise

    def save(self, path: str | Path) -> None:
        save_traces(self.traces, path)


class Recorder:
    def __init__(self, trace: Trace) -> None:
        self.trace = trace

    def tool(self, name: str, fn: Callable[..., Any], **args: Any) -> Any:
        """Call ``fn(**args)`` and record the call, its result and its timing."""
        step = Step("tool", name, args)
        self.trace.steps.append(step)
        start = time.perf_counter()
        try:
            step.output = fn(**args)
            return step.output
        except Exception as exc:
            step.error = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            step.ms = (time.perf_counter() - start) * 1000

    def llm(self, name: str, output: str, tokens: int = 0, ms: float = 0.0) -> None:
        self.trace.steps.append(Step("llm", name, output=output, tokens=tokens, ms=ms))

    def finish(self, output: str) -> None:
        self.trace.output = output


def save_traces(traces: Iterable[Trace], path: str | Path) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for trace in traces:
            fh.write(json.dumps(asdict(trace), ensure_ascii=False, default=str) + "\n")


def load_traces(path: str | Path) -> list[Trace]:
    traces = []
    with open(path, encoding="utf-8") as fh:
        for number, line in enumerate(fh, 1):
            if not line.strip():
                continue
            try:
                traces.append(Trace.from_dict(json.loads(line)))
            except (ValueError, TypeError) as exc:
                raise ValueError(f"{path}:{number}: not a valid trace ({exc})") from exc
    return traces
