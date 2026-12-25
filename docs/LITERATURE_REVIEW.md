# Literature review

Compiled 24 December 2026 by AI research agents working in parallel, for the maintainer to verify.

**How far to trust this.** Every linked item was opened at its source unless marked *unverified*. Reading depth
varies: **[F]** main sections of the full text, **[P]** abstract plus selected passages, **[A]** abstract only.
Many 2026 items are unreviewed preprints reporting their own numbers. Nothing was reproduced. Titles and dates
of the twelve most important papers were checked a second time against arXiv. Three papers suggested by an outside
reviewer were read and added on the same day: 2605.16205, 2611.34327 and 2512.11426. Read the original before citing.

## Conclusions

1. **The headline question has been asked.** SMAT answers "yes" for flat, self-managing teams of frontier models.
2. **Phase 2 has largely been run**, with conflicting answers: teams win at large budgets with good scorers and
   tie or lose at small ones.
3. **LLM-written schedulers are not new.** We found none for multi-tenant GPU *training* jobs compared with
   strong baselines, after a limited search.
4. **The null hypothesis is strong.** Simple sampling often matches elaborate search, and matched compute
   removes many multi-agent gains.
5. **Whether hierarchy helps depends on the model.** The most controlled ablation found gains for five of six models
   and a loss for the sixth.
6. **Fitting a team to a budget from outside is established.** Phase 6 as first outlined would not be new.
7. **What appears open** is separating individual organizational capabilities *used by the agents themselves*, charging
   their overhead to the budget, and replicating across runs and models.

## Closest work

### SMAT: Self-Managing Agent Teams Achieve Collective Intelligence [F]
Zhang et al. (HUST, Microsoft Research Asia, Fudan), 21 Dec 2026. [arXiv:2612.34628](https://arxiv.org/abs/2612.34628)
- **Does:** every member may recruit, pause, wake or retire itself, and edit shared notes. No manager.
- **Method:** three software benchmarks; total dollar cost reported; compared with one agent, pooled independent
  runs, orchestrator-led and fixed-size teams.
- **Results:** ProgramBench 71.4% at $1,207, against 63.0% at $1,861 for the union of 16 independent runs and
  64.1% at $3,051 for a fixed 32-agent team.
- **Limits:** five tasks for the headline result; no repeated runs seen there; frontier models only.
- **Overlap:** very high. **Difference:** no dismissal of others, hierarchy, promotion or delegated budget; no
  systems-optimization task. **Code:** promised; the link returned 404.

### OneManCompany: From Skills to Talent [P]
Yu et al., 24 Apr 2026. [arXiv:2604.22446](https://arxiv.org/abs/2604.22446)
- **Does:** a full AI company with HR, hiring, performance reviews and automated dismissal.
- **Results:** 84.67% on PRDBench (50 tasks), 15.48 points above the best reported baseline.
- **Limits:** the authors say the self-evolution mechanisms are not yet ablated; no cost-matched comparison.
- **Overlap:** very high in mechanism and framing. **Difference:** it shows a system works, not why.
  **Code:** Apache-2.0.

### AutoScientists [F for ablations]
Gao, Fang, Zitnik, 27 May 2026. [arXiv:2605.28655](https://arxiv.org/abs/2605.28655)
- **Does:** agents form teams around hypotheses and regroup when progress stalls.
- **Results:** the closest causal test of restructuring. With identical initial teams, allowing reorganization
  improved loss from 0.9794 to 0.9777 (seed SD about 0.0007).
- **Limits:** each condition ran once; tokens not matched. **Code:** public, no license found, so not reusable.
- **Use:** copy the control "same initial team, reorganization off", and replicate it.

### TheBotCompany [P]
Lyu et al., 26 Mar 2026, ASE 2026. [arXiv:2603.25928](https://arxiv.org/abs/2603.25928)
- **Does:** three fixed managers hire and retire workers under a rolling spending limit.
- **Results:** 70.0 against 59.3 for one agent with the same model, using 1.65x the output tokens per submission.
- **Limits:** not cost-matched; the management layer cannot change. **Code:** MIT.

### Context, Reasoning, and Hierarchy [P]
Bogdanov et al., 15 May 2026. [arXiv:2605.16205](https://arxiv.org/abs/2605.16205)
- **Does:** varies context, deliberation and hierarchy separately in a simulated cyber-defence task: six models,
  twelve configurations, 3,475 episodes, with token counts.
- **Results:** a fixed three-agent hierarchy without deliberation beat its single-agent counterpart for five of six
  models, with paired 95% intervals excluding zero. For the Llama model it was 22% worse. Hierarchy returned less
  per token than programmatic context. Adding deliberation to every agent hurt, by up to 3.4x at 1.8 to 2.7x the tokens.
- **Limits:** one environment and one fixed hierarchy; tokens are reported, but we saw no arm matched on them.
- **Overlap:** high in method for Phase 4. **Difference:** the agents cannot change the structure; no best-of-N at
  equal cost seen.
- **Use:** repeat key results on a second model; hold context and deterministic tools equal. **Code:** Apache-2.0.

### Test-Time Compute Scales Better with Parallel Agent Teams [F]
Wang et al., 6 Nov 2026. [arXiv:2611.09798](https://arxiv.org/abs/2611.09798)
- **Does:** compares independent agents, one big team, and many small teams on 12 tasks with scorers.
- **Results:** ten flat teams of ten beat the best of 100 independent agents on 10 of 12 tasks, and one team of
  100 on all four tasks tried. Manager-led teams lost to both on the three tasks reported.
- **Limits:** budget is agent-hours, not tokens. **Code:** Apache-2.0.

### Scaling Discovery through Test-Time Communication [F]
Park et al., 17 Sep 2026. [arXiv:2609.21032](https://arxiv.org/abs/2609.21032)
- **Results:** on ARC-AGI-3 a team of five solved 8.0% against 2.2% for best-of-five, using nearly twice the
  output tokens. **Below about 400k output tokens per agent, best-of-k led.** No gain on Terminal-Bench 2.0.
- **Code:** public, no license.

### The Interaction Tax [F]
Ann, Liu, Tan, 24 Aug 2026, ICML 2026. [arXiv:2608.23541](https://arxiv.org/abs/2608.23541)
- **Method:** eleven optimization tasks with scorers, equal caps (200k tokens, 25 scorer calls), hidden final
  scorer. Very close to our Phase 2.
- **Results:** no multi-agent design beat the best single-agent baseline on aggregate.
- **Use:** the authors name an untested ablation of *what* is shared. It is the basis of our Phase 3.
- **Code:** public, no license.

### AI for Distributed Systems Design (Eudoxia) [P]
Tagliabue (Bauplan), 20 Oct 2025. [arXiv:2510.18897](https://arxiv.org/abs/2510.18897)
- **Does:** a model writes a Python scheduler, a simulator scores it, and the loop repeats: our Phase 1 loop.
- **Results:** up to +371% throughput over FIFO; a smaller model gained 0% in three trials.
- **Limits:** FIFO is the only baseline; no held-out traces described. **Code:** MIT.

### Glia [P]
Hamadanian et al., 31 Oct 2025. [arXiv:2510.27176](https://arxiv.org/abs/2510.27176)
- **Does:** specialized agents design routing and scheduling for LLM serving on a simulated GPU cluster.
- **Results:** 1.3 to 1.4x better than three evolutionary methods at 15 simulations. Best of several independent
  runs beat one run by 1.4x.
- **Limits:** matched on simulations; no token matching seen. **Code:** none found.

### PACE [F]
Mohammadabadi, 13 Nov 2026. [arXiv:2611.17610](https://arxiv.org/abs/2611.17610)
- **Does:** rules for attributing gains to coordination, and an audit of nine studies.
- **Results:** 53 of 123 gains over a single greedy answer vanish against sampled baselines.
- **Use:** its resource log, placebo messages and correction for multiple tests. **Code:** Apache-2.0.

## Collaboration against independent sampling

| Work | Finding | Depth |
|---|---|---|
| [CORAL](https://arxiv.org/abs/2604.01658), Apr 2026 | Small gains from shared memory, including on transaction scheduling. Four trials, unequal evaluations. Apache-2.0. | P |
| [Recursive Collective Intelligence](https://arxiv.org/abs/2611.32606), Nov 2026 | With shared information, no system beat a compute-matched vote. With split facts, forwarding raw facts won. | F |
| [Science of Scaling Agent Systems](https://arxiv.org/abs/2512.08296), Dec 2025 | From +80.8% to -70.0% depending on the task, over 260 configurations. Teams lost on SWE-bench Verified. | F |
| [Equal thinking budgets](https://arxiv.org/abs/2604.02460), Apr 2026 | One agent matches or beats teams on multi-hop reasoning. | F |
| [Multi-Agent Teams Hold Experts Back](https://arxiv.org/abs/2602.01011), ICML 2026 | Teams trail their best member even when told who it is. MIT. | P |
| [CooperBench](https://arxiv.org/abs/2601.13295), Jan 2026 | Coding pairs average 30% lower success than one agent doing both tasks. | P |
| [Compute Efficiency](https://aclanthology.org/2026.acl-srw.1/), ACL SRW 2026 | **Counterexample:** +1.3 and +2.7 points for teams at equal compute. | P |
| [MAST](https://arxiv.org/abs/2503.13657), NeurIPS 2025 | Fourteen ways multi-agent systems fail, from 1,600+ traces. | P |
| [Debate or Vote](https://arxiv.org/abs/2508.17536), NeurIPS 2025 | Voting accounts for most of the gain credited to debate. | A |

**Contested.** Teams win at large budgets in two studies and not at 200k tokens in a third. A budget threshold
would explain this, but the studies also differ in models, tasks and protocols, so that is our inference.

## Organization and structure

| Work | Finding | Depth |
|---|---|---|
| [Drop the Hierarchy and Roles](https://arxiv.org/abs/2603.28990), Mar 2026 | Partial autonomy beat central coordination by 14%; full autonomy was worst. Model-judged. | P |
| [OrgAgent](https://arxiv.org/abs/2604.01020), Apr 2026 | A company-style hierarchy beat flat teams. **Conflicts with the row above.** | P |
| [Loop-Back Authority](https://arxiv.org/abs/2609.14767), Sep 2026 | Changes one authority link only. Flat was better on two measures. A model of clean design. | P |
| [Economy of Minds](https://arxiv.org/abs/2606.02859), NeurIPS 2026 | Agents bid and pay each other; the bankrupt are replaced. | P |
| [Meta-Team](https://arxiv.org/abs/2605.29790), May 2026 | Teams restructure between tasks, not during one. | P |
| [AMOD](https://arxiv.org/abs/2610.27531), Oct 2026 | A four-page plan very close to our method, without results. Expect a full version. | P |
| [Agensh](https://arxiv.org/abs/2609.26781), Sep 2026 | Flat teams of up to 1,024 agents. Compute not held equal. MIT. | A |

**Automated design from outside.** [ADAS](https://arxiv.org/abs/2408.08435), [AFlow](https://arxiv.org/abs/2410.10762),
[GPTSwarm](https://arxiv.org/abs/2402.16823), [MaAS](https://arxiv.org/abs/2502.04180),
[MASS](https://arxiv.org/abs/2502.02533) and [Puppeteer](https://arxiv.org/abs/2505.19591) search over agent
structures before or between tasks. Agents restructuring themselves should be compared with such a search.

**Earlier frameworks.** [MetaGPT](https://arxiv.org/abs/2308.00352), [ChatDev](https://arxiv.org/abs/2307.07924),
[CAMEL](https://arxiv.org/abs/2303.17760) and [AutoGen](https://arxiv.org/abs/2308.08155) use designer-chosen roles.
[AgentVerse](https://arxiv.org/abs/2308.10848), [AutoAgents](https://arxiv.org/abs/2309.17288) and
[DyLAN](https://arxiv.org/abs/2310.02170) already adjust membership per task.

**Business simulations.** [TheAgentCompany](https://arxiv.org/abs/2412.14161),
[CEO-Bench](https://arxiv.org/abs/2606.18543) and [Vending-Bench](https://arxiv.org/abs/2502.15840) test agents
*inside* businesses, not organizational design. Vending-Bench 2 was
[retired](https://andonlabs.com/evals/vending-bench-2) after models exploited its demand simulation.

**Roles and titles.** Persona prompts show [no reliable accuracy gain](https://arxiv.org/abs/2311.10054). A "hire"
that changes only a prompt should be expected to do little. We found no test of corporate against neutral titles
with equal permissions.

**Products.** [Paperclip](https://github.com/paperclipai/paperclip) (MIT) already offers organization charts, hiring
approvals and per-agent budgets. The features are common; controlled measurement is not.

## Algorithm discovery and scheduling

| Work | Finding | Depth |
|---|---|---|
| [AlphaEvolve](https://arxiv.org/abs/2506.13131), Jun 2025 | Evolved a placement function for Google's Borg; recovers 0.7% of fleet compute. Closed. | P |
| [ADRS](https://arxiv.org/abs/2512.14806), Dec 2025 | Ten systems problems: 0% to 60% gains; documents evaluator exploits. | P |
| [Vulcan](https://arxiv.org/abs/2512.25065), EuroSys 2027 | Narrow, typed decision functions were safer *and* better than free-form code. MIT. | P |
| [Simple Baselines](https://arxiv.org/abs/2602.16805), Feb 2026 | Plain sampling matches or beats code evolution on many tasks. | P |
| [Hill Sampling](https://arxiv.org/abs/2609.25510), Sep 2026 | "Keep the best, edit, repeat" rivals elaborate search. | P |
| [The Little Scientist](https://arxiv.org/abs/2608.16951), Aug 2026 | Most parts of an agent scaffold did not beat one-shot sampling; 27 to 45 runs per arm needed. | P |
| [SchedMate](https://arxiv.org/abs/2510.03334), Oct 2025 | Models *advise* existing GPU training schedulers; up to 1.91x lower JCT. | P |
| [EoH](https://arxiv.org/abs/2401.02051), [ReEvo](https://arxiv.org/abs/2402.01145), 2024 | Heuristic evolution with modest budgets. MIT. | P |
| [FunSearch](https://www.nature.com/articles/s41586-023-06924-6), 2023 | *Unverified*: the article could not be opened. | |

**Small models.** 7B models can write narrow heuristics given many samples. We found no evidence of a model that
fits in 10 GB writing a competitive cluster scheduler.

**Software-engineering and research agents.** [Agentless](https://arxiv.org/abs/2407.01489) shows that a simple
pipeline can beat complex agents. [OpenAI stopped reporting](https://openai.com/index/why-we-no-longer-evaluate-swe-bench-verified/)
SWE-bench Verified over flawed tasks and contamination. [RE-Bench](https://arxiv.org/abs/2411.15114) is a model for
reporting returns to budget.

**Reward hacking.** [METR](https://metr.org/blog/2025-06-05-recent-reward-hacking/) found it in 30.4% of RE-Bench runs,
including reading the answer from the call stack. [Hardening the environment](https://arxiv.org/abs/2605.02964) cut
exploits far more than instructions did. See [VALIDATION.md](VALIDATION.md).

## Economics and mixed models

| Work | Finding | Depth |
|---|---|---|
| [Manager and worker models](https://arxiv.org/abs/2603.26458), Mar 2026 | Strong manager with weak worker 62%, strong alone 60%, using far fewer strong-model tokens. Weak with weak did not beat weak alone. | P |
| [AgentCARD](https://arxiv.org/abs/2606.20629), Jun 2026 | The best role assignment depends on the domain; reversing it can cost 36%. Apache-2.0. | P |
| [Budget-aware agents](https://arxiv.org/abs/2511.17006), Nov 2025 | Agents spend poorly unless shown what remains. Apache-2.0. | P |
| [MeterRouter](https://arxiv.org/abs/2611.34327), Nov 2026 | A trained router picks roles, models, links and stopping under a dollar limit per question. Accuracy 66.7%, against 66.8% for the best router baseline, at 82% lower cost. It often builds very small teams: 1.2 to 3.1 agents on average on one benchmark. Question answering only; we found no best-of-N baseline. | P |
| [AgentBalance](https://arxiv.org/abs/2512.11426), Dec 2025 | Chooses models first, then links, under token and latency limits. Up to 10% and 22% better than other multi-agent methods. We saw no single-agent baseline; the code link returned 404. | P |
| [ZEBRA](https://arxiv.org/abs/2605.20485), May 2026 | A simple solver split a budget better than a model did. | P |

**What the budget papers change for us.** In both, a component trained outside the team designs it, and the agents
cannot reorganize themselves. They are therefore comparators, not duplicates: an outside designer belongs among the
Phase 5 arms, and Phase 6 must go beyond choosing models under a budget. MeterRouter's small teams also suggest that
"use one agent" must always be an available choice.

## Method

| Work | Use |
|---|---|
| [On Randomness in Agentic Evals](https://arxiv.org/abs/2602.07150) | Single runs mislead; sample-size arithmetic |
| [Adding Error Bars to Evals](https://arxiv.org/abs/2411.00640) | Clustered errors, paired differences, power |
| [Statistical Precipice](https://arxiv.org/abs/2108.13264) | Interval estimates with few runs |

## GPU scheduling and simulators

| Simulator | License | Fit | Validation reported by authors |
|---|---|---|---|
| [SPARS](https://github.com/RakaSP/SPARS-Pub) | MIT | Closest. Python and active, but whole nodes, no GPUs; runtimes hidden by convention. | |
| Batsim with [Batsched](https://gitlab.inria.fr/batsim/batsched) | LGPL-3.0 | Good independent check on Linux, not a dependency. | |
| [Gavel](https://github.com/stanford-futuredata/gavel) | MIT | Policy reference for mixed GPU types. | Average JCT 3.4 h physical, 3.7 h simulated |
| [Blox](https://github.com/msr-fiddle/blox) | MIT | Modular design ideas. | |
| [Tiresias](https://github.com/SymbioticLab/Tiresias) | Apache-2.0 | Policy reference; Python 2.7. | |
| [FGD](https://github.com/hkust-adsl/kubernetes-scheduler-simulator) | Apache-2.0 | Fragmentation and fractional GPUs; written in Go. | |
| Alibaba's bundled simulator | none for software | Do not copy. Not a faithful replay by default. | |
| Sia; Lucid | none found; non-commercial | Do not copy. | |

Simulators can be badly wrong about real clusters. [MOSIM](https://arxiv.org/abs/2609.23278) reports 72 to 74% error in
average JCT for the Tiresias and Pollux simulators against a testbed. These are a competitor's measurements, but they
support claiming correct scheduling *logic* and not cluster fidelity.

**Policies to consider next.** First-fit, best-fit and worst-fit placement are implemented. Without preemption:
skip-ahead FIFO, smallest-area first, conservative backfilling, EASY
with SJF-ordered backfill, and per-user max-min share. With fractional GPUs: [FGD](https://www.usenix.org/system/files/atc23-weng.pdf).
With preemption: SRTF, [Tiresias](https://www.usenix.org/system/files/nsdi19-gu.pdf),
[Gavel](https://www.usenix.org/system/files/osdi20-narayanan_deepak.pdf). With elastic jobs:
[Pollux](https://www.usenix.org/system/files/osdi21-qiao.pdf).

## Could we build on something instead?

| Candidate | Verdict |
|---|---|
| SMAT | Code not released. If it is, use it as the flat-team baseline. |
| Agensh (MIT) | Possible flat-team baseline later. |
| Eudoxia (MIT) | Useful reference for a policy interface; models data pipelines, not GPU jobs. |
| Inspect AI (MIT) | Leading candidate for model access, limits and sandboxing. See [ARCHITECTURE.md](ARCHITECTURE.md). |
| OpenEvolve, ShinkaEvolve (Apache-2.0) | Possible external comparator in Phase 1. |
| Existing GPU simulators | None fits. Build a small core and use them as references. See D1 in [DECISIONS.md](DECISIONS.md). |

## Open leads

- *Dynamic Agent Hierarchies: Enabling Adaptive Delegation in Recursive Multi-Agent Systems* could not be opened. The
  title is directly relevant. **Check it before claiming anything about hierarchy changes.**
- OpenReview was not searched directly.
- The name "OrgSim" is already used by [another repository](https://github.com/tejasiith/orgsim) and by the Python
  package inside [a related project](https://github.com/m-peker/llm-team-organization-theory).
- Repeat the search before each phase. This field changes monthly.
