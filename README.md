# OrgSim

OrgSim is a research platform for studying how autonomous AI agents should organize themselves. The central
question: **which organizational capabilities improve the performance of autonomous AI teams enough to justify
their computational cost, and under what conditions?** Behind it is a larger one: can agents that design and
restructure their own organization outperform fixed organizations and single agents on the same budget?

The first environment is GPU cluster scheduling. In later phases, agents will write scheduling policies, and an
independent simulator will score them.

**Status: Phase 0.** The simulator, the baseline policies, the evaluator and an interactive replay viewer work, and
workloads from the public SenseTime Helios trace are prepared.
**There are no AI agents yet, and there are no research results.** See [docs/PROGRESS.md](docs/PROGRESS.md).

## Quick start

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/). No GPU, server, API key or dataset is needed.

```
git clone https://github.com/AlexPeroulas/orgsim.git
cd orgsim
uv sync
uv run orgsim compare --config configs/handworked.yaml
```

```
handworked: 1 workload(s), 5 jobs, 4 GPUs, drained
policy                    unfinished  not arrived  mean JCT  mean wait  p99 wait  max wait  slowdown  p99 slowd.   jobs/h  GPU alloc
fifo                               0            0      14.6      9.800      15.0      15.0     1.460       1.700    857.1      0.774
easy_backfill                      0            0      11.8      7.000      14.0      14.0     1.300       1.600    900.0      0.812
sjf_estimate                       0            0      14.0      9.200      15.0      15.0     1.440       1.900    857.1      0.774
sjf_skip                           0            0     8.800      4.000      11.0      11.0     1.120       1.600  1,058.8      0.956
sjf_oracle [ORACLE]                0            0      10.6      5.800      14.0      14.0     1.220       1.900    900.0      0.812
sjf_skip_oracle [ORACLE]           0            0     8.800      4.000      11.0      11.0     1.120       1.600  1,058.8      0.956
```

The command also prints waits by job size and a provisional fairness check, left out here. JCT is job completion
time: completion minus submission. These five jobs can be [checked by hand](docs/SIMULATION.md#check-it-by-hand).
So can `configs/fragmentation.yaml`, in which a job waits 15 seconds although enough GPUs are free, because they are
on different nodes.

| Config | Shows |
|---|---|
| `handworked.yaml` | How the policies differ, on five jobs |
| `fragmentation.yaml` | How placement alone changes a schedule, on five jobs |
| `example.yaml` | All policies on 20 synthetic workloads, 16 GPUs on one node |
| `nodes.yaml` | The same workloads on two nodes, with three placement rules |
| `cluster.yaml` | 160 jobs on four nodes, one workload, for the viewer |
| `fairness.yaml` | EASY against `sjf_skip` on one workload, for the viewer |

## Viewer

Replays recorded runs: every GPU by node, the queue, and two policies or placement rules side by side. Needs Node 22.12+.

```
cd viewer
npm ci
npm run dev
```

It opens with four recorded examples and reads any run saved with `--out`. It contains no scheduling logic. See
[docs/VISUALIZATION.md](docs/VISUALIZATION.md).

## Commands

| Command | Purpose |
|---|---|
| `orgsim run --config FILE [--policy NAME] [--placement NAME] [--out DIR]` | Simulate one policy on the first workload |
| `orgsim compare --config FILE [--out DIR]` | Simulate every policy and placement on identical workloads, with paired changes |
| `orgsim verify DIR` | Check that a saved run is complete and consistent: re-audit its logs and recompute every result |

`--out` saves the config, provenance, workloads, event logs and metrics. It never overwrites an existing run.

Prefix commands with `uv run`. To install without uv, see [CONTRIBUTING.md](CONTRIBUTING.md).

## Design

- **The evaluator does not trust the simulator.** Metrics come from an event log that is checked independently
  for physical and accounting errors.
- **Policies see only what a real scheduler could.** True runtimes go only to policies labelled as oracles.
- **Unfinished work is never hidden.** Averages are withheld if any job did not finish.
- **Runs are reproducible.** Time is in integer seconds, and repeated runs produce identical files.

The model is deliberately simple: nodes of identical GPUs, whole-GPU requests, no preemption, and no speed penalty
for jobs that span nodes. It does not predict the behaviour of a real cluster. The
[simplifications](docs/SIMULATION.md#simplifications-compared-with-real-clusters) are listed.

## Documentation

| | |
|---|---|
| Research | [Question](docs/RESEARCH.md) · [Literature review](docs/LITERATURE_REVIEW.md) · [Experiments](docs/EXPERIMENTS.md) · [Datasets](docs/DATASET.md) |
| Method | [Simulation model](docs/SIMULATION.md) · [Scheduling objective](docs/OBJECTIVE.md) · [Validation](docs/VALIDATION.md) · [Collaboration](docs/COLLABORATION.md) |
| Engineering | [Architecture](docs/ARCHITECTURE.md) · [Agent protocol](docs/AGENT_PROTOCOL.md) · [Remote execution](docs/REMOTE_EXECUTION.md) · [Visualization](docs/VISUALIZATION.md) |
| Project | [Progress](docs/PROGRESS.md) · [Roadmap](docs/ROADMAP.md) · [Decisions](docs/DECISIONS.md) |

## Development

```
uv run pytest
uv run ruff check .
uv run mypy
```

## License

[Apache 2.0](LICENSE)
