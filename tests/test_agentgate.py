import json
import random
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree

from agentgate import Step, Trace, Tracer, load_traces, sim
from agentgate.checks import evaluate
from agentgate.cli import main
from agentgate.cluster import cluster_failures
from agentgate.gate import fisher_worse, gate
from agentgate.generate import generate_suite
from agentgate.report import junit, markdown


def trace(tools=(), output="", **kw):
    return Trace("s", output=output, steps=[Step("tool", t) for t in tools], **kw)


def fails(t, kind, value=None):
    return bool(evaluate(t, [{"type": kind, "value": value}]))


class Checks(unittest.TestCase):
    def test_tool_checks(self):
        t = trace(["a", "b", "c"])
        self.assertFalse(fails(t, "tool_order", ["a", "c"]))
        self.assertTrue(fails(t, "tool_order", ["c", "a"]))
        self.assertTrue(fails(t, "tool_called", "z"))
        self.assertTrue(fails(t, "tool_not_called", "b"))

    def test_loops_need_identical_arguments(self):
        same = Trace("s", steps=[Step("tool", "get", {"page": 1}) for _ in range(5)])
        paging = Trace("s", steps=[Step("tool", "get", {"page": i}) for i in range(5)])
        self.assertTrue(fails(same, "max_repeats", 2))
        self.assertFalse(fails(paging, "max_repeats", 2))

    def test_recovered_tool_error_is_not_a_failure(self):
        t = Trace("s", steps=[Step("tool", "a", error="Timeout"), Step("tool", "a", output=1)])
        self.assertFalse(fails(t, "no_error"))

    def test_unknown_check_is_rejected(self):
        with self.assertRaises(ValueError):
            evaluate(trace(), [{"type": "typo"}])


class Generation(unittest.TestCase):
    def test_every_good_trace_passes_its_own_suite(self):
        traces = sim.batch(random.Random(1), 20)
        suite = generate_suite(traces)
        for t in traces:
            if t.ok:
                self.assertEqual(evaluate(t, suite["scenarios"][t.scenario]["checks"]), [])

    def test_volatile_facts_are_not_mined(self):
        suite = generate_suite([trace(output="Total $10.00 ref 111"), trace(output="Total $10.00 ref 222")])
        values = [c.get("value") for c in suite["scenarios"]["s"]["checks"]]
        self.assertIn("$10.00", values)
        self.assertNotIn("111", values)

    def test_checks_that_catch_a_known_failure_are_marked(self):
        suite = generate_suite([trace(["a"]), trace(["a", "drop_table"], ok=False)])
        marked = [c for c in suite["scenarios"]["s"]["checks"] if c.get("catches_known_failure")]
        self.assertIn("drop_table", [c.get("value") for c in marked])

    def test_scenario_without_a_good_trace_is_reported(self):
        self.assertEqual(generate_suite([trace(ok=False)])["skipped_without_good_trace"], ["s"])


class Gate(unittest.TestCase):
    suite = {"scenarios": {"s": {"checks": [{"type": "output_contains", "value": "yes"}]}}}

    def runs(self, good, bad):
        return [trace(output="yes")] * good + [trace(output="no")] * bad

    def test_fisher_matches_hand_computed_value(self):
        self.assertAlmostEqual(fisher_worse(5, 5, 0, 5), 1 / 252)
        self.assertAlmostEqual(fisher_worse(5, 5, 5, 5), 1.0)

    def test_clear_regression_blocks(self):
        self.assertTrue(gate(self.suite, self.runs(20, 0), self.runs(2, 8)).blocked)

    def test_one_flake_does_not_block_but_is_watched(self):
        result = gate(self.suite, self.runs(20, 0), self.runs(9, 1))
        self.assertFalse(result.blocked)
        self.assertEqual(result.rows[0].status, "watch")

    def test_improvement_never_blocks(self):
        self.assertFalse(gate(self.suite, self.runs(5, 15), self.runs(10, 0)).blocked)

    def test_missing_scenario_blocks(self):
        self.assertTrue(gate(self.suite, self.runs(5, 0), []).blocked)


class ClusteringAndReports(unittest.TestCase):
    def test_same_cause_groups_across_ids_and_scenarios(self):
        traces = [Trace(f"s{i % 2}", error=f"TimeoutError: call {i}000 took {i}s") for i in range(6)]
        traces += [Trace("s0", error="KeyError: 'amount'") for _ in range(3)]
        self.assertEqual([len(c.traces) for c in cluster_failures(traces)], [6, 3])

    def test_reports_survive_hostile_text(self):
        suite = {"scenarios": {"a|<b>\"": {"checks": [{"type": "no_error"}]}}}
        bad = [Trace("a|<b>\"", error="boom | <x> & \x00")] * 5
        result = gate(suite, [Trace("a|<b>\"")] * 20, bad)
        ElementTree.fromstring(junit(result).encode())
        row = [l for l in markdown(result).splitlines() if "boom" in l][0]
        self.assertEqual(row.replace("\\|", "").count("|"), 7)


class EndToEnd(unittest.TestCase):
    def test_tracer_records_calls_and_errors(self):
        tracer = Tracer()
        with self.assertRaises(ZeroDivisionError):
            with tracer.run("math") as run:
                run.tool("add", lambda a, b: a + b, a=1, b=2)
                run.tool("div", lambda a: a / 0, a=1)
        t = tracer.traces[0]
        self.assertEqual(t.steps[0].output, 3)
        self.assertIn("ZeroDivisionError", t.error)

    def test_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(main(["demo", "--dir", d]), 0)
            base, cand, suite = (str(Path(d) / f) for f in ("baseline.jsonl", "candidate.jsonl", "suite.json"))
            args = ["gate", "--suite", suite, "--baseline", base, "--candidate"]
            self.assertEqual(main([*args, cand]), 1)
            self.assertEqual(main([*args, base]), 0)
            self.assertEqual(main([*args, "missing.jsonl"]), 2)
            self.assertEqual(len(load_traces(base)), 160)
            json.loads(Path(suite).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
