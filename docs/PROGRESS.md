# Progress

Last updated: 2026-12-24. Update this file in every change that alters project state.

## State

**Phase 0, Milestones 0.1, 0.1.1, 0.2 and the replay viewer are complete.** The scheduling objective is implemented
but provisional. Later phases have not started. There is no agent code, no trace data, and no research result.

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

GPU types, GPU sharing, speed loss across nodes, preemption, users and fair share, trace ingestion, sandboxing, the
agent runtime, and remote execution.

## Decisions needed from the maintainer

1. **Next milestone.** More baselines, or trace ingestion (0.4)?
2. **Helios download**, 36 MB, needed for 0.4.
3. **Objective, later.** Whether to add a second constraint on the widest jobs, and on what share of workloads the
   limit must hold. Better decided with Helios data. See [OBJECTIVE.md](OBJECTIVE.md).

The research question, the choice of traces and the order of phases were approved on 24 December 2026 (D17 to D19).

## Known issues

- **No current policy beats EASY on mean JCT and reliably stays within the provisional limit.** `sjf_skip` does so on 6
  of 20 one-node workloads, and in half of those some job still waits over twice EASY's maximum.
- The 125% limit has not been checked against real data, and the conclusion changes with the threshold.
- The viewer's limits are listed in [VISUALIZATION.md](VISUALIZATION.md#the-replay-viewer).
- True runtimes improve `sjf_skip` by only about 1.5% on the example workload. This does **not** show that it is near
  optimal. Headroom has not been measured.
- Fragmentation results come from one synthetic generator with every multi-GPU job colocated. `best_fit` was not
  reliably better than `first_fit`.
- A saved run that passes `verify` is consistent, not authenticated.
- Policies run in the engine's process. **Do not run untrusted policy code.**
- A policy cannot ask to be called at a chosen time, and cannot choose nodes.
- Long, overloaded workloads are slow; see [SIMULATION.md](SIMULATION.md#performance).
- The literature review was compiled by AI agents. Read a paper before citing it.

## Next task

Recommended: **More baselines** ([ROADMAP.md](ROADMAP.md)): skip-ahead FIFO, conservative backfilling, and EASY with
shortest-first backfill. They need no data and matter more now: under the provisional objective EASY is hard to beat,
so agents must be compared with stronger policies of its kind. Then 0.4, once the Helios download is approved.
