# Agent protocol

Status: a design sketch for Phases 1 to 5. Nothing here is implemented, and details should change as
earlier phases teach us more. Experimental use is described in [COLLABORATION.md](COLLABORATION.md).

## Principles

1. **Agents propose; the runtime decides.** Every action is a typed request checked against permissions and
   budget. A rejected request is logged with a reason and still costs the tokens spent on it.
2. **No artificial productivity.** Hiring an agent adds a context and spends budget. It improves nothing by
   itself.
3. **Everything is an event.** The organization at any moment can be rebuilt from its event stream.
4. **Mechanics are separate from words.** Action names shown to the model come from a vocabulary table, so
   "hire" can become "create process" without changing the code. Phase 5 depends on this.

## Agent

| Field | Meaning |
|---|---|
| id | Stable and neutral, such as `a3` |
| title, instructions | Free text, set by whoever created the agent |
| supervisor | Another agent id, or none |
| permissions | The set of action types allowed |
| budget | Tokens and simulator calls remaining |
| context, memory | Private unless shared |

## Actions

| Group | Actions | First phase |
|---|---|---|
| Work | read documentation, query development workloads, write a policy, run tests, simulate, submit a candidate | 1 |
| Memory | save a note, read notes | 1 |
| Communication | send a message, post to or read a shared log | 2 |
| Delegation | assign a task, transfer budget, report a result | 4 |
| Organization | create an agent, dismiss an agent, change title, instructions, supervisor or permissions | 5 |

An executive may submit work itself and never create anyone. That must always be a valid way to run.

## Invariants the runtime enforces

- Budget is conserved. Creating an agent *moves* budget from its creator and dismissal returns what remains.
  The total never grows.
- Permissions can be granted only by an agent that holds them.
- Supervision has no cycles. Dismissing a supervisor reassigns its reports to the next one up.
- Limits on agents, depth and message size are part of the experiment config and are shown to agents.
- Remaining budget is shown to every agent in every arm. Published evidence suggests agents spend poorly
  otherwise.
- Only development scores are visible. Validation and held-out scores are never returned to an agent.

## Event stream

Append-only JSON lines, one per action:

```json
{"seq": 41, "agent": "a1", "action": "create_agent", "args": {"title": "..."}, "ok": true,
 "tokens": {"input": 1200, "cached": 900, "output": 85}, "cause": 40}
```

`seq` gives total order. `cause` points to the event that triggered this one, which allows message chains to be
followed. A simulation result refers to its own scheduling log by evaluation id. Model prompts and responses are
stored separately and referenced by hash, because they are large and need review before publication.

## Submitting a policy

A candidate is the source of one class implementing `Policy`. Before scoring, it must load in the sandbox,
finish a small smoke workload and return only valid actions. Failures return the error text and count as a
candidate. Agents cannot declare `oracle = True`; the runtime fixes it to false.

A narrower alternative is a pure scoring function that ranks feasible jobs. Published work found narrow
interfaces both safer and better, and small local models may need one. The Phase 1 pilot should compare the two.

## Open questions

- How large should the action set be before small models stop using it reliably?
- Should a dismissed agent's notes stay in shared memory? The answer affects any claim about institutional
  knowledge.
- How should agents take turns, and does the order matter?
