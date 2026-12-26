"""Decide whether a candidate is worse than the baseline, allowing for flakiness."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from math import comb

from .checks import evaluate
from .trace import Trace


def fisher_worse(base_pass: int, base_n: int, cand_pass: int, cand_n: int) -> float:
    """One-sided Fisher exact test: probability of a drop this large by chance."""
    total, passes = base_n + cand_n, base_pass + cand_pass
    denominator = comb(total, cand_n)
    low = max(0, cand_n - (total - passes))
    return sum(
        comb(passes, k) * comb(total - passes, cand_n - k) for k in range(low, cand_pass + 1)
    ) / denominator


@dataclass
class Row:
    scenario: str
    base_pass: int
    base_n: int
    cand_pass: int
    cand_n: int
    p: float = 1.0
    status: str = "pass"  # pass | watch | block
    reasons: list[str] = field(default_factory=list)

    @property
    def drop(self) -> float:
        base = self.base_pass / self.base_n if self.base_n else 1.0
        # Rounded so that a drop from 1.0 to 0.9 counts as exactly 0.1.
        return round(base - (self.cand_pass / self.cand_n if self.cand_n else 0.0), 9)


@dataclass
class Result:
    rows: list[Row]
    suite_p: float
    blocked: bool
    suite_blocked: bool


def _tally(traces: list[Trace], suite: dict) -> dict[str, tuple[int, int, Counter]]:
    groups: dict[str, list] = defaultdict(lambda: [0, 0, Counter()])
    for trace in traces:
        if trace.scenario not in suite["scenarios"]:
            continue
        failures = evaluate(trace, suite["scenarios"][trace.scenario]["checks"])
        group = groups[trace.scenario]
        group[0] += not failures
        group[1] += 1
        group[2].update(reason for _, reason in failures)
    return {k: tuple(v) for k, v in groups.items()}


def gate(suite: dict, baseline: list[Trace], candidate: list[Trace],
         alpha: float = 0.05, min_drop: float = 0.1) -> Result:
    """Block on a significant drop in one scenario (Holm corrected) or across the suite.

    A scenario the candidate never ran also blocks: silence is not a pass.
    """
    base, cand = _tally(baseline, suite), _tally(candidate, suite)
    rows = []
    for name in suite["scenarios"]:
        bp, bn, _ = base.get(name, (0, 0, None))
        cp, cn, reasons = cand.get(name, (0, 0, Counter()))
        row = Row(name, bp, bn, cp, cn, reasons=[f"{r} (x{n})" for r, n in reasons.most_common(3)])
        if cn == 0:
            row.status, row.p, row.reasons = "block", 0.0, ["scenario was not run"]
        elif bn == 0:
            row.status, row.reasons = "watch", ["no baseline runs to compare with"]
        else:
            row.p = fisher_worse(bp, bn, cp, cn)
        rows.append(row)

    tested = sorted((r for r in rows if r.cand_n and r.base_n), key=lambda r: r.p)
    significant = True
    for i, row in enumerate(tested):
        significant = significant and row.p <= (alpha / 2) / (len(tested) - i)
        if significant and row.drop >= min_drop:
            row.status = "block"
        elif row.drop >= min_drop:
            row.status = "watch"

    totals = [sum(getattr(r, f) for r in tested) for f in ("base_pass", "base_n", "cand_pass", "cand_n")]
    suite_p = fisher_worse(*totals) if tested else 1.0
    suite_blocked = suite_p <= alpha / 2
    return Result(rows, suite_p, suite_blocked or any(r.status == "block" for r in rows), suite_blocked)
