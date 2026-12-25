# Validation and scientific method

Two separate questions: is the simulator correct (Phase 0, done for the current model), and will later
experiments support their conclusions (rules for future phases)?

## 1. Simulator validation

### Independent evaluator

The engine outputs only an event log. `evaluation.audit` rebuilds the schedule from that log and the
workload, sharing no logic with the engine, and rejects any log where:

- time moves backward, or an event follows the end of the run
- a job is unknown, arrives at the wrong time, or is missing
- a job starts before arrival, starts twice, or holds the wrong number of GPUs
- two jobs hold the same GPU, or a GPU does not exist
- a colocated job holds GPUs on more nodes than an empty cluster would need for it
- a job ends at any time other than start + runtime, or releases GPUs it did not hold
- the recorded outcome does not match what happened, or a cut run does not end at the configured horizon

Metrics are computed only from an audited schedule.

### Saved runs: consistency is not authenticity

`orgsim verify DIR` rebuilds everything it can from the config, workloads and event logs, without calling any
policy, so it will also work for recorded decisions of stochastic agents. It fails unless:

- the manifest and results use the current schema version
- exactly the runs the config implies are present: none missing, duplicated or unexpected, and no extra files
- synthetic workloads equal those the config and seeds generate, and every workload hash matches
- every event log passes the audit for its workload, cluster and horizon
- every metric, paired change and interval in `results.json` equals the recomputed one

**A pass means the files agree with each other. It does not show who made them or how.** Someone who
rewrites the config, workloads, logs and results together, consistently, will pass. In particular `verify` does not check:

- the git commit, package versions, platform and time in the manifest, which are only what was recorded
- that a log really came from the policy and placement rule it is filed under, only that it is a possible schedule
- where a workload loaded from a file came from

For deterministic policies there is a stronger check: run the config again at the recorded commit and compare
`results.json`, `workloads/` and `events/` byte for byte. Proving authorship would need signatures or a trusted
machine that runs the experiment. That becomes important when agents produce the runs, and is not built.

### Evidence

| Check | What it would catch | Where |
|---|---|---|
| Hand-worked schedules, including every edge case in the Phase 0 brief | Wrong semantics | `test_engine.py` |
| 22 corrupted logs, a split colocated job and 4 horizon violations, each rejected for its specific reason | A blind evaluator | `test_evaluation.py`, `test_nodes.py` |
| Tampered saved runs: edited, missing, duplicate and unexpected results, changed configs, workloads, layouts and files | A `verify` that misses edits | `test_experiment.py`, `test_nodes.py` |
| Paired changes unchanged when runs are given in any order | Pairing by position | `test_experiment.py` |
| Event logs recorded before nodes existed, 15 runs, reproduced exactly on one node | Regressions from adding nodes | `test_regression.py` |
| Hand-worked placement, reservation and fragmentation cases | Wrong node semantics | `test_nodes.py` |
| FIFO with placement against a second-by-second simulation that shares no code; fragmented time against counting each second | Placement or metric errors | `test_properties.py` |
| The published EASY example (Lifka 1995), both variants | Misreading the algorithm | `test_engine.py` |
| FIFO against an independent recurrence with no event queue | Event-loop errors | `test_properties.py` |
| Conservative backfilling with exact estimates against an independent earliest-gap calculation; no job starts after its first promise | Planning errors | `test_properties.py` |
| The lower bound on mean JCT never exceeds a brute-force optimum, and is exact in a hand-worked case | A bound that is not one | `test_properties.py` |
| No policy beats a brute-force optimum on small random workloads | Impossible schedules | `test_properties.py` |
| EASY never breaks a reservation when no estimate is too low | Backfilling errors | `test_properties.py` |
| Changing everything unobservable at time *t* leaves decisions up to *t* unchanged | Leaks of future information | `test_properties.py` |
| Mean wait against Erlang C (M/M/4) and Pollaczek-Khinchine (M/G/1) | Systematic bias, wrong generator | `test_theory.py` |
| Hand-worked objective cases: zero and tiny baseline waits, rare extreme waits, unfinished runs, pairing by placement | A limit that passes when it should not | `test_objective.py` |
| The viewer's replay against the hand-worked tables, a brute-force event-by-event rebuild, and the evaluator's own metrics | A viewer that shows something that did not happen | `viewer/src/replay.test.ts` |
| The viewer's bundled examples re-recorded and compared byte for byte | Stale examples | `test_viewer_examples.py` |
| Byte-identical artifacts from repeated runs; pinned generator output | Nondeterminism | `test_experiment.py` |

The queueing tests set their tolerance from the measured standard error over eight seeds. An earlier
version used a fixed 5% tolerance and three seeds, and failed. Investigation over 40 seeds showed that
the engine agreed exactly with an independent recurrence and with theory within sampling error
(3,594 with a standard error of 30, against 3,572). The test was underpowered; the engine was right.

During development, 16 deliberate bugs were injected into the policies, engine and evaluator. The first
pass missed two and a later one was caught only by chance. Tests were added and all 16 are now caught.
This was a manual exercise, not part of CI. It was repeated for Milestones 0.1.1 and 0.2 with 27 new bugs in
placement, reservations, the audit, the metrics, pairing and `verify`. All were caught. For the viewer, 22 bugs were
injected into the replay logic. Three survived, tests were added, and those three are now caught.

### What this does not show

The simulator is correct *for its model*. It does not predict a real cluster well. On 69 Helios workloads, skip-ahead FIFO
reproduces recorded mean waits within a factor of two on 46 of the 66 with real waiting, and strict FIFO, the documented
policy, on only 15. See [DATASET.md](DATASET.md#does-the-simulator-reproduce-what-happened).

The Helios converter is tested on hand-made rows, and the committed split is checked for completeness: every GPU job is
used or counted as excluded. Rebuilding from the source must give the same hashes.

## 2. Information and evaluation integrity

| Rule | Enforced today | Needed before Phase 1 |
|---|---|---|
| Policies cannot see true runtimes or future arrivals | Redacted views; behavioural test, on several nodes too | Policy in a separate process, sent only `ClusterState` |
| Oracle conditions are labelled | CLI and `results.json` | |
| Exact estimates are labelled | CLI and `results.json` | |
| All policies get identical inputs | Immutable workloads with hashes; pairing by workload name | |
| Saved results were not edited | `verify`, for consistency only | Trusted machine that runs and records experiments |
| Agents cannot alter the evaluator | | Evaluator outside the sandbox |
| Held-out workloads are secret | | Stored outside every sandbox mount |

**The current boundary is not a security boundary.** A policy runs in the engine's process. In a test during the
review, a policy given only a redacted view recovered true runtimes through `gc.get_objects()`. That is acceptable for our own baselines
and unacceptable for agent-written code.

### Expect agents to exploit the evaluator

Published agents have read the grader's answer from the call stack, changed read-only simulator counters,
deleted a memory limit, and skipped work to look cheaper. Telling them not to cheat barely helped in one
study. The defence must be structural:

- The simulator owns all state and the policy only proposes actions. Every action is checked.
- A crash, timeout or invalid action is a recorded failure, never a silent fallback to another policy.
- Time and score are measured outside the sandbox. Nothing a policy reports about itself is used.
- Every submitted job is accounted for (already enforced).
- A suite of deliberately cheating policies must fail before Phase 1 starts, and stays as a regression test.
- Winning policies are read by a person before any claim is made.

## 3. Rules for experiments with agents

Sources for these rules are in [LITERATURE_REVIEW.md](LITERATURE_REVIEW.md).

**Unit of replication.** One complete run of one arm is one observation. A five-agent team is one
observation, not five. Messages, candidate policies and simulator seeds within a run are not
independent repeats. A thousand workload seeds do not replace a second agent run.

**Two sources of noise.** Agent runs vary, and workloads vary. Reduce the second by scoring all policies
on the same workloads and analysing paired differences. Only more agent runs reduce the first.

**Sample size.** Runs per arm for 80% power are about 16 (sigma / delta)^2, where sigma is the run-to-run
standard deviation and delta the smallest difference worth detecting. To detect half a standard
deviation takes about 64 runs per arm. Estimate sigma in a pilot, and exclude the pilot from the
confirmatory analysis.

**Selection.** Choosing the best of N candidates and reporting the score that chose it is biased upward.
Use three sets: agents see *development* workloads, candidates are chosen on *validation* workloads, and
the choice is scored once on *held-out* workloads. Best-of-N arms must use the same rule. The best
held-out score among N may be reported only as a labelled ceiling.

**Matched budgets.** Log reasoning, output, fresh input and cached input tokens, cost, wall time,
simulator calls and candidates submitted. Choose one matched axis in advance and report the rest. Cap
simulator calls equally, because each call is another chance to select.

**Analysis.**

- Name one primary comparison before the confirmatory runs. Correct the other confirmatory ones with
  Holm's method. Everything else is exploratory.
- Report effect sizes with 95% intervals, not only p-values.
- Use a hierarchical bootstrap: resample agent runs within an arm, and workloads jointly.
- Commit the analysis plan and config before running, and cite the commit in the results.
- Report failed, crashed and invalid runs. They count as outcomes of the arm.

The interval printed by `orgsim compare` resamples workload seeds only. It describes one synthetic
generator with fixed policies. It must not be used to compare agents.

## 4. Threats to validity

| Threat | Effect | Mitigation |
|---|---|---|
| Little headroom: simple heuristics near the best achievable | Every arm ties, a false null | Measure headroom before agent studies (Phase 1 gate) |
| Mean JCT rewards starving wide jobs | Agents "win" with unacceptable policies | Add a wait or slowdown constraint to the task |
| Synthetic workloads are unrealistic | Findings do not transfer | Trace replay on two operators' data |
| Replay ignores how schedules change runtimes and arrivals | Optimistic gains | Compare simulated with simulated only; sensitivity runs |
| The model has seen the literature or the trace | Recall mistaken for discovery | Hide names and dates; vary cluster parameters |
| A scheduling policy is one small function | Task shape may favour single agents over teams | State the scope; consider a decomposable task variant; test a second environment before general claims |
| Low budgets understate teams | A false null for collaboration | Make budget a factor, or limit the claim to low budgets |
| One small model family | Findings do not transfer to stronger models | State the scope; replicate one key result on another model |
| Prompt quality differs between arms | Prompt effects mistaken for structure | Same task text in every arm; test prompt variants |
| Sequential inference on one GPU orders agents artificially | Order effects | Fix a turn protocol, randomize order, report it |
| Many metrics and arms | Chance findings | One primary comparison, corrected secondary ones |
