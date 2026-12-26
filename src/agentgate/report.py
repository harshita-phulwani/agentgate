"""Markdown for pull requests and JUnit XML for CI dashboards."""
from __future__ import annotations

import re
from xml.sax.saxutils import escape, quoteattr

from .cluster import Cluster
from .gate import Result

ICON = {"pass": "✅ pass", "watch": "🟡 watch", "block": "⛔ block"}


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def markdown(result: Result, clusters: list[Cluster] | None = None) -> str:
    lines = [f"## agentgate: {'⛔ blocked' if result.blocked else '✅ safe to ship'}", "",
             "| Scenario | Baseline | Candidate | p | Verdict | Why |", "|---|---|---|---|---|---|"]
    for r in result.rows:
        why = _cell("; ".join(r.reasons)) if r.status != "pass" else ""
        lines.append(f"| {_cell(r.scenario)} | {r.base_pass}/{r.base_n} | {r.cand_pass}/{r.cand_n} "
                     f"| {r.p:.3f} | {ICON[r.status]} | {why} |")
    lines += ["", f"Suite-wide p = {result.suite_p:.4f}" + (" (blocks on its own)" if result.suite_blocked else "")]
    if clusters:
        lines += ["", "### Failure clusters", ""]
        lines += [f"- **{len(c.traces)} runs**: {_cell(c.label)} _({', '.join(c.scenarios)})_" for c in clusters]
    return "\n".join(lines) + "\n"


def junit(result: Result) -> str:
    # Control characters are not legal in XML, and agent output can contain them.
    clean = lambda s: re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", s)
    blocked = sum(r.status == "block" for r in result.rows) + result.suite_blocked
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           f'<testsuite name="agentgate" tests="{len(result.rows) + 1}" failures="{blocked}">']
    for r in result.rows:
        out.append(f"  <testcase classname=\"agentgate\" name={quoteattr(clean(r.scenario))}>")
        if r.status == "block":
            out.append(f"    <failure>{escape(clean('; '.join(r.reasons)) or 'pass rate dropped')}</failure>")
        out.append("  </testcase>")
    out.append('  <testcase classname="agentgate" name="suite-wide pass rate">')
    if result.suite_blocked:
        out.append(f"    <failure>suite-wide drop, p={result.suite_p:.4f}</failure>")
    out += ["  </testcase>", "</testsuite>"]
    return "\n".join(out) + "\n"
