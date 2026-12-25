# Simulation model

Status: implemented (Phase 0). Code: `workload.py`, `placement.py`, `policies.py`, `engine.py`,
`evaluation.py`.

## Model

A cluster is a list of nodes, each with a fixed number of identical GPUs, *G* in total. A one-node
cluster is a single pool. Job *j* has:

| Symbol | Field | Meaning | Visible to policies |
|---|---|---|---|
| a | `submit_time` | arrival, in whole seconds | after arrival |
| g | `gpus` | GPUs needed, 1 to *G* | after arrival |
| p | `runtime` | true runtime, at least 1 | **oracle policies only** |
| e | `estimate` | advisory runtime estimate, at least 1 | after arrival |
| | `colocated` | whether it must use as few nodes as possible (default no); see below | as `max_nodes` |

A schedule gives each job a start *s*. It is valid if *s >= a* and, at every moment, the GPUs held by
running jobs total at most the GPUs of each node. A job holds exactly *g* GPUs from *s* to *s + p*, without interruption.

**Time is an integer number of seconds.** Ties are therefore exact, and results do not depend on
floating-point rounding.

## Event loop

At each distinct event time *t*:

1. Complete every job ending at *t* and release its GPUs.
2. Admit every job arriving at *t*.
3. If any job is pending, call the policy once. Start the jobs it returns, in order.

A job arriving exactly when another ends can therefore start at once. The policy sees all changes at
*t* together, so the order of same-time events cannot affect its decision. Pending jobs are given in
(`submit_time`, `job_id`) order. Within a node the lowest-numbered free GPUs are assigned first, which
changes only the picture, because GPUs are identical.

The engine raises an error if a policy starts a job that is not pending or does not fit. It refuses to
run a workload containing a job larger than the whole cluster, instead of dropping the job.

### Nodes and placement

Two separate decisions start a job. The **policy** decides *which* job is next. The **placement rule**
decides *where* it goes. Any policy runs with any rule, so their effects can be measured separately.

| Rule | Tries nodes in this order | Intent |
|---|---|---|
| `first_fit` | lowest number first | simplest; the default |
| `best_fit` | fewest free GPUs first | fill used nodes, keep others whole |
| `worst_fit` | most free GPUs first | spread load; a deliberately poor reference for packing |

Ties go to the lowest-numbered node. The job goes to the first node in that order that can hold it whole.
If none can, a job that is not colocated takes free GPUs from nodes in the same order.

**A colocated job may use only as many nodes as an empty cluster would need for it.** On 8-GPU nodes a 4-GPU job
must be on one node. A 16-GPU job may use two, so it needs two completely free ones. A 12-GPU job also gets two,
such as 8 + 4 or 6 + 6. When several nodes are allowed, the nodes with the most free GPUs are used, and the rule
chooses only where the last part goes. Policies see the limit as `max_nodes`.

GPU ids are consecutive: with `nodes: [4, 2]`, node 0 has GPUs 0 to 3 and node 1 has 4 and 5. A config sets
either `gpus` (one node) or `nodes`. On one node all rules, and `colocated`, make no difference. Tests check
this, and that one-node schedules are identical to those from before nodes existed.

**Colocation is a modelling assumption.** Real frameworks can train across nodes, usually more slowly.
OrgSim has only the two extremes: a job that must be packed as tightly as possible, and one that loses nothing if
it is spread. In synthetic workloads `colocated_fraction` sets the share of multi-GPU jobs of the first kind.

### How a run ends

| Outcome | Meaning |
|---|---|
| `drained` | Every job completed. |
| `horizon` | The configured time limit came first. Events exactly at the limit are included. |
| `stalled` | Jobs are pending but nothing is running or due, and the policy started nothing. |

A policy is called only when something happens. One that wants to wait for a chosen moment cannot ask
to be woken. This is a limitation for policies that deliberately idle.

### Which runs can be compared

A run may lack some jobs for two reasons: they arrived but did not finish (*unfinished*), or the run ended
before they arrived (*not arrived*). Neither may be ignored.

| Metric | Directly comparable when |
|---|---|
| Mean JCT and every other job-time average | every compared run is `drained`, on identical workloads |
| `mean_jct_lower_bound` | same workloads and same horizon; it describes a cut run and does not rank final JCT |
| Allocation, throughput, `fragmentation_share` | same workloads and all runs end at the same time, as at a shared horizon; otherwise each covers its own period |

Job-time averages are null unless the run drained, even if every job that arrived has finished. If any run
did not drain, `compare` prints `NOT COMPARABLE` with the reason, and `results.json` records it with no paired
changes. Keeping only the workloads that did drain is not allowed: it selects the easy ones.

## Runtime estimates

Backfilling and estimate-based SJF need runtime estimates. Where they come from decides whether a
comparison is honest:

- **Synthetic workloads:** `estimate = runtime x Uniform(low, high)`, set by `estimate_factor`. This is a
  modelling assumption, not measured user behaviour. `[1, 3]` gives estimates that are never too low.
  `[0.5, 2]` gives errors in both directions.
- **`[1, 1]` reveals the true runtimes.** It is allowed for experiments, but the CLI prints a warning
  and `results.json` records `estimates_are_exact: true`.
- **Traces:** the large production GPU traces have no user estimates. See [DATASET.md](DATASET.md).

Estimates are advisory. A job that outruns its estimate keeps running. Many real clusters would kill
it at a time limit instead.

## Policies

| Name | Order | If a job does not fit | Information |
|---|---|---|---|
| `fifo` | arrival | stop | arrivals |
| `fifo_skip` | arrival | skip it and try the next | arrivals |
| `easy_backfill` | arrival | reserve for the first blocked job, backfill the rest | estimates |
| `easy_sjbf` | arrival, then shortest estimate for backfilling | as `easy_backfill` | estimates |
| `conservative_backfill` | arrival | reserve for every blocked job | estimates |
| `sjf_estimate` | shortest estimate | stop | estimates |
| `sjf_skip` | shortest estimate | skip it and try the next | estimates |
| `sjf_oracle` | shortest true runtime | stop | **true runtimes** |
| `sjf_skip_oracle` | shortest true runtime | skip it and try the next | **true runtimes** |

Ties keep arrival order. FIFO and FCFS are the same policy here, so only one is included.

**"Oracle" means privileged information, not the best possible result.** With multi-GPU jobs, SJF can
be far from optimal even with perfect runtimes, and `sjf_skip` beats `sjf_oracle` in the shipped
example. The true optimum is computed only in tests, by brute force on up to five jobs.

**`sjf_skip` can starve wide jobs.** It never holds GPUs back. It has the best mean JCT of the
non-oracle policies in the example and the worst maximum wait among them. Always read the two together.

### Four ways to treat a job that does not fit

Suppose a 16-GPU job is first in line and only 6 GPUs are free. What should happen to the 2-GPU job behind it?

- **`fifo`: it waits too.** Fair in order, but the 6 GPUs stand idle.
- **`fifo_skip`: it starts.** Nothing idles that could be used, and no runtime estimate is needed. The danger is
  starvation: if small jobs keep coming, 16 GPUs may never be free at once.
- **`easy_backfill`: it starts only if that does not delay the 16-GPU job.** The scheduler works out when 16 GPUs
  should become free and promises them to that job. Small jobs may use the gap before then. Only the first job in line
  has such a promise. `easy_sjbf` keeps the promise but fills the gap with the shortest jobs first, because they are
  the most likely to fit in it.
- **`conservative_backfill`: it starts only if that delays nobody ahead of it.** Every waiting job has a promised
  time. That is safer for wide jobs further back, and leaves fewer gaps to fill.

The last three depend on estimates. If those are wrong, so are the promises.

### EASY backfilling

Backfilling comes from [Lifka 1995][lifka]. The precise algorithm is in [Mu'alem and Feitelson 2001][mualem].
This implementation reproduces both variants of Lifka's worked example, which is a test. One deliberate
difference: the original kills jobs at their estimate, and OrgSim does not.

1. Start jobs in arrival order until one does not fit. Call it the head job, needing *g* GPUs.
2. Sort running jobs, including those just started, by expected end (start + estimate). Walk through
   them, adding released GPUs, until at least *g* would be free. That time is the **shadow time**.
   Every release expected at the shadow time is counted.
3. GPUs that would be free at the shadow time beyond the *g* reserved are **extra**.
4. Take each later job in arrival order. Start it if it fits now and either
   - it is expected to end by the shadow time, or
   - it needs no more than the remaining extra GPUs, which it then uses up.

Details that implementations often leave unstated:

- Only the head job has a reservation. It is recomputed at every call and never stored.
- A running job already past its estimate is expected to end at *now + 1*, the earliest time it still
  can.
- **Guarantee:** if no estimate is too low, backfilling never makes the head job start later than the
  shadow time it was first given. Tested by property. If estimates can be too low, there is no such
  guarantee; a test demonstrates a head job delayed from 10 to 52.
- **On several nodes** the shadow time is the first time the head is expected to *fit*, not merely the first
  time enough GPUs are free. Rule 4 becomes: start a later job if it is expected to end by the shadow time, or
  if the head would still fit then without its GPUs. On one node this equals the extra-GPU rule.
- A later job is tested only on the nodes the placement rule gives it. It is held back if that would block
  the head, even if another node would not. A scheduler that chose nodes for backfilled jobs could do better.
- Jobs behind the head can be delayed by backfilling even with perfect estimates.
- `easy_sjbf` differs only in rule 4: later jobs are taken from shortest to longest estimate. [Tsafrir et al.][tsafrir]
  call this shortest job backfilled first.
- Whether inaccurate estimates help backfilling is disputed. [Tsafrir et al. 2007][tsafrir] call it a misconception.

### Conservative backfilling

Also described in [Mu'alem and Feitelson][mualem]. Take the waiting jobs in arrival order. Plan each at the earliest
time at which it fits, for its whole estimated runtime, around the running jobs and every job already planned. Start
those planned for now.

- The plan is made again from nothing at every call. When a job ends early, the ones behind it move up in arrival order.
- With exact estimates on one node, no job starts later than it was first promised, and the schedule equals an
  independent "earliest gap" calculation. Both are tested. On several nodes, or if a job outruns its estimate, there is no
  such guarantee.
- It is the slowest policy, because it looks at the whole queue in detail.

[lifka]: https://www.cs.huji.ac.il/~feit/parsched/jsspp95/p-95-16.pdf
[mualem]: https://www.cs.huji.ac.il/~feit/papers/SP2backfil01TPDS.pdf
[tsafrir]: https://www.cs.huji.ac.il/~feit/papers/Pred07TPDS.pdf
[fgd]: https://www.usenix.org/system/files/atc23-weng.pdf

## Metrics

Computed by `evaluation.py` from the event log alone.

| Metric | Definition |
|---|---|
| JCT | completion - submission |
| Wait | start - submission |
| Bounded slowdown | max(1, JCT / max(runtime, 10 s)) |
| Makespan | last completion - first submission |
| GPU allocation | allocated GPU-seconds / (*G* x (end of run - first submission)) |
| Wait by GPUs, wait by runtime | jobs, mean, P99 and maximum wait for each GPU request, and for true runtimes under 5 min, 5-30 min, 30 min-2 h, and 2 h or more. Null unless drained. Runtime groups use true runtimes, so they are hindsight |
| Throughput | completed jobs per hour over the same period |
| Fragmentation share | share of the same period in which some waiting colocated job had enough free GPUs in total, but on no single node |
| P95, P99 | nearest rank: the smallest value with at least that share at or below it |

- **GPU allocation is not utilization.** An allocated GPU may be idle. OrgSim cannot measure
  utilization.
- **Fragmentation share** counts only time when node boundaries *alone* block a job. A plain shortage of GPUs
  does not count, and it is always 0 on one node. It is a share of time, not a cost, and it depends on which
  jobs the policy leaves waiting, so a lower share does not have to mean a lower JCT. A blocked job may also
  be waiting for its turn. To measure the cost, run the same workloads on one node with the same total GPUs.
  The measure in [Weng et al. 2023][fgd] is different: it gives the GPUs that a typical job could not use,
  and needs an assumed distribution of jobs.
- In a drained run, allocation and makespan include the tail in which few jobs remain. They depend on
  how the workload ends as well as on the policy.
- **Load matters more than policy for some metrics.** While jobs keep arriving, allocation mostly reflects the
  workload. In an overloaded finite workload, averages depend on its length. Report offered load beside results.
- **Warm-up is not trimmed.** Runs start with an empty cluster, which flatters early jobs. Trace studies must
  exclude a warm-up period.
- **Unfinished jobs.** Unless the run drained, every job-time average is null. Averaging
  completed jobs only would reward a policy for abandoning hard ones. `mean_jct_lower_bound` averages over
  the jobs that arrived, counting each unfinished one at its age when the run ended.

The provisional objective built on these metrics is in [OBJECTIVE.md](OBJECTIVE.md).

## Check it by hand

`examples/handworked.json` has five jobs on four GPUs:

| Job | Submit | GPUs | Runtime | Estimate |
|---|---:|---:|---:|---:|
| 0 | 0 | 3 | 10 | 10 |
| 1 | 1 | 4 | 5 | 6 |
| 2 | 2 | 1 | 4 | 8 |
| 3 | 3 | 1 | 3 | 12 |
| 4 | 4 | 4 | 2 | 2 |

Under every policy job 0 starts at 0 and leaves one GPU free until 10. With EASY backfilling:

- **t=1** Job 1 needs all 4 GPUs. The shadow time is 10, when job 0 should end, with 0 extra GPUs.
- **t=2** Job 2 fits and should end at 2 + 8 = 10, which is by the shadow time. It starts.
- **t=6** Job 2 ends early. Job 3 fits, but 6 + 12 = 18 is past 10 and there are no extra GPUs. It waits,
  although it would really have finished at 9. The policy cannot know that.
- **t=10** Job 1 runs until 15. Then job 3 runs until 18, and job 4 until 20.

JCTs are 10, 14, 4, 15 and 16, so the mean is 59 / 5 = 11.8. Start times for every policy:

| Policy | Job 0 | 1 | 2 | 3 | 4 | Mean JCT |
|---|---:|---:|---:|---:|---:|---:|
| `fifo` | 0 | 10 | 15 | 15 | 19 | 14.6 |
| `fifo_skip` | 0 | 10 | 2 | 6 | 15 | 9.4 |
| `easy_backfill` | 0 | 10 | 2 | 15 | 18 | 11.8 |
| `easy_sjbf` | 0 | 10 | 2 | 15 | 18 | 11.8 |
| `conservative_backfill` | 0 | 10 | 2 | 15 | 18 | 11.8 |
| `sjf_estimate` | 0 | 12 | 17 | 17 | 10 | 14.0 |
| `sjf_skip` | 0 | 12 | 2 | 6 | 10 | 8.8 |
| `sjf_oracle` | 0 | 15 | 2 | 12 | 10 | 10.6 |
| `sjf_skip_oracle` | 0 | 12 | 2 | 6 | 10 | 8.8 |

The example is too small to separate the last three; `tests/test_engine.py` has hand-worked cases that do.
`fifo_skip` and the two new backfilling policies are not in the config, so that the viewer example stays small.

Watch it in the viewer ("Backfilling"), or print any of these schedules with
`uv run orgsim run --config configs/handworked.yaml --policy easy_backfill`.

### Placement by hand

`examples/fragmentation.json` has five jobs for two nodes of 4 GPUs. All but the one-GPU job are colocated.

| Job | Submit | GPUs | Runtime |
|---|---:|---:|---:|
| 0 | 0 | 1 | 20 |
| 1 | 0 | 3 | 4 |
| 2 | 1 | 2 | 20 |
| 3 | 5 | 2 | 20 |
| 4 | 6 | 3 | 4 |

The policy is always `fifo`. With `best_fit`:

- **t=0** Job 0 takes one GPU of node 0. Job 1 fits in the 3 left there, so node 1 stays empty.
- **t=1** Only node 1 has room for job 2. Job 1 ends at 4, leaving 3 free on node 0 and 2 on node 1.
- **t=5** Job 3 fits on both. `best_fit` picks node 1, which it fills exactly.
- **t=6** Job 4 needs 3 GPUs on one node, and node 0 has exactly 3. It starts at once.

`first_fit` puts job 3 on node 0 instead. At t=6 there are still 3 free GPUs, but as 1 + 2, so job 4 waits.
Job 0 ends at 20, leaving 2 + 2: 4 free GPUs, and still no node with 3. Job 4 starts at 21, when job 2 ends.
`worst_fit` separates jobs 0 and 1 at the start and reaches the same deadlock with the nodes swapped.

| Rule | Job 2 on | Job 3 on | Job 4 starts | Mean JCT | Fragmentation share |
|---|---|---|---:|---:|---:|
| `first_fit` | node 1 | node 0 | 21 | 16.6 | 15 / 25 |
| `best_fit` | node 1 | node 1 | 6 | 13.6 | 0 |
| `worst_fit` | node 0 | node 1 | 21 | 16.6 | 15 / 25 |

Watch it in the viewer ("Fragmentation"), or print one with
`uv run orgsim run --config configs/fragmentation.yaml --placement best_fit`. The example was
built to show the effect. It is not evidence that `best_fit` is better in general; see
[EXPERIMENTS.md](EXPERIMENTS.md#exploratory-observations-on-synthetic-workloads) for a case where it is not.

## Simplifications compared with real clusters

| Not modelled | Likely effect |
|---|---|
| Speed loss when a job spans nodes; racks and network | A job either must be packed tightly or loses nothing. Real jobs are in between. |
| Migration | A running job never moves, so fragmentation clears only when jobs end. |
| GPU types, CPU and memory limits | Conflicts over scarce types or CPUs do not appear. |
| GPU sharing | Whole GPUs only. |
| Preemption, checkpointing, elasticity | SRTF, Tiresias, Gavel and Pollux cannot be represented. |
| Interference | Runtime never depends on placement or neighbours. |
| Failures, cancellations, time limits | Every started job runs to completion. |
| Users, quotas, priorities | No fair-share policy or fairness metric yet. |
| Startup and scheduling delay | Decisions take effect immediately. |

Some published GPU schedulers still cannot be represented: FGD places fractional GPU requests, and Pollux and
Sia need jobs that change size.

## Performance

On the development laptop, 40,000 jobs at about 90% load take about a second per policy, and 20,000 jobs on
64 nodes at about 55% load take up to 2 seconds. Overload is
slower, because the whole queue is copied at each event: at about 150% load, 20,000 jobs take 2 to 5
seconds and doubling the jobs roughly quadruples the time. Profile before replaying a long, overloaded
trace.
