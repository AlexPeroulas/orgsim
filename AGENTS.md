# Instructions for coding agents

This is the single source of instructions for every coding agent. `CLAUDE.md` only imports it.

## What this is

OrgSim is a research platform for one question: which organizational capabilities improve the
performance of autonomous AI teams enough to justify their computational cost, and under what
conditions? Behind it: can agents that restructure their own organization beat fixed ones? The
first environment is GPU cluster scheduling. Agents will write scheduling policies, and an
independent simulator will score them.

**Current phase: 0 (simulator and evaluator). No agent code exists yet.** Do not start Phase 1
or later work without the maintainer's explicit approval.

## Start here

1. `docs/PROGRESS.md`: current state, open questions, next task.
2. `docs/DECISIONS.md`: why things are the way they are. Read it before changing a design.
3. The doc for your task: `SIMULATION`, `VALIDATION`, `ARCHITECTURE`, `EXPERIMENTS`, ...

## Commands

```
uv sync                                          # create .venv with locked dependencies
uv run pytest                                    # all tests (under a minute)
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run orgsim compare --config configs/example.yaml
```

## Code map

| Module | Responsibility |
|---|---|
| `workload.py` | Immutable jobs, JSON loading, synthetic generation |
| `placement.py` | Which nodes a job's GPUs come from |
| `policies.py` | Policy interface, redacted views, baselines |
| `engine.py` | Event loop; its only output is an event log |
| `evaluation.py` | Audits an event log, then computes metrics |
| `experiment.py` | Configs, runs, paired comparison, artifacts, `verify` |
| `cli.py` | Argument parsing and printing |

## Scientific rules

Breaking one of these invalidates results, even if every test passes.

- The evaluator never trusts the engine. Do not share scheduling logic between them.
- True runtimes and future arrivals never reach a non-oracle policy. Label every condition
  that uses privileged information, including exact runtime estimates.
- Never drop, skip or average away unfinished jobs.
- GPU **allocation** is not hardware **utilization**. Never write one for the other.
- Keep three resource systems apart: hardware running OrgSim, the agents' inference budget,
  and the simulated cluster.
- Never give an agent, role or organization an artificial performance bonus.
- Compare policies on identical workloads, paired by workload name, never by position.
- Compare mean JCT only between runs that drained.
- Label findings exploratory unless the analysis was fixed in advance. Report negative results.
- Cite only sources you have opened. Never invent results.

## Engineering rules

- Simulated time is integer seconds. Do not introduce float time.
- A change to scheduling, accounting or metrics needs a hand-worked test.
- Changing the generator's output or a saved file's meaning needs a `SCHEMA_VERSION` bump or a
  note in `docs/DECISIONS.md`.
- Prefer the smallest clear implementation. Add an abstraction when a second user of it exists.
- Update the affected doc and `docs/PROGRESS.md` in the same change.
- Never commit data, run artifacts, credentials, hostnames or personal infrastructure details.
