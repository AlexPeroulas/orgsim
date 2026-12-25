# Decision log

Newest last. To change a decision, add an entry that supersedes it; do not edit history. "Open" means the
maintainer needs to decide.

### D1. Build a small simulator instead of adopting one
No candidate was found that combines Python policies, enforced hiding of true runtimes, exact replay, Windows
support and a permissive license. SPARS (MIT) came closest but hides runtimes by convention and models whole nodes.
Batsim is LGPL C++ for Linux. SimPy would work, but its coroutines obscure the order of same-time events, which is
what we most need to control. The core is about 70 lines, cheap to own. The risk is errors that an established
simulator would have fixed. We reduce it with an independent evaluator, reference algorithms, queueing theory and a
published worked example. A comparison with Batsched's EASY on Linux is still worth doing.

### D2. Integer seconds
Float times make equal times unequal after rounding, which changes event order. Integers make ties exact and
runs identical across platforms. Cost: jobs shorter than a second round up to one.

### D3. The evaluator audits a log and does not trust the engine
The engine could compute metrics directly with less code. Then one accounting bug would corrupt both the
schedule and its score unnoticed. A log also gives replay, saved evidence and a viewer format for free.

### D4. Policies get redacted views; oracles get a different type
An honour system ("do not read `runtime`") fails silently. With separate types, a non-oracle policy that reads
`runtime` crashes. This prevents accidents, not attacks: agent-written code needs process isolation.

### D5. One pool of GPUs, no nodes, in the first version (superseded by D22)
It makes every schedule checkable by hand and allows comparison with queueing theory. It also hides
fragmentation, a central problem in GPU clusters. Placement is therefore the first planned extension, and no
claim about real clusters should be made without it.

### D6. Estimates are advisory and multiplicative
`estimate = runtime x Uniform(low, high)` covers exact, padded and two-sided errors with one setting. Killing
jobs at their estimate was rejected: large GPU traces have no user limits, and killing changes the work done.

### D7. Two versions of estimate-based SJF
`sjf_estimate` stops at the first job that does not fit; `sjf_skip` continues. They differ substantially. The
second was added after a probe showed it had the best mean JCT of all, better than oracle SJF. Leaving out a
strong simple baseline would have made later agents look better than they are.

### D8. Averages are null when work is unfinished
Averaging completed jobs rewards abandoning hard ones. Null is inconvenient on purpose. A clearly named lower
bound is always available.

### D9. Standard-library random numbers, one stream per attribute
Changing the estimate model leaves arrivals and runtimes untouched, so conditions stay paired. A test pins the
output, because the standard library does not promise identical distributions across versions.

### D10. Paired percentage change with a bootstrap over seeds
Load varies widely between seeds, so unpaired averages are noisy. The interval covers synthetic seeds only and
must not be used to compare agents, which need repeated agent runs.

### D11. uv with a committed lock file, and a pip fallback
Reproducible installs matter for research code. uv is not required.

### D12. AGENTS.md is the only instruction file
`CLAUDE.md` imports it, so different coding agents cannot receive conflicting rules.

### D13. Phase 2 is a replication and boundary study
Close versions were published in 2026 with conflicting results. Presenting it as a discovery would be wrong.
It is still needed: it calibrates this environment and gives Phase 3 its baseline.

### D14. Headroom gate before any agent experiment
On the example workload, better information improves the best heuristic by only 1.5%. If little improvement is
possible, every arm ties and a null result means nothing. See Phase 1 in [EXPERIMENTS.md](EXPERIMENTS.md).

### D15. Helios or Alibaba v2020 as the primary trace (closed by D18)
The brief names Alibaba v2020. The research favours Helios as primary and Alibaba as external validation, mainly
because many Alibaba tasks reportedly lack end times and Helios's real scheduler can be simulated and checked.
See [DATASET.md](DATASET.md). Nothing in the code depends on the answer yet.

### D16. What objective agents will optimize (closed provisionally by D26)
Mean JCT alone rewards starving wide jobs: `sjf_skip` wins on it with about 2.6 times FIFO's worst wait.
Recommendation: minimize mean JCT subject to a limit on P99 bounded slowdown or maximum wait. A weighted composite
score was rejected because its weights are arbitrary.

### D17. The research question is refined
Approved 2026-12-24: *Which organizational capabilities improve the performance of autonomous AI teams enough to
justify their computational cost, and under what conditions?* The original question about self-organizing agents
remains the overarching motivation. See [RESEARCH.md](RESEARCH.md).

### D18. Helios first, Alibaba v2020 later
Approved 2026-12-24. Closes D15. Neither trace may be downloaded without separate approval.

### D19. Individual ability and collaboration quality come before hierarchy
Approved 2026-12-24. A hierarchy of agents that cannot do the task or share information usefully tests nothing.
Phase 4 therefore has an entry condition in [EXPERIMENTS.md](EXPERIMENTS.md).

### D20. The name stays "OrgSim" for now (extended by D30)
"Inference Inc." is being considered. Renaming gets more expensive once results, links or packages exist.

### D21. `verify` checks consistency, runs are paired by name, and only drained runs are compared
An outside review found that `verify` accepted an edited percentage and a missing run, and that paired changes
followed list order (-50% instead of -54% on the example when reversed). `verify` now recomputes everything that can be
recomputed. It does not prove who produced a run; see [VALIDATION.md](VALIDATION.md). Mean JCT is compared only if every
run drained. Comparing just the drained workloads was rejected because it selects easy ones.

### D22. The policy chooses the job, a separate rule chooses the node
Letting policies return nodes would allow smarter placement, but every policy would have to implement it, and the
effects of order and placement could not be separated. The cost: EASY cannot steer a backfilled job away from the
reserved node. If agents are to design placement too, add a second interface then.

### D23. `colocated` is a yes-or-no property of a job
A limit on the number of nodes, or a slowdown for spanning them, would be more realistic. Both need numbers we do not
have. Two extremes bound the effect, and default to "no" so that old workloads and their hashes keep their meaning.

Extended by D31.

### D24. Fragmentation is measured as time blocked by node boundaries alone
It can be checked by hand, needs no assumptions and is zero on one node. The measure of
[Weng et al. 2023](https://www.usenix.org/system/files/atc23-weng.pdf) also counts plain shortage and needs a
distribution of future jobs. The cost of fragmentation is measured separately, by running the same workload on one node.

### D25. Schema version 3
Version 2 added the comparison section to `results.json`. Version 3 added the cluster layout, the placement rule of each
run and one folder per policy for event logs. `verify` rejects older versions instead of guessing. No older results were
published, so there is no converter. Bootstrap resamples are now shared by all conditions, which changed the last
digit of some intervals.

### D26. Provisional objective: mean JCT, with P99 wait within 125% of EASY's
Decided 2026-12-24. The comparison uses the same workload and placement rule. The threshold is a starting point, not an
established value, so results are always reported at 100, 125, 150 and 200%. A 60 s floor handles baselines of zero or
a few seconds. Maximum and extreme waits are reported beside it, because P99 cannot see fewer than 1% of the jobs. It
must be tested on Helios before any agent is optimized against it. See [OBJECTIVE.md](OBJECTIVE.md).

### D27. Schema version 4
Adds P99 wait, P99 bounded slowdown, wait by GPUs and by true runtime, and the `objective` section to `results.json`.
Event logs and workloads are unchanged. Older runs must be recorded again.

### D28. The viewer replays files and shares no code with Python
Python could have precomputed frames, which would be simpler to draw but would put unverified numbers between the log
and the screen. Instead the viewer rebuilds state from events, and its tests compare the result with the evaluator's
metrics. React, Vite and plain SVG are enough. D3, a state library and a component kit were left out.

### D29. The viewer's examples are committed run artifacts
An exception to "never commit run artifacts": the viewer must work at first launch, without Python. They are small
(under 1 MB), contain only synthetic data, leave out `manifest.json`, and are checked byte for byte by a test.

### D30. "Inference Inc." is the visual brand of the website
Decided 2026-12-24. OrgSim remains the name of the project, package, repository and command.

### D31. A colocated job may use as many nodes as it needs, and no more
Until now a colocated job wider than a node was rejected. In Helios such jobs exist: its paper describes packing into as
few nodes as possible and gives the example of a 16-GPU job waiting for two free 8-GPU nodes. Marking them as "may be
spread anywhere" would have hidden their hardest constraint. For jobs that fit on one node nothing changed, so
existing workloads, results and the schema version keep their meaning.

### D32. Conservative backfilling plans again at every call
Published versions either keep old promises and compress the schedule, or plan again. Planning again needs no stored state,
so the policy is a function of what it is shown, like all others. The cost is speed, and on several nodes a promise may
move.

### D33. A Helios workload is one virtual cluster for one month
A VC owns its nodes and has its own queue, so it is a cluster of its own. A month gives enough jobs for a P99, and constant
capacity for most VCs. Months start with the jobs that were really running and queued, which replaces the planned 7-day
warm-up: discarding a week would lose a quarter of the data. Changing capacity was not added to the engine, because
enough months without it remain. The exclusion rules and their counts are in [DATASET.md](DATASET.md).

### D34. The Helios split is frozen
Frozen 2026-12-24, before any policy was run on it, in `configs/helios_split.json` with a hash for every workload.
Development is April to June, validation July, held-out August and September plus all of Uranus. The converter fails if its
output differs. Changing the split, the estimates or the exclusion rules after an agent has been tuned invalidates the
held-out results.

### D35. Helios studies are scripts, not features
`studies/` holds scripts for the development and validation splits. They use the engine and evaluator directly, because a config
describes one cluster and Helios has one per workload. They save results but no event logs, so `orgsim verify` does not apply. To check one, run
it again and compare. The tuned policy lives there too: it is a reference, not a baseline.

### D36. The headroom gate failed on Helios as recorded
An oracle with hindsight beats skip-ahead FIFO by under 3%, against a threshold of 10% fixed beforehand. Proposed, not decided: scale
arrivals so that every workload has 90% load, where the same measure gives 17% on validation. The alternative of keeping only congested workloads was
rejected: fewer than half are left, and choosing them by simulated waits would tie the held-out set to a policy.
