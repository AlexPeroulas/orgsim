# Visualization

Status: design only. No frontend exists. The data it needs is available, and the replay viewer below is the
next milestone.

## Principle

The website replays recorded files. It never runs a simulator, a policy or a model for a
visitor. A static site is therefore enough: no backend, no database, no inference cost.

Every view must say which of three things it shows:

| Label | Meaning |
|---|---|
| Illustration | A constructed example. Not evidence. |
| Single run | One recorded run. An anecdote. |
| Aggregate | Many runs, with the number of runs, intervals, and exploratory or confirmatory status. |

A single run may be linked from an aggregate, but must never be shown as if it were the result.

## Data available today

`orgsim compare --out DIR` writes:

| File | Contents |
|---|---|
| `manifest.json` | Config, git commit, versions, creation time, schema version |
| `results.json` | Cluster layout, metrics per run, workload hashes, paired changes or why there are none |
| `workloads/<workload>.json` | Every job, including its true runtime, estimate and, if true, `colocated` |
| `events/<workload>/<policy>/<placement>.jsonl` | One event per line, in order |

An event has four fields:

```json
{"time": 2, "kind": "started", "job_id": 2, "gpu_ids": [3]}
```

`kind` is `submitted`, `started`, `completed`, or a final `drained`, `horizon` or `stalled`.
Field meanings are in [SIMULATION.md](SIMULATION.md). Because `gpu_ids` is recorded, a viewer can
draw each job on specific GPUs without repeating any scheduling logic.

`results.json` gives the layout as `"cluster": {"nodes": [4, 4]}`. GPU ids are consecutive, so here node 0 has
GPUs 0 to 3 and node 1 has 4 to 7. Events do not repeat the node. Jobs that arrived and have not started are the
queue. A test rebuilds the cluster and the queue at chosen moments from the saved files alone.

To show the cluster at time *t*, apply every event with `time <= t`. For fast scrubbing in long
logs, the viewer can build periodic snapshots when it loads the file. They need not be stored.

## Data needed later

Agent phases will add a separate stream of organizational events (hiring, messages, tool calls,
budget transfers). It will not be mixed into the scheduling log, because it has a different
clock: inference order and tokens spent, not simulated seconds. The two are joined by evaluation
id: an organizational event says "submitted policy P", and P's simulation has its own log. The
stream is specified in [AGENT_PROTOCOL.md](AGENT_PROTOCOL.md).

Messages may contain private or unsafe text, so publishing a run needs an explicit export step
that selects fields. Raw run directories are never published directly.

## Views by phase

| Phase | Main view | Question it answers |
|---|---|---|
| 0 | Cluster replay: GPUs by node, queue, time slider, two runs side by side | Why does one policy or placement beat another here? |
| 1 | Score against tokens, with run-to-run spread and baselines | When does more inference stop helping? |
| 2 | Distribution of scores per arm at each budget | Does a team beat best-of-N at equal budget? |
| 3 | Message timeline linked to score changes | What information transfer preceded an improvement? |
| 4 | Fixed organization chart with token flow | Where does coordination cost go? |
| 5 | Organization chart over time, with scrubbing | What did the agents change, and did it help? |
| 6 | Cost against performance, with the Pareto frontier | Which mix of models is worth its price? |
| 7 | Performance around a disruption | How fast does each organization recover? |

"Preceded" is deliberate for Phase 3: a timeline shows order, not cause.

## Technology

Provisional: TypeScript, React, Vite, and D3 for scales and layout. Start with SVG. Move the GPU
chart to canvas only if a real log is too slow. Video can be recorded from the same viewer driven
by a fixed clock. These choices are not binding until the first view is built.

## First version: cluster replay (next milestone, not started)

- Load one saved run directory from disk and pick a workload.
- Show each node with its GPUs, colored by job, and the queue of waiting jobs.
- Play, pause and drag through time. Select a job to see its size, wait and estimate.
- Show two runs of the same workload side by side with a shared clock.
- Mark moments when a waiting colocated job has enough free GPUs in total but on no single node.
- Label the view "Single run" or "Illustration", as above, and always show the policy, the placement rule and
  any `ORACLE` label.

It must contain no scheduling logic. It is correct when it matches both hand-worked examples in
[SIMULATION.md](SIMULATION.md): the policy table, and job 4 waiting from 6 to 21 under `first_fit` but not
under `best_fit`.
