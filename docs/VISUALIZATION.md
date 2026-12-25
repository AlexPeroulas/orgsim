# Visualization

Status: the replay viewer for Phase 0 is built and runs locally. It is not published. Views for later phases
are plans.

## Run it

Needs Node 22.12 or newer.

```
cd viewer
npm ci
npm run dev
```

Open the address it prints. `npm run build` writes a static site to `viewer/dist`; view it with `npm run preview`.

To view your own run, save one with `orgsim compare --config FILE --out DIR`, choose **Open a saved run** and
pick `DIR`. The files are read in the browser and are not sent anywhere.

| Key | Action |
|---|---|
| Space | Play or pause |
| Left, Right | One event back or forward |
| Home, End | Start or end |
| F | Next fragmentation |
| Escape | Deselect the job |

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

## The replay viewer

**What it shows.** Each node with its GPUs, colored by job; the waiting jobs and what the free GPUs say about each;
two runs of one workload under a shared clock; occupancy of every GPU over the whole run; charts of allocation, queue,
completions and fragmentation; and one selected job followed through both runs.

**What it does not do.** It has no scheduling logic. The state at a moment is a function of how many recorded events
have happened, so seeking, stepping and playing cannot disagree. "Why it is not running" compares a job with the free
GPUs. If the job would fit, the viewer says only that the policy held it, because the log does not record a reason.

**How it stays honest**

- Both sides always replay the same workload of the same saved run, so incompatible runs cannot be compared.
- "So far" holds statistics up to the clock and is labelled partial. "Whole run" holds the evaluator's recorded
  metrics. If either run did not drain, job-time averages and changes are withheld, with the reason.
- The inspector separates what the scheduler knew from hindsight (true runtime, future start and finish).
- Oracles, illustrations and single runs are labelled. Placement cannot be changed where only one rule was recorded.
- An unknown schema version, a missing file or an impossible log gives an error, not a picture.

**Examples.** `viewer/build_examples.py` records four runs with the real simulator. A test fails when they no longer
match it.

| Example | Config | Label |
|---|---|---|
| Fragmentation | `fragmentation.yaml` | Illustration |
| Backfilling | `handworked.yaml` | Illustration |
| 32-GPU cluster | `cluster.yaml` | Single run |
| Fairness tradeoff | `fairness.yaml` | Single run |

**Color.** Orange means capacity lost to node boundaries and nothing else. Run A is white and run B is blue. The eight
job colors were checked for color-blind separation on the dark background. They repeat every eight jobs, so each GPU
also shows its job number.

**Technology.** TypeScript, React and Vite, drawn with HTML and SVG. D3 was planned and proved unnecessary. Fonts are
bundled, so nothing is fetched from elsewhere.

**Limits**

- A chosen folder is read into memory. A run with 512 GPUs and 4,000 jobs plays at about 30 to 35 frames per second on the
  development laptop; move the GPUs to canvas if larger runs are needed.
- Clusters whose GPUs would be drawn smaller than 12 pixels scroll instead of fitting.
- The longest 60 waiting jobs are listed, with a count of the rest.
- It is designed for desktop. Narrow windows stack the panels, and phones have not been designed for.
- It shows single runs. Aggregates over many workloads are in the output of `orgsim compare`.
