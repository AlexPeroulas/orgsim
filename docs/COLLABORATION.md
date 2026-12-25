# Collaboration: isolating its effect

Status: design for Phases 2 and 3. Nothing here is implemented. Evidence and citations are in
[LITERATURE_REVIEW.md](LITERATURE_REVIEW.md); interfaces are in [AGENT_PROTOCOL.md](AGENT_PROTOCOL.md).

## The problem

A team that beats one agent may have won for reasons unrelated to collaborating: it spent more tokens,
made more attempts, called the simulator more often, had more total context, or received more feedback.
Several 2026 studies find that much of the reported benefit disappears when these are matched.

Three claims, from weakest to strongest, should never be confused:

1. The team beats **one agent**.
2. The team beats **best-of-N independent agents** of equal total budget, chosen by a rule that could be
   used in practice.
3. The team beats the **best held-out score among N** independent agents, which no practical rule can
   guarantee.

Only claims 2 and 3 are evidence for collaboration.

## What each comparison isolates

| Comparison, at equal total budget | Isolates |
|---|---|
| Independent samples vs one long agent | Breadth against depth |
| Best-of-N vs one long agent | Independent attempts |
| Team of N vs best-of-N | Communication |
| Team with real messages vs team with placebo messages | Content of messages, not extra turns |
| Placebo: a self-review turn of equal length | Being prompted to reconsider |
| Team with split information vs shared information | Pooling facts, not pooling reasoning |
| Specialized vs identical prompts, same protocol | Role specialization |

Placebo messages come from an unrelated run of the same task type and are matched in length. Without
them, a gain from re-reading one's own work looks like a gain from teamwork.

## What to vary first

Vary **what** is shared before **who** talks to whom:

none -> scores only -> scores and causes of failure -> method summaries -> full code -> free discussion

This ladder was named as an open experiment in the literature. It is cheaper to run than a comparison of
topologies, and its result says which messages are worth paying for. Next vary **when** sharing starts:
from the beginning, or after independent exploration.

## Validating the framework first

A null result is uninformative if the messaging system is broken. Before Phase 2, scripted agents and
then real ones must pass:

- **Delivery:** every message sent is received once, in order, and logged.
- **Use:** in a task where each agent holds half of the needed facts, communicating agents succeed and
  isolated ones cannot. If they fail, fix the protocol before testing anything else.
- **Truncation:** the log shows when context limits dropped a message.
- **Accounting:** token totals from the log equal totals from the inference server.

## Measurements

| Quantity | How | Needs a judge? |
|---|---|---|
| Coordination cost | Share of tokens spent writing and reading messages | No |
| Solution diversity | Distance between schedules produced on fixed probe workloads | No |
| Redundant work | Pairs of candidates with near-identical schedules | No |
| Premature convergence | Fall in diversity after the first message, against independent agents | No |
| Adoption | A candidate's behaviour moves towards one just shared | No |
| Improvement after feedback | Score change after a message, against placebo | No |
| Contribution | Score change when one agent's messages are removed and the run repeated | No, but costly |
| Kind of failure | Labels from a published failure taxonomy | Yes |

Comparing *schedules* rather than source text is an advantage of this environment: two programs that look
different but make the same decisions are measurably the same solution.

If a model labels transcripts, first label a random sample by hand with two raters, report agreement, and
report the model's error against those labels.

## Choosing the final answer

Every arm submits candidates through the same interface, and the same rule picks the winner: best score on
validation workloads. The simulator is a reliable judge, so agents do not need to merge or vote on
solutions. Merging is a separate condition, not the default.
