# Contributing

OrgSim is at an early stage (Phase 0). Bug reports, corrections to the literature review and
simulator validation cases are the most useful contributions. Please open an issue before
starting a large change.

## Setup

Install [uv](https://docs.astral.sh/uv/), then run `uv sync`. Without uv, use Python 3.11+ and
pip 25.1+:

```
python -m venv .venv
.venv/bin/python -m pip install -e . --group dev      # Windows: .venv\Scripts\python
```

## Before opening a pull request

```
uv run ruff format . && uv run ruff check .
uv run mypy
uv run pytest
```

If you changed `viewer/`, also run `npm ci`, `npm test` and `npm run build` there (Node 22.12+).

- Follow the scientific and engineering rules in [AGENTS.md](AGENTS.md). They apply to people too.
- For a new policy: state what information it uses, and add a hand-worked test. If it is
  equivalent to an existing baseline under current assumptions, do not add it.
- For a new metric: define it, and say how unfinished jobs are treated.
- For a claim about prior work: link the primary source.

Contributions are licensed under [Apache 2.0](LICENSE).
