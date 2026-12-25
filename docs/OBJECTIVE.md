# Scheduling objective (provisional)

**Minimize mean job completion time (JCT), subject to: P99 wait is at most 125% of EASY backfilling's P99 wait on the
same workload with the same placement rule, or 60 s if that is more.**

The 125% is a starting point chosen by the maintainer. It is not taken from the literature and has not been checked
against a historical trace. Do not cite it as a standard. It stays provisional until it has been tested on Helios.

`orgsim compare` evaluates it whenever `easy_backfill` is among the policies, and saves it in `results.json` under
`objective`. The viewer's "Fairness tradeoff" example shows
the problem it addresses, on one workload. Code: `src/orgsim/objective.py`. Tests: `tests/test_objective.py`.

## Why this form

- Mean JCT alone rewards starvation. On the example config `sjf_skip` has the best mean JCT of the non-oracle policies
  (1,795 s against 2,568 s for EASY), while 8-GPU jobs wait 6,936 s on average against 4,063 s, and the average worst
  wait is three times EASY's.
- A limit relative to EASY adapts to load. A fixed limit in seconds would be trivial on a quiet cluster and impossible on
  an overloaded one.
- A weighted score was rejected: its weights would be arbitrary and would hide the tradeoff.

## Rules

| Case | Treatment |
|---|---|
| Pairing | Each run is compared with EASY on the same workload **and** the same placement rule |
| Several workloads | The number of workloads within the limit is reported. Waits are never pooled or averaged first |
| EASY's P99 wait is 0 | The ratio is undefined and reported as missing. The 60 s floor decides |
| EASY's P99 wait is a few seconds | The floor decides, and the run is counted in `floor_decided` |
| A run did not drain, or has no jobs | Not evaluated. Dropping unfinished jobs would hide exactly the longest waits |
| EASY is not in the config | Not evaluated |

The 60 s floor is also arbitrary. It decided no run in the tables below.

## Sensitivity (exploratory, synthetic workloads only)

Workloads out of 20 on which each policy is within the limit. Reproduce with `configs/example.yaml` and
`configs/nodes.yaml`.

| One node, 16 GPUs | 100% | 125% | 150% | 200% | Median ratio | Met, but hides an extreme wait |
|---|---:|---:|---:|---:|---:|---:|
| `fifo` | 0 | 7 | 16 | 19 | 1.33 | 0 |
| `sjf_estimate` | 3 | 4 | 8 | 13 | 1.65 | 0 |
| `sjf_skip` | 4 | 6 | 9 | 15 | 1.55 | 3 |
| `sjf_oracle` (oracle) | 4 | 5 | 9 | 14 | 1.60 | 2 |
| `sjf_skip_oracle` (oracle) | 4 | 8 | 12 | 18 | 1.38 | 5 |

| Two nodes of 8 GPUs | 100% | 125% | 150% | 200% | Median ratio |
|---|---:|---:|---:|---:|---:|
| `fifo` / `first_fit` | 0 | 1 | 1 | 5 | 2.40 |
| `sjf_skip` / `first_fit` | 0 | 1 | 2 | 8 | 2.19 |
| `sjf_skip` / `best_fit` | 0 | 0 | 1 | 7 | 2.72 |
| `sjf_skip` / `worst_fit` | 0 | 0 | 1 | 3 | 3.28 |

What this shows:

- **No current policy beats EASY on mean JCT and reliably stays within 125%.** `sjf_skip` does so on 6 of 20 one-node
  workloads. Under this objective EASY is the policy to beat, not `sjf_skip`.
- **The conclusion depends on the threshold.** From 125% to 200%, `sjf_skip` goes from 6 to 15 of 20. Any result that
  uses this objective must report all four limits.
- "Hides an extreme wait" counts workloads within the 125% limit on which some job still waited over twice EASY's
  maximum. It happens in half of `sjf_skip`'s 6 passes. P99 alone is not enough.

## Limitations

1. **P99 cannot see fewer than 1% of the jobs.** With 500 jobs, five can starve without moving it. This is why maximum
   wait, jobs beyond the limit and extreme waits are always reported next to it. A hard limit on the maximum was not
   added, because a maximum is one job and is noisier still.
2. **P99 is an estimate from very few jobs.** With 500 jobs it is the sixth-longest wait. With 100 or fewer it is the
   maximum. Short workloads can pass or fail because of one job.
3. **It pools all jobs.** The jobs that suffer are usually the widest ones. The wait by GPUs requested shows this; the
   limit does not.
4. **It is relative.** If EASY treats some jobs badly on a workload, the limit allows the same.
5. **Being within the limit on most workloads is not being within it on all.** Which share is enough is not decided.

## Needed before it stops being provisional

- The same table on Helios workloads long enough for a stable P99, with uncertainty.
- A decision on limitations 1 and 5: a second constraint on the widest jobs or the maximum, and the required share.
- The final rule fixed before any agent is optimized against it.

## Metrics reported with it

Maximum wait, P99 wait, P99 bounded slowdown, wait by GPUs requested, wait by true runtime (under 5 min, 5-30 min,
30 min-2 h, 2 h and over), throughput, GPU allocation and fragmentation. Definitions are in
[SIMULATION.md](SIMULATION.md). The runtime groups use true runtimes, so they are a retrospective analysis, never
an input to a policy. Their bounds are for readability and have no other significance.
