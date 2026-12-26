<p align="center"><img src="docs/hero.svg" alt="agentgate: catch agent regressions before they ship" width="100%"></p>

<p align="center">
<a href="https://github.com/harshita-phulwani/agentgate/actions/workflows/ci.yml"><img alt="CI status" src="https://github.com/harshita-phulwani/agentgate/actions/workflows/ci.yml/badge.svg"></a>
<img alt="python: 3.11+" src="https://img.shields.io/badge/python-3.11%2B-3776ab?style=flat-square">
<img alt="dependencies: none" src="https://img.shields.io/badge/dependencies-none-2ea44f?style=flat-square">
<img alt="cost: free" src="https://img.shields.io/badge/cost-free-2ea44f?style=flat-square">
<img alt="license: MIT" src="https://img.shields.io/badge/license-MIT-555?style=flat-square">
</p>

**Agents fail at random, so a red test tells you little.** agentgate learns regression checks from your own traces, compares a new release with the old one statistically, and blocks it only when it is really worse.

## Results

<p align="center"><img src="docs/results.svg" alt="Bar chart: agentgate blocks every always-on bug and almost no healthy release" width="100%"></p>

Measured on 100 simulated releases for each of 7 bug types, with 10 runs per scenario. All traces come from a [simulated agent](src/agentgate/sim.py), so expect different numbers on yours.

## Quick start

```sh
pip install git+https://github.com/harshita-phulwani/agentgate
agentgate demo
```

The demo gates a release that forgets to look up the order before refunding it:

```text
## agentgate: ⛔ blocked

| refund | 19/20 | 0/10 | 0.000 | ⛔ block | tool 'find_order' was not called (x10) ...
| track  | 18/20 | 10/10 | 1.000 | ✅ pass |  |
```

## How it works

```mermaid
flowchart LR
  A[Traces from production] --> B[Mine checks<br/>that every good run passes]
  B --> C[suite.json<br/>review it like code]
  D[Candidate runs] --> E{Worse than baseline?<br/>Fisher exact test}
  C --> E
  E -->|no| F[Ship]
  E -->|yes| G[Block, with failures<br/>grouped by cause]
```

1. **Record.** Wrap your tools with the tracer, or write the [JSON Lines format](src/agentgate/trace.py) yourself.
2. **Generate.** A check survives only if every known-good run passes it. Order numbers and other changing facts drop out on their own.
3. **Gate.** Each scenario is tested with a correction for multiple comparisons, and the whole suite once more. A scenario that was never run also blocks.

## Use it on your agent

```python
from agentgate import Tracer

tracer = Tracer()
with tracer.run("refund", input="Refund order A-1042") as run:
    order = run.tool("find_order", find_order, order_id="A-1042")
    run.llm("answer", output="...", tokens=180)
    run.finish("Refunded $42.50 for order A-1042.")
tracer.save("candidate.jsonl")
```

```sh
agentgate generate baseline.jsonl -o suite.json
agentgate gate --suite suite.json --baseline baseline.jsonl --candidate candidate.jsonl
```

The gate exits with 1 when it blocks. `--markdown` and `--junit` write reports. In GitHub Actions:

```yaml
- uses: harshita-phulwani/agentgate@main
  with: { suite: suite.json, baseline: baseline.jsonl, candidate: candidate.jsonl }
```

<details>
<summary><b>All check types</b></summary>

| Check | Fails when |
|---|---|
| `no_error` | the run or its last step raised an error |
| `output_contains`, `output_excludes`, `output_matches` | the answer lacks a fact, has a forbidden one, or misses a pattern |
| `tool_called`, `tool_not_called`, `tool_order` | tools were skipped, forbidden or out of order |
| `max_steps`, `max_tokens` | the run got much longer or more expensive |
| `max_repeats` | the same call repeats with the same arguments |

</details>

## Limits

- Checks cover structure and facts, not tone or reasoning quality.
- Small changes need more runs. With 10 runs per scenario it misses about 9% of bugs that show up half of the time.
- Mined checks can be too strict. Read `suite.json` before you rely on it.

## Development

```sh
git clone https://github.com/harshita-phulwani/agentgate
cd agentgate
pip install -e .
python -m unittest discover -s tests
python benchmarks/run.py          # rewrites benchmarks/results.json
```

The parts: [generate](src/agentgate/generate.py), [gate](src/agentgate/gate.py), [cluster](src/agentgate/cluster.py), [checks](src/agentgate/checks.py).

## License

[MIT](LICENSE)
