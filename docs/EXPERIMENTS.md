# Experimental roadmap

Only Phase 0 is implemented. Phases 1 to 3 are planned in enough detail to start; Phases 4 to 7 are
outlines, because their design should follow from earlier results. Every "hypothesis" below is untested
here. Method rules that apply to all phases are in [VALIDATION.md](VALIDATION.md), and views in
[VISUALIZATION.md](VISUALIZATION.md). Budgets are provisional until the Phase 1 pilot.

Each phase ends with a written conclusion and an explicit decision: proceed, revise, repeat or stop. A
sound negative result is a valid conclusion.

## Phase 0: environment and evaluation

| | |
|---|---|
| Question | Can we evaluate scheduling policies reliably? |
| Hypotheses | The engine matches hand-worked, theoretical and independently computed schedules. Replaying a FIFO trace reproduces observed delays closely enough to be useful. |
| Independent variables | Policy, placement rule, node layout, workload, estimate error |
| Dependent variables | JCT, wait (mean, P99, maximum, by size and by runtime), slowdown, throughput, allocation, fragmentation share, and the provisional [objective](OBJECTIVE.md) |
| Controls | Identical immutable workloads, paired seeds |
| Budget | CPU only, minutes |
| Success | All checks in VALIDATION.md pass. Trace fidelity is measured and reported. |
| Limits | Identical GPUs; no cost for spanning nodes; predicted runtime estimates |
| Status | The first hypothesis is supported for the current model. The second is supported only in part: Helios waits are reproduced roughly by skip-ahead FIFO and not by FIFO. See [DATASET.md](DATASET.md#does-the-simulator-reproduce-what-happened). |

### Headroom: how much could a better scheduler gain?

Measured on Helios on 24 December 2026 with `studies/`, exploratory. The rule from the Phase 1 gate, set beforehand: **redesign the
workloads if the gap is under about 10%.**

**The reference points**, from realistic to impossible:

| Reference | What it knows |
|---|---|
| `fifo_skip` | Nothing about runtimes. The best simple baseline on Helios |
| Tuned policy | Estimates. Two settings: how to rank jobs, and after how many hours a waiting job goes first and gets a reservation. Tuned on development |
| Hindsight | The same family with the best settings picked for each workload *afterwards*. Optimistic: some of it is luck |
| Oracle | The same with **true runtimes**. Some schedule really reaches this, so there is at least this much room |
| Lower bound | No schedule can do better, even with pausing and splitting of jobs. Probably out of reach |

**Results on validation**, all within the 125% limit except the bound. Mean JCT against `fifo_skip`:

| Workloads | Tuned | Hindsight | Oracle | Lower bound |
|---|---:|---:|---:|---:|
| As recorded (27) | 0.0% | -0.6% | **-2.8%** | -11.5% |
| Arrivals scaled to 90% load (22) | 0.0% | -6.6% | **-17.2%** | -40.5% |
| Arrivals scaled to 100% load (22) | +10.3% | -14.1% | **-46.1%** | -71.9% |

On development, the oracle gains 21.7% at 90% load and 36.8% at 100%.

- **As recorded, the gate fails.** Most jobs hardly wait: in half of the validation workloads less than a tenth of the mean JCT is waiting, and
  running time cannot be scheduled away. Tuning found nothing better than skip-ahead FIFO, and even an oracle gains under 3%. An agent would have
  almost nothing to find.
- **At 90% load there is room.** The job sizes, runtimes, order and bursts stay real; only the gaps between arrivals are scaled. This is close to the recorded
  median load of 84%, but every workload is equally busy. **The workloads are then semi-synthetic, and must be called that.**
- **At 100% load there is more, but the queue grows all month**, and results depend on the length of the workload. It is a stress test.
- **Much of the oracle's gain comes from knowing runtimes**, which no agent will have. Simple estimate-based tuning gained nothing within the limit. A
  realistic guess for an excellent agent at 90% load is a few percent, up to about the hindsight figure. That is small, and the experiment
  must be sensitive enough to see it.
- At 100% load the selection rule picked a policy (`short`, 12 hours) that was worse than `fifo_skip` on validation. `fifo_skip` had missed
  the 90% share by one workload, 49 of 55. The rule was not changed afterwards.
- Workloads of over 5,000 jobs were left out of the two scaled conditions to save time.

To repeat all of it, after preparing the data as in [DATASET.md](DATASET.md#helios-in-orgsim), about 15 minutes on a laptop:

```
uv run python studies/helios_baselines.py development runs/helios-development.json --policies fifo fifo_skip ...
uv run python studies/helios_summary.py runs/helios-development.json
uv run python studies/helios_p99.py runs/helios-development.json
uv run python studies/helios_headroom.py development runs/tune.json [--load 0.9 --max-jobs 5000]
uv run python studies/helios_headroom.py validation runs/report.json --exact [--load 0.9 --max-jobs 5000]
uv run python studies/helios_choose.py runs/tune.json runs/report.json
```

### Exploratory observations on synthetic workloads

These illustrate one synthetic generator and are not findings about real clusters. Intervals are 95% bootstrap
intervals over 20 seeds. All runs drained.

**One node** (`configs/example.yaml`: 16 GPUs, about 90% load)

- Mean JCT: FIFO 5,245 s, EASY 2,568 s, `sjf_skip` 1,795 s.
- `sjf_skip_oracle`, the same heuristic given true runtimes, reached 1,769 s: 1.5% less on the means, and
  1.2% [0.03, 2.8] less when paired by workload. With `estimate_factor: [0.1, 10]` in the same config, so
  estimates are wrong by up to 10x, `sjf_skip` still reached 1,833 s. **Better runtime prediction is worth
  little *to this heuristic* on this workload.**
- **This does not show that the heuristic is close to optimal.** The oracle uses the same greedy rule and
  only sorts better. A policy that plans ahead or holds GPUs back could do much better. The mean runtime,
  1,216 s, is a floor that no policy can beat. The optimum lies somewhere between that and 1,769 s.
- `sjf_skip` has a mean maximum wait of 30,032 s against 11,510 s for FIFO.

**Two nodes** (`configs/nodes.yaml`: the same jobs on 2 x 8 GPUs, every multi-GPU job colocated). The table
gives mean JCT, and in brackets the paired change against the same policy on one node.

| Policy | One node | `first_fit` | `best_fit` | `worst_fit` |
|---|---:|---:|---:|---:|
| `fifo` | 5,245 | 13,107 (+165%) | 12,346 (+152%) | 13,166 (+177%) |
| `easy_backfill` | 2,568 | 2,637 (+2.1%) | 2,646 (+2.7%) | 2,680 (+5.2%) |
| `sjf_skip` | 1,795 | 2,229 (+24%) | 2,328 (+28%) | 2,648 (+47%) |

- **Node boundaries can be expensive, and the cost depends on the scheduling policy.** Strict FIFO suffers most.
  For EASY the cost is small, and with `first_fit` its interval includes zero [-1.7, 5.9].
- **`best_fit` was not reliably better than `first_fit`.** It helped FIFO, -4.7% [-9.0, -1.0]. For EASY,
  +1.0% [-1.8, 4.2], and `sjf_skip`, +4.5% [-0.8, 10.8], the data do not separate them. `worst_fit` was
  clearly worse than `first_fit` only for `sjf_skip`, +19% [11.5, 27.3].
- Fragmentation share ranks cost poorly across policies: 31% for FIFO, 13% for `sjf_skip` and 6% for EASY with
  `first_fit`. Read it as a diagnosis, not as a score.
- Adding `sjf_skip_oracle` to this config, true runtimes gave no measurable gain with `first_fit`: +1.0% [-2.6, 5.1]
  against `sjf_skip`.
- These are several comparisons on one generator with every multi-GPU job colocated, which is the extreme case.

To reproduce the table, run `orgsim compare --out` on both configs and pair `mean_jct` by seed; the workloads differ
only in the `colocated` flag.

Consequence: on one node a ten-line heuristic may leave agents little to find on mean JCT alone. Placement adds a
second decision and makes the task harder. Whether it adds *headroom* is not yet known.
The Phase 1 gate exists because of this.

## Phase 1: one agent, and the value of more inference

**Gate: measure headroom before running any agent.** Compare the best simple heuristic with a strong
reference: a tuned parametric policy, and an offline optimizer that sees the whole workload. Placement is
done; add a limit on extreme waits first, since it makes the task harder and more realistic. If the gap is under
about 10%, redesign the workloads. The threshold is a judgement, to be fixed before measuring.

**Result: failed on Helios as recorded, passed at 90% load.** See [Headroom](#headroom-how-much-could-a-better-scheduler-gain).

### Proposed first experiment (not approved)

1. **Task:** one agent writes one `schedule(state)` function, starting from `fifo_skip`.
2. **Sandbox:** its code runs in a separate process without network or files and receives only `ClusterState`. A suite of
   cheating policies must fail first.
3. **Loop:** the model proposes code, it is scored on development, and the score goes back, until a fixed token budget is spent.
   Every prompt, response, token count and score is logged.
4. **Selection:** the best candidates are compared on validation, on several time-shifted copies of each workload to reduce
   noise. Held-out is used once, at the end.
5. **Comparators:** `fifo_skip`, the tuned policy, and independent attempts with the same token budget.

Build order: the sandbox, the loop with a mock model, then one local model. It assumes the decisions in
[PROGRESS.md](PROGRESS.md#decisions-needed-from-the-maintainer) on 90% load and the final objective. The expected gain is a few percent, so
estimate from a pilot whether the design can detect it.

| | |
|---|---|
| Question | Can one agent beat strong simple baselines, and how does the gain change with budget? |
| Hypotheses | H1a: an agent beats the best baseline on held-out workloads. H1b: gains per token fall with budget. H1c: independent samples do as well as one long session at some budgets. |
| Independent variables | Token budget; method (one long agent, independent samples, sequential attempts that see earlier scores) |
| Dependent variables | Held-out score; validity rate of submitted policies; gap between validation and held-out |
| Controls | Same model, prompt, tools, simulator-call cap and workloads. Comparators: best simple baseline, a tuned heuristic, plain sampling, and keep-the-best-and-edit search. |
| Budget | Pilot at 10k, 50k and 250k tokens. Extend towards 1M only if the curve is still rising. |
| Analysis | Pilot for run-to-run spread, then fix the number of runs. Score-against-tokens curve with intervals. |
| Limits | One model family; results at this scale may not hold for stronger models |
| Data | Every prompt, response, token count, candidate and simulator result |
| Proceed if | Agents produce valid policies reliably, and scores vary enough for arms to be told apart |

A small local model may simply fail to write valid policies. That would be a finding about the model, not
about agents in general, and would mean changing the model or simplifying the task.

## Phase 2: collaboration against independence

Large parts of this comparison were published in 2026 with conflicting results. This phase is a
**replication and boundary study**, not a discovery claim. See
[LITERATURE_REVIEW.md](LITERATURE_REVIEW.md).

| | |
|---|---|
| Question | At equal total budget, does communication beat independent attempts, and at which budgets? |
| Hypotheses | H2a: best-of-N beats a team at low budget per agent. H2b: the difference changes sign as budget grows. H2c: benefits are smaller on shifted workloads. |
| Independent variables | Arm; total budget, at least three levels; team size |
| Arms | One long agent; best-of-N independent; one flat team of N; several smaller teams; independent samples |
| Dependent variables | Held-out score; every cost axis; diversity |
| Controls | Identical model, tools, simulator-call cap, selection rule. Matched on one axis chosen in advance. |
| Primary comparison | Flat team of N against best-of-N at one budget named in advance |
| Limits | The published crossover, about 400k output tokens per agent on one benchmark, may cost too much locally. If so, claims cover the low-budget range only. |
| Proceed if | The result is interpretable in either direction, meaning the interval excludes effects large enough to matter |

**Compute check, required before starting.** Total tokens are arms x budgets x runs x tokens per run. For
example, 5 arms x 3 budgets x 20 runs at a mean of 500k tokens is 150M tokens. At an assumed 50 tokens per
second that is about 35 days of continuous generation. Measure real throughput in Phase 1, then reduce arms
before reducing runs.

## Phase 3: communication

| | |
|---|---|
| Question | Which information is worth sharing, and when? |
| Hypotheses | H3a: sharing causes of failure helps more than sharing full solutions. H3b: placebo messages explain part of the apparent gain. H3c: early sharing reduces diversity. |
| Independent variables | Content ladder; early or late sharing; shared or split information; placebo |
| Dependent variables | Held-out score; coordination cost; diversity; adoption |
| Controls | Flat team, fixed size, equal budget, protocol validated first |
| Limits | Few levels can be afforded; interactions between factors will mostly be untested |
| Proceed if | At least one protocol is validated as working, even if it does not beat independent agents |

Details are in [COLLABORATION.md](COLLABORATION.md). **This is the first phase with a plausible original
contribution**, because the content ladder with placebos in a verifier-rich task appears not to have been
published.

## Phase 4: fixed organizations (outline)

- **Question:** at equal budget and size, does structure matter?
- **Hypotheses:** a manager helps only when it holds information or ability that workers lack; otherwise it
  costs more than it returns.
- **Design:** start from the best Phase 3 protocol and change one property at a time: who decides, who can
  talk to whom, who allocates budget, who specializes. A named structure such as "hierarchy" changes all four
  at once and explains nothing.
- **Baselines:** flat team and best-of-N. Published evidence on managers conflicts.
- **Model dependence:** in [arXiv:2605.16205](https://arxiv.org/abs/2605.16205) one fixed hierarchy helped five models
  and hurt a sixth. Repeat the main comparison on a second model, or limit the claim to the model used. Give every
  arm the same deterministic tools and context, which in that study returned more per token than hierarchy did.
- **Entry condition:** Phases 1 to 3 have shown that single agents can do the task and have measured whether their
  collaboration transfers useful information. Do not study hierarchy before that.
- **Output:** the best fixed organization, chosen on separate tasks, which Phase 5 needs as its comparator.

## Phase 5: self-designed organizations (outline)

- **Question:** can agents that restructure themselves during a run beat the best fixed organization, and
  which organizational capabilities justify their computational cost? See [RESEARCH.md](RESEARCH.md).
- **Prior evidence:** SMAT reports "yes" for equal peers who recruit and retire themselves, on large software
  tasks with frontier models. Dismissing others, promotion, reporting lines and delegated budgets were not
  separated in any study we found.
- **Hypotheses:** H5a: capabilities beyond recruiting do not repay their token cost on this task. H5b: organizations
  often stay small. H5c: corporate vocabulary leads to more hiring than neutral vocabulary with identical
  mechanics.
- **Arms:** a flat self-managing team as the baseline, then add one capability at a time. Also: the best fixed
  organization from Phase 4, one agent, best-of-N, and keep-the-best-and-edit search.
- **Outside-designer arm:** a search or router that picks the team before the run at the same total cost,
  including its own search or training. Without it, a gain could come from any adaptation, not from self-organization.
- **Random control:** restructure at the same rate without judgement. If it does as well, the decisions had no
  value.
- **Frozen control:** give the final structure to a new team from the start. If it does as well, the value was in
  the structure and not in adapting.
- **Reorganization-off control:** the same initial team with restructuring disabled.
- **Risk:** agents may never hire, or always hire to the limit. Either is a result, but gives no variation to
  study.

## Phase 6: mixed models and cost (outline)

- **Question:** where should a budget buy ability: in the leader, the workers, or one strong agent?
- **Prior evidence:** [MeterRouter](https://arxiv.org/abs/2611.34327) and [AgentBalance](https://arxiv.org/abs/2512.11426)
  already choose models and team shape under a budget, for question answering and short coding tasks. This
  phase needs a contribution beyond that: long tasks, or agents that allocate the models themselves.
- **Design:** cross strong and weak models over leader and worker roles, including weak with weak, plus one
  strong agent at equal cost.
- **Accounting:** tokens are not comparable between models. Report measured GPU time and energy separately from
  hypothetical API prices, and state the price date.
- **Constraint:** 10 GB of VRAM means switching models. Report wall time with and without switching.

## Phase 7: resilience and transfer (outline)

- **Question:** do organizations that did well keep doing well under disruption and on other tasks?
- **Design:** one disruption at a time (budget cut, load increase, lost agent), against a fixed organization
  facing the same one. Then one second environment.
- **Environment choice:** it needs an objective, automatic score and measured headroom, like Phase 1.
