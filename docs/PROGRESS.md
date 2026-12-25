# Progress

Last updated: 2026-12-24. Update this file in every change that alters project state.

## State

**Phase 0, Milestones 0.1, 0.1.1 and 0.2 are complete.** Later milestones and phases have not started. There is no
agent code, no viewer, no trace data, and no research result.

### Working

- Event-driven simulator for nodes of identical GPUs with non-preemptive jobs, some of which must stay on one node
- Policies: `fifo`, `easy_backfill`, `sjf_estimate`, `sjf_skip`, and the oracles `sjf_oracle` and `sjf_skip_oracle`
- Placement rules, combined freely with any policy: `first_fit`, `best_fit`, `worst_fit`
- Independent evaluator that audits event logs, including node placement, before computing metrics
- Fragmentation metric: share of time a job is blocked by node boundaries alone
- Seeded synthetic workloads and JSON workload files
- `orgsim run`, `compare` and `verify`; saved runs with provenance
- 225 tests, strict type checking, linting, and a CI workflow for Linux and Windows on Python 3.11 and 3.14

### Verified how

All tests, lint and type checks pass on Windows 11 with Python 3.14. Both documented installation methods were
tested from a clean copy. **The CI workflow has not run yet**, because nothing has been pushed. Linux and Python
3.11 are therefore untested.

### Fixed in 0.1.1 after an outside review

| Finding | Reproduced | Now |
|---|---|---|
| `verify` accepted edited, missing or duplicate results | yes | Everything recomputable is recomputed and compared |
| Paired changes followed list order | yes, -50% instead of -54% | Paired by workload name; bad pairings raise an error |
| Runs cut by a horizon could look comparable | yes | Job-time averages and paired changes need drained runs |
| The oracle `sjf_skip` result could not be reproduced | yes | `sjf_skip_oracle`, pinned by a test |

### Not implemented

GPU types, GPU sharing, speed loss across nodes, preemption, users and fair share, trace ingestion, sandboxing, the
agent runtime, remote execution, and the viewer.

## Decisions needed from the maintainer

1. **Objective.** What limit on extreme waits should accompany mean JCT? (D16 in [DECISIONS.md](DECISIONS.md))
2. **Viewer.** Approve the scope in [VISUALIZATION.md](VISUALIZATION.md) and the start of work.
3. **Name.** Keep "OrgSim" or rename, for example to "Inference Inc."? (D20) "OrgSim" is already used by at least two
   related repositories.
4. **Helios download**, when Milestone 0.4 starts.

The research question, the choice of traces and the order of phases were approved on 24 December 2026 (D17 to D19).

## Known issues

- Mean JCT alone favours `sjf_skip`, which delays wide jobs severely. This needs decision 1.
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

**Replay viewer** ([VISUALIZATION.md](VISUALIZATION.md), [ROADMAP.md](ROADMAP.md)), once approved. The saved files
already contain everything it needs, and a test proves that by rebuilding the cluster from them. Start with
`configs/fragmentation.yaml`, whose schedules are worked out by hand.

Milestone 0.3 needs decision 1. Milestone 0.4 needs decision 4.
