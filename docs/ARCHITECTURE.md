# Architecture

## Today (Phase 0)

```
config.yaml --> experiment --> workload (immutable)
                                  |            \
                                  v             \
          policy <--state-- engine <-- placement  \
          (which) --job ids-> |        (where)     v
                              +--> event log --> evaluation --> metrics
                                       |                           |
                                       +------- saved run ---------+--> verify, viewer
```

| Component | Module | Depends on | Key property |
|---|---|---|---|
| Workloads | `workload.py` | pydantic | Immutable, hashed, integer time |
| Placement | `placement.py` | nothing | Chooses nodes for a job; independent of scheduling order |
| Policies | `policies.py` | placement | See redacted views only |
| Engine | `engine.py` | workloads, placement, policies | Outputs an event log and nothing else |
| Evaluation | `evaluation.py` | workloads, `Event` type | Audits the log; shares no logic with the engine, and does not import `placement` |
| Experiments | `experiment.py` | all of the above | Validated configs, provenance, `verify` |
| Objective | `objective.py` | evaluation | Provisional; compares waits with EASY's, run by run |
| CLI | `cli.py` | experiments | No logic of its own |

About 1,700 lines of Python and two runtime dependencies (pydantic, PyYAML).

The **viewer** (`viewer/`, TypeScript) is separate. It shares no code with Python and reads only saved run
directories. See [VISUALIZATION.md](VISUALIZATION.md).

### Interfaces that later phases rely on

- **`Policy.schedule(state) -> job ids`.** The only thing an agent will submit. `ClusterState` is plain data,
  including free GPUs by node and the name of the placement rule in force,
  so it can be serialized and sent to a sandboxed process without changing the interface.
- **Event log.** The only thing the evaluator and the viewer read.
- **Run directory.** Self-contained; copying it copies the experiment. `verify` checks that it is consistent, not who
  made it; see [VALIDATION.md](VALIDATION.md#saved-runs-consistency-is-not-authenticity).

### Adding things

| To add | Do this |
|---|---|
| A policy | Write a class with `oracle` and `schedule`, add it to `POLICIES`, add a hand-worked test |
| A placement rule | Add a sort key to `PLACEMENTS`, and a hand-worked test |
| A metric | Add a field to `Metrics` and compute it from `Schedule` |
| A trace | Write a converter that outputs a `Workload` JSON file |
| GPU types, sharing | Extend `Job`, `ClusterState` and the audit together; see the roadmap |

## Later phases

Planned, not built. Each box is added when its phase is approved.

```
 organization runtime (Phases 2-5)      OrgSim's own code: this is the research variable
   agents, messages, roles, budgets
        |                    |
        v                    v
 model adapter          candidate policies
   |      \                  |
 local    mock               v
 server   agent       sandbox: policy process  <--ClusterState / job ids-->  engine --> evaluation
                                                                              (trusted side)
        every call and message
                 v
          append-only ledger
```

### Agent runtime

Build the organization layer; adopt the rest. Hiring, roles, messaging and budgets are what is being
studied, so no framework should define them. For model access, limits, logs and sandboxes, the leading
candidate is **Inspect AI** (MIT, active), behind one thin adapter. It supports local model servers and
nested token limits, which suit "equal budget per organization". Before adopting it, run a short trial
against the local server: are token counts right, do limits trip, and how far do in-flight calls overshoot?
If the trial fails, write a small loop instead. The simulator must never import the agent runtime.

Not chosen: AutoGen (archived), LangGraph, OpenHands SDK, AG2 and Microsoft Agent Framework. Each solves
a different problem or is heavier than needed.

### Many logical agents, one model

An agent is data: identity, instructions, context, memory, permissions and remaining budget. It is not a
process and does not own a model. A single queue sends prompts to one loaded model. Consequences:

- Agents act in a defined turn order, because parallel wall-clock behaviour cannot be observed on one GPU.
  Order is randomized per round, recorded, and tested as a possible confound.
- Report simulated parallel time (the longest chain of dependent calls) separately from measured time.
- A deterministic mock agent implements the same adapter, so tests never need a model.

### Budget ledger

One append-only record per model call: agent, purpose (work or coordination), fresh input, cached input,
output and reasoning tokens, time, and simulator calls. Budget is reserved before a call and settled after
it, so a team cannot overspend through simultaneous requests. All budget metrics derive from the ledger, not
from framework totals.

### Sandbox

In-process `exec` with import filters is not a security boundary, and neither is a plain subprocess.

- Default: a Linux container with no network, a read-only root, a non-root user, dropped capabilities, and
  CPU, memory, process and time limits. Add gVisor on a shared server.
- No held-out data, credentials or home directories are mounted.
- On Windows, use WSL2. Windows Sandbox is not available on Home editions.
- With no sandbox available, refuse to run agent-written code. Built-in policies need none.

### Replay and regeneration

*Replaying* recorded decisions is exact and is what `verify` does. *Regenerating* model output is not
guaranteed to match, even with fixed seeds, because batching and kernels can change results. Claims rest on
recorded logs, and repeated generation is a statistical question.

## Dependencies considered

| Choice | Status | Reason |
|---|---|---|
| uv, with a lock file | Used | Reproducible installs on both platforms |
| pydantic, PyYAML | Used | Strict validation of configs and workloads |
| pytest, Hypothesis, Ruff, mypy | Used | Tests, property tests, lint, types |
| NumPy | Not yet | Standard library random streams suffice and are pinned by a test |
| Polars or Pandas, PyArrow | At trace ingestion | Needed for multi-million-row CSVs |
| SQLite | When JSON is too slow to search | A directory of JSON is enough now |
| SimPy | No | The event loop is about 70 lines; coroutines would hide the ordering rules |
| React, Vite, TypeScript, Vitest | Used by the viewer | A static site with no backend |
| D3 or a chart library | No | The charts are step lines on one shared time axis: a few lines of SVG |
| FastAPI | No | The website is static |
| Docker | Phase 1 | Sandbox for agent-written policies |
