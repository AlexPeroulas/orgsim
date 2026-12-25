# Progress

Last updated: 2026-12-24. Update this file in every change that alters project state.

## State

**Phase 0 is complete except for two decisions by the maintainer** (below). Baselines, Helios ingestion, the fidelity check, the test of
the objective and the headroom measurement are done. Later phases have not started. There is no agent code. All results are exploratory.

### Main findings (Helios, 24 December 2026)

1. **Skip-ahead FIFO is the policy to beat**, not EASY: 5.7% lower mean JCT on development, 10.6% on validation, and within the
   wait limit on every workload.
2. **As recorded, Helios leaves almost nothing to improve**: under 3% even for an oracle. At 90% load the oracle gains 17%.
3. **The 125% limit is reasonable, but not on every single workload**, because P99 moves by more than 25% through noise alone in about 6% of cases.
4. **The simulator reproduces recorded waits only roughly.** The real scheduler was not strict FIFO.

### Working

- Event-driven simulator for nodes of identical GPUs with non-preemptive jobs, some of which must use as few nodes as possible
- Policies: `fifo`, `fifo_skip`, `easy_backfill`, `easy_sjbf`, `conservative_backfill`, `sjf_estimate`, `sjf_skip`, and
  the oracles `sjf_oracle` and `sjf_skip_oracle`
- Placement rules, combined freely with any policy: `first_fit`, `best_fit`, `worst_fit`
- Independent evaluator that audits event logs, including node placement, before computing metrics
- Fragmentation metric: share of time a job is blocked by node boundaries alone
- Seeded synthetic workloads and JSON workload files
- `orgsim run`, `compare` and `verify`; saved runs with provenance
- Provisional objective: mean JCT with a P99 wait limit relative to EASY, reported at four limits
- Helios converter and frozen split: 69 development, 27 validation and 130 held-out workloads
- Study scripts for fidelity, baselines, P99 noise and headroom; lower bound on mean JCT
- Replay viewer: two runs side by side, playback, charts, job inspector, four recorded examples, and any saved run
- Python and viewer tests, strict type checking, linting, and a CI workflow for Linux and Windows on Python
  3.11 and 3.14, plus the viewer

### Verified how

All tests, lint and type checks pass on Windows 11 with Python 3.14. Both documented installation methods were
tested from a clean copy at Milestone 0.2. The viewer was operated and inspected in Chrome at 1280 to 1920 pixels
wide; other browsers are untested. CI passed on Linux and Windows with Python 3.11 and 3.14 for commit `bca538a`.

### Fixed in 0.1.1 after an outside review

| Finding | Reproduced | Now |
|---|---|---|
| `verify` accepted edited, missing or duplicate results | yes | Everything recomputable is recomputed and compared |
| Paired changes followed list order | yes, -50% instead of -54% | Paired by workload name; bad pairings raise an error |
| Runs cut by a horizon could look comparable | yes | Job-time averages and paired changes need drained runs |
| The oracle `sjf_skip` result could not be reproduced | yes | `sjf_skip_oracle`, pinned by a test |

### Not implemented

GPU types, GPU sharing, speed loss across nodes, preemption, users and fair share, CPU limits, sandboxing, the
agent runtime, and remote execution.

## Decisions needed from the maintainer

1. **Scale Helios arrivals to 90% load?** Recommended. Without it an agent has almost nothing to find. The workloads are then semi-synthetic.
2. **Final objective:** within 125% of EASY's P99 wait on at least 90% of the workloads? Recommended. Optionally a limit for the widest jobs too.
3. **Start Phase 1?** It needs a sandbox (1.0) and a model runtime (1.1) first.

The research question, the choice of traces and the order of phases were approved on 24 December 2026 (D17 to D19).

## Known issues

- Mean JCT and P99 on a single workload are noisy: shifting arrivals by under a minute changes EASY's mean wait by up to half.
- Helios has no runtime estimates, CPU limits, cancelled queued jobs or node failures. See [DATASET.md](DATASET.md#helios-in-orgsim).
- Conservative backfilling is slow on long queues. It was left out on workloads of over 10,000 jobs.
- The viewer's limits are listed in [VISUALIZATION.md](VISUALIZATION.md#the-replay-viewer).
- Fragmentation results come from one synthetic generator with every multi-GPU job colocated. `best_fit` was not
  reliably better than `first_fit`.
- A saved run that passes `verify` is consistent, not authenticated.
- Policies run in the engine's process. **Do not run untrusted policy code.**
- A policy cannot ask to be called at a chosen time, and cannot choose nodes.
- Long, overloaded workloads are slow; see [SIMULATION.md](SIMULATION.md#performance).
- The literature review was compiled by AI agents. Read a paper before citing it.

## Next task

After the decisions above: 1.0, the sandbox, with a suite of cheating policies. Then 1.1 with a mock model. The design is in
[EXPERIMENTS.md](EXPERIMENTS.md#proposed-first-experiment-not-approved).
