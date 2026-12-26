from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

from . import sim
from .cluster import cluster_failures
from .gate import gate
from .generate import generate_suite
from .report import junit, markdown
from .trace import load_traces, save_traces


def _write(path: str, text: str) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(text, encoding="utf-8", newline="\n")


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="agentgate", description="Catch agent regressions before they ship.")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("generate", help="mine a regression suite from traces")
    p.add_argument("traces")
    p.add_argument("-o", "--out", default="suite.json")
    p = sub.add_parser("cluster", help="group failures by likely cause")
    p.add_argument("traces")
    p.add_argument("--suite")
    p = sub.add_parser("gate", help="compare a candidate with a baseline; exits 1 when blocked")
    p.add_argument("--suite", required=True)
    p.add_argument("--baseline", required=True)
    p.add_argument("--candidate", required=True)
    p.add_argument("--alpha", type=float, default=0.05)
    p.add_argument("--min-drop", type=float, default=0.1)
    p.add_argument("--markdown")
    p.add_argument("--junit")
    p = sub.add_parser("demo", help="write sample traces and gate a buggy release")
    p.add_argument("--dir", default="out/demo")
    args = parser.parse_args(argv)

    try:
        if args.command == "generate":
            suite = generate_suite(load_traces(args.traces))
            _write(args.out, json.dumps(suite, indent=2, ensure_ascii=False) + "\n")
            count = sum(len(s["checks"]) for s in suite["scenarios"].values())
            print(f"Wrote {count} checks for {len(suite['scenarios'])} scenarios to {args.out}")
            for name in suite["skipped_without_good_trace"]:
                print(f"Skipped {name}: it has no good trace to learn from")
            return 0
        if args.command == "cluster":
            suite = json.loads(Path(args.suite).read_text(encoding="utf-8")) if args.suite else None
            for c in cluster_failures(load_traces(args.traces), suite):
                print(f"{len(c.traces):4}  {c.label}  [{', '.join(c.scenarios)}]")
            return 0
        if args.command == "demo":
            rng, folder = random.Random(7), Path(args.dir)
            folder.mkdir(parents=True, exist_ok=True)
            save_traces(sim.batch(rng, 20), folder / "baseline.jsonl")
            save_traces(sim.batch(rng, 10, "skips_a_tool", ["refund"]), folder / "candidate.jsonl")
            main(["generate", str(folder / "baseline.jsonl"), "-o", str(folder / "suite.json")])
            main(["gate", "--suite", str(folder / "suite.json"), "--baseline", str(folder / "baseline.jsonl"),
                  "--candidate", str(folder / "candidate.jsonl"), "--markdown", str(folder / "report.md")])
            print(f"Files are in {folder}")
            return 0
        suite = json.loads(Path(args.suite).read_text(encoding="utf-8"))
        candidate = load_traces(args.candidate)
        result = gate(suite, load_traces(args.baseline), candidate, args.alpha, args.min_drop)
        report = markdown(result, cluster_failures(candidate, suite))
        print(report)
        if args.markdown:
            _write(args.markdown, report)
        if args.junit:
            _write(args.junit, junit(result))
        return int(result.blocked)
    except (OSError, ValueError) as exc:
        print(f"agentgate: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
