# Scheduling objective (provisional)

**Minimize mean job completion time (JCT), subject to: P99 wait is at most 125% of EASY backfilling's P99 wait on the
same workload with the same placement rule, or 60 s if that is more.**

The 125% is a starting point chosen by the maintainer. It is not taken from the literature. Do not cite it as a
standard. It has now been [tested on Helios](#on-helios-exploratory-development-months), which supports keeping it with one
change that the maintainer has to approve.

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

## On Helios (exploratory, development months)

69 workloads with `best_fit`; [DATASET.md](DATASET.md) describes them. Changes in mean JCT are paired with EASY and averaged as ratios,
with 95% intervals that resample virtual clusters.

| Policy | Mean JCT against EASY | 100% | 125% | 150% | 200% | Met 125%, but hides an extreme wait |
|---|---:|---:|---:|---:|---:|---:|
| `fifo_skip` | **-5.7%** [-10.5, -2.0] | 65 | **69** | 69 | 69 | 0 |
| `sjf_skip` | -3.8% [-9.3, 1.1] | 37 | 51 | 56 | 61 | 6 |
| `easy_sjbf` | -0.2% [-2.2, 1.8] | 47 | 61 | 63 | 66 | 1 |
| `easy_backfill` | 0 | 69 | 69 | 69 | 69 | 0 |
| `conservative_backfill` (63 workloads) | +18.6% [9.7, 29.5] | 32 | 43 | 51 | 53 | 1 |
| `sjf_estimate` | +32.0% [19.6, 47.3] | 15 | 21 | 26 | 34 | 0 |
| `fifo` | +62.6% [34.6, 95.7] | 14 | 25 | 32 | 35 | 0 |
| `sjf_skip_oracle` (oracle) | -7.5% [-12.5, -3.1] | 56 | 67 | 68 | 68 | 7 |
| `sjf_oracle` (oracle) | +0.8% [-4.7, 6.8] | 37 | 51 | 53 | 59 | 3 |
| `easy_backfill`, exact estimates (oracle) | +1.5% [-3.0, 6.0] | 36 | 50 | 56 | 59 | 1 |
| `easy_sjbf`, exact estimates (oracle) | +0.6% [-3.7, 4.8] | 36 | 52 | 58 | 61 | 0 |

On validation (27 workloads), mean JCT against EASY: `fifo_skip` -10.6%, `sjf_skip` -7.2%, `easy_sjbf` -2.2%,
`conservative_backfill` +7.7% (23 workloads), `sjf_estimate` +19.0%, `fifo` +30.1%. `fifo_skip` met 125% on all 27.

**1. The limit does its job.** It accepts skip-ahead FIFO, which is faster than EASY and within the limit on every workload. It rejects
shortest-first with skipping on a quarter of the workloads, where that policy buys its speed with the waits of wide jobs:
its 64-GPU jobs wait 13.2 hours on average, against 6.3 under EASY and 4.8 under skip-ahead FIFO.

**2. A limit tighter than 125% would measure noise.** Shift every arrival by up to a minute, keep the order, and run the
same policy again. EASY's own P99 wait then changes: 5% of the ratios are below 0.77 and 5% above 1.54. EASY exceeds 100% of itself in 43% of
cases, 125% in 6%, 150% in 6% and 200% in 3%. One small delay changes which job gets a gap, and the effects spread.

**3. So the limit cannot be required on every workload.** Even a policy exactly as fair as EASY would fail about one in
sixteen. Proposal: **within 125% on at least 90% of the workloads.** The studies here use it. It is not yet approved.

**4. The mean is nearly as unstable on single workloads.** Under the same shift, EASY's mean wait changes by a factor of 0.79 to 1.56 (5th
to 95th percentile) and its mean JCT by 0.96 to 1.07. Never draw a conclusion from one workload. Running each workload in several shifted copies
would reduce this noise and costs little.

**5. EASY is a fair reference but no longer the policy to beat.** On Helios that is skip-ahead FIFO. It needs no estimates.

The first draft of the shift test also moved the jobs present at the start and let arrivals swap order. It gave 22% above
125%, and was corrected because it changed the workload and not only its timing.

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

What this shows, for the policies that existed then and synthetic workloads only:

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

- The maintainer's decision on the 90% share, and on whether to add a limit for the widest jobs.
- The final rule fixed before any agent is optimized against it.

## Metrics reported with it

Maximum wait, P99 wait, P99 bounded slowdown, wait by GPUs requested, wait by true runtime (under 5 min, 5-30 min,
30 min-2 h, 2 h and over), throughput, GPU allocation and fragmentation. Definitions are in
[SIMULATION.md](SIMULATION.md). The runtime groups use true runtimes, so they are a retrospective analysis, never
an input to a policy. Their bounds are for readability and have no other significance.
