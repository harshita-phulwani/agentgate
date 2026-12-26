"""How often does the gate catch injected bugs, and how often does it cry wolf?

Compares agentgate with the usual approach: fail the build if any check fails.
Everything here is simulated. Run: python benchmarks/run.py [--quick]
"""
import argparse
import json
import random
from pathlib import Path

from agentgate import sim
from agentgate.checks import evaluate
from agentgate.gate import gate
from agentgate.generate import generate_suite

parser = argparse.ArgumentParser()
parser.add_argument("--quick", action="store_true", help="fewer trials, and do not save results")
quick = parser.parse_args().quick
TRIALS, RUNS = (10 if quick else 100), 10
rng = random.Random(2027)


def any_failure(suite, candidate):
    return any(evaluate(t, suite["scenarios"][t.scenario]["checks"]) for t in candidate)


def trial(bug, rate):
    baseline = sim.batch(rng, 20)
    suite = generate_suite(baseline)
    affected = rng.sample(list(sim.SCENARIOS), 2) if bug else []
    candidate = sim.batch(rng, RUNS, bug, affected, rate)
    return gate(suite, baseline, candidate).blocked, any_failure(suite, candidate)


def measure(bug, rate=1.0, trials=TRIALS):
    hits = [trial(bug, rate) for _ in range(trials)]
    return {"agentgate": sum(h[0] for h in hits) / trials, "any_failure": sum(h[1] for h in hits) / trials}


results = {"trials_per_bug": TRIALS, "runs_per_scenario": RUNS, "flake_rate": 0.04,
           "always_on": {b: measure(b) for b in sim.BUGS},
           "intermittent_50pct": {b: measure(b, 0.5) for b in sim.BUGS},
           "no_change_false_blocks": measure(None, trials=TRIALS * 3)}
for section in ("always_on", "intermittent_50pct"):
    rows = results[section].values()
    results[section + "_mean"] = {k: round(sum(r[k] for r in rows) / len(rows), 4) for k in ("agentgate", "any_failure")}
print(json.dumps(results, indent=2))
if not quick:
    (Path(__file__).parent / "results.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
assert results["always_on_mean"]["agentgate"] >= 0.9
assert results["no_change_false_blocks"]["agentgate"] <= 0.2
