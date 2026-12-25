# Roadmap

Milestones in dependency order. A milestone is done when its acceptance criteria are met and recorded in
[PROGRESS.md](PROGRESS.md). Experimental designs are in [EXPERIMENTS.md](EXPERIMENTS.md).

| Milestone | Deliverable | Accepted when | Needs |
|---|---|---|---|
| **0.1 Core** (done) | Engine, five policies, evaluator, CLI, tests, docs | All checks pass; hand-worked example matches | |
| **0.1.1 Integrity** (done) | Strict `verify`, pairing by workload, horizon eligibility rule, `sjf_skip_oracle` | Reported failures reproduced, then fixed with regression tests | 0.1 |
| **0.2 Placement** (done) | Nodes, colocated jobs, three placement rules, fragmentation metric, node-aware audit | Hand-worked fragmentation cases pass; one-node clusters reproduce 0.1 results exactly | 0.1.1 |
| **Replay viewer** (done) | Interactive replay of saved runs: GPUs by node, queue, time slider, two runs side by side. Scope in [VISUALIZATION.md](VISUALIZATION.md) | Matches both hand-worked examples; reads saved files only; no scheduling logic | 0.2 |
| **More baselines** (done) | Skip-ahead FIFO, conservative backfilling, EASY with shortest-first backfill | Hand-worked tests; needed before 0.6 so that agents face strong baselines | 0.2 |
| **0.3 Objective** (provisional) | Mean JCT with a P99 wait limit relative to EASY. See [OBJECTIVE.md](OBJECTIVE.md) | Implemented and reported at four limits (done); checked on Helios (done); final rule approved before any agent optimizes it (open) | 0.1, 0.4 |
| **0.4 Trace ingestion** (done) | Converter for the primary trace, with an exclusion report | Every row is converted or counted by reason; split frozen with hashes | |
| **0.5 Trace fidelity** (done, agreement only partial) | Simulated original policy against observed delays | Agreement reported, whatever it is | 0.4 |
| **0.6 Headroom** (measured; redesign needed) | Tuned parametric policy and offline reference | Gap measured on validation data; proceed or redesign decided. As recorded: under 3%. At 90% load: 17% | 0.2, 0.3, more baselines |
| **1.0 Sandbox** | Policies in an isolated process, with a suite of cheating policies | Every cheating policy fails; built-in policies give identical logs inside and outside | 0.1, container runtime |
| **1.1 Agent runtime** | Model adapter, mock agent, budget ledger | Ledger matches server token counts; limits trip; tests need no model | 1.0 |
| **1.2 Capability pilot** | One local model, plain sampling | Rate of valid policies and run-to-run spread known | 1.1, 0.6 |
| **1.3 Phase 1 study** | Score against tokens | Phase 1 conclusion written | 1.2 |
| **Remote execution** | `deploy`, `run --remote`, `status`, `results`, `cancel` | A run survives the laptop closing and verifies locally | 1.1; access approved |
| **2 to 7** | One study each | Conclusion and decision written | The previous phase |

Phases run in order: one agent (1),
then collaboration quality (2 and 3), and only then hierarchy and other fixed structures (4). Skip-ahead FIFO
and conservative backfilling were planned for 0.2. They change scheduling order, not placement, so they moved to their
own row.

## Stop conditions

- **0.6 shows little headroom** even after redesign: change the environment before studying organizations.
- **1.2 shows the model cannot write valid policies:** use a narrower interface or a stronger model.
- **Phase 2 cannot be powered** within the available compute: narrow the claim or the arms, never the runs.
