"""Group failures by likely cause, so 200 red runs read as 4 problems."""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field

from .checks import evaluate
from .trace import Trace

_NORMALISE = [
    (re.compile(r"0x[0-9a-f]+|\b[0-9a-f]{8,}\b", re.I), "<id>"),
    (re.compile(r"'[^']*'|\"[^\"]*\""), "<str>"),
    (re.compile(r"\d+(\.\d+)?"), "<n>"),
]


@dataclass
class Cluster:
    label: str
    traces: list[Trace] = field(default_factory=list)

    @property
    def scenarios(self) -> list[str]:
        return sorted({t.scenario for t in self.traces})


def _describe(trace: Trace, checks: list[dict]) -> tuple[str, Counter]:
    """A label plus weighted features. Errors and failed checks outweigh context."""
    features: Counter = Counter()
    errors = [e for e in [trace.error, *(s.error for s in trace.steps)] if e]
    failures = evaluate(trace, checks)
    for text in errors:
        for pattern, token in _NORMALISE:
            text = pattern.sub(token, text)
        features.update({f"err:{w}": 2 for w in re.findall(r"[\w<>]+", text.lower())})
    for item, _ in failures:
        features[f"check:{item['type']}:{item.get('value')}"] += 2
        features[f"type:{item['type']}"] += 3
    if trace.tools:
        features[f"last:{trace.tools[-1]}"] += 1
    label = errors[0] if errors else (failures[0][1] if failures else "labelled bad, no failed check")
    return label, features


def _cosine(a: dict, b: dict) -> float:
    dot = sum(v * b.get(k, 0.0) for k, v in a.items())
    norm = math.sqrt(sum(v * v for v in a.values()) * sum(v * v for v in b.values()))
    return dot / norm if norm else 0.0


def cluster_failures(traces: list[Trace], suite: dict | None = None, threshold: float = 0.55) -> list[Cluster]:
    scenarios = (suite or {}).get("scenarios", {})
    items = []
    for trace in traces:
        checks = scenarios.get(trace.scenario, {}).get("checks", [])
        if trace.error or trace.ok is False or evaluate(trace, checks):
            items.append((trace, *_describe(trace, checks)))
    clusters: list[tuple[Cluster, Counter]] = []
    for trace, label, vector in items:
        scored = [(_cosine(vector, centre), i) for i, (_, centre) in enumerate(clusters)]
        best = max(scored, default=(0.0, -1))
        if best[0] >= threshold:
            group, centre = clusters[best[1]]
            group.traces.append(trace)
            centre.update(vector)
        else:
            clusters.append((Cluster(label, [trace]), Counter(vector)))
    return sorted((c for c, _ in clusters), key=lambda c: -len(c.traces))
