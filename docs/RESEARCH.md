# Research objective

## The question

> **Which organizational capabilities improve the performance of autonomous AI teams enough to justify their
> computational cost, and under what conditions?**

Approved by the maintainer on 24 December 2026. The question that motivates it, and stays the overarching goal, is:

> When autonomous AI agents are free to design, operate and restructure their own organizations under a
> limited computational budget, can they outperform predetermined organizations and individual agents?

The subject is how AI organizations should operate, not how human companies should. Human organizational
research supplies hypotheses, not assumptions. GPU cluster scheduling is the first environment because
candidate solutions are programs that a simulator can score objectively, without a language-model judge.

## What the literature review changed

The review ([LITERATURE_REVIEW.md](LITERATURE_REVIEW.md), December 2026) found that the broad question has
already been asked, and in one strong case answered "yes":

- **SMAT** (21 December 2026) reports self-managing teams beating independent runs, orchestrator-led teams and
  fixed teams at no greater cost, on software tasks with frontier models.
- Close versions of the collaboration-against-independence experiment were published in 2026, with results
  that depend on budget and task.
- A study of one cyber-defence task over six models ([arXiv:2605.16205](https://arxiv.org/abs/2605.16205)) found
  that the same fixed hierarchy helped five models and hurt the sixth.
- Building teams from *outside* under a cost budget is established:
  [MeterRouter](https://arxiv.org/abs/2611.34327) and [AgentBalance](https://arxiv.org/abs/2512.11426).
- Language models writing scheduling policies against a simulator is established work.

So a paper claiming "agents can organize themselves" or "teams beat individuals" would not be new. The project
remains worthwhile if it asks something narrower and measures it better.

## Why the question was refined

SMAT-style teams let members recruit others and retire themselves, all as equals. Unseparated and largely
untested are the capabilities that make an organization more than a team: dismissing *others*, promotion, reporting
lines, and delegating budget. The refined study would enable these one at a time, charge every token of
organizing to the same budget, and replicate each arm.

This narrows the original question and does not replace it. **Order matters:** what one agent can do, and
whether collaboration has any quality, are studied before hierarchy. An organization of agents that cannot do
the task or share information usefully would tell us nothing about organizing. The phases are unchanged; their
emphasis shifts:

| Phase | Original emphasis | Suggested emphasis |
|---|---|---|
| 2 | Discover whether collaboration helps | Replicate, and find the budget where the answer changes |
| 3 | Compare communication protocols | Compare message *contents*, with placebo controls |
| 4 | Compare named structures | Change one property at a time |
| 5 | Can agents find better structures? | Which capabilities pay for themselves? Is a structure's value in the result or in adapting? |

## Status of each idea

| Idea | Status |
|---|---|
| Comparisons must match compute | Established |
| Extra samples explain much of the reported multi-agent gain | Established for question answering; contested for scored optimization |
| Agents that recruit and retire agents at runtime | Existing capability |
| Hierarchy helps or hurts | Contested; published results conflict, and in one study the sign depends on the model |
| Choosing team size, roles and models from outside to fit a budget | Established for question answering |
| Restructuring during a run improves results | Partly tested; the closest study ran each condition once |
| Separate capabilities have separate costs and benefits | Proposed hypothesis; no direct test found |
| A discovered structure is worth more than being given it from the start | Proposed hypothesis; no replicated test found |
| Corporate titles change behaviour when permissions are equal | Proposed hypothesis; no direct test found |
| Dismissing agents loses knowledge at a measurable cost | Proposed hypothesis; no controlled test found |
| Organizations automate their own jobs | Speculative; needs an operational definition before it can be tested |
| Strategies transfer between industries | Speculative; needs at least two working environments |

"Not found" means not found in a limited search. It is not proof that no one has done it.

## Intended contributions

1. **An evaluation platform** with audited scoring, matched budgets and replayable runs, in which a claim about
   organizations can be checked by someone else.
2. **A controlled ablation of organizational capabilities** with overhead charged to the budget (Phases 4 and 5).
3. **A message-content ladder with placebos** in a task with a reliable scorer (Phase 3).
4. **Evidence for small local models**, which the closest studies, run mostly on frontier models, do not provide.

Contribution 1 is engineering. 2 to 4 are research only if the experiments are powered and replicated.

## Reasons this could fail

- **Task shape.** A scheduling policy is one compact function. Teams have done best on large tasks that can be
  divided. This environment may favour single agents whatever the organization.
- **Simple search may win.** With a fast scorer, "keep the best program, edit it, repeat" is a strong and
  cheap baseline.
- **Little headroom.** See the exploratory results in [EXPERIMENTS.md](EXPERIMENTS.md).
- **Model floor.** A model that fits in 10 GB may not write valid policies often enough.
- **Model dependence.** An effect found with one model may reverse with another. A single-model study supports
  only a claim about that model.
- **Compute.** Powered comparisons may need dozens of long runs per arm.
- **Speed of the field.** The closest paper appeared days before this review.

Each has a gate in [ROADMAP.md](ROADMAP.md) designed to expose it early and cheaply.

## Out of scope

Advice about human companies; claims about real clusters from the current simulator; claims that one
environment settles the general question.
