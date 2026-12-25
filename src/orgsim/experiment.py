"""Versioned experiment configs, run execution, paired comparison, and saved artifacts."""

import json
import platform
import random
import statistics
import subprocess
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from importlib.metadata import version
from itertools import product
from pathlib import Path
from typing import Annotated, Any, Self, cast

import yaml
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator, model_validator

from orgsim.engine import Event, simulate
from orgsim.evaluation import Metrics, audit, compute_metrics
from orgsim.objective import (
    BASELINE,
    FLOOR_SECONDS,
    LIMIT_PERCENT,
    FairnessCheck,
    Sensitivity,
    check,
    summarize,
)
from orgsim.placement import PLACEMENTS
from orgsim.policies import POLICIES
from orgsim.workload import (
    NonNegativeInt,
    PositiveInt,
    SyntheticSpec,
    Workload,
    generate,
    load_workload,
)

SCHEMA_VERSION = 4  # bump when the layout or meaning of saved files changes
RESAMPLES = 10_000
_EVENT = TypeAdapter(Event)

Condition = tuple[str, str]  # (policy, placement)


class ExperimentConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]*$")
    gpus: PositiveInt | None = None  # a one-node cluster
    nodes: tuple[PositiveInt, ...] | None = Field(default=None, min_length=1)  # GPUs per node
    # Every policy runs with every placement. The first of each is the comparison baseline.
    policies: tuple[str, ...] = Field(min_length=1)
    placements: tuple[str, ...] = Field(default=("first_fit",), min_length=1)
    horizon: NonNegativeInt | None = None  # None drains the workload
    synthetic: SyntheticSpec | None = None
    seeds: tuple[Annotated[int, Field(strict=True)], ...] = ()
    workload_file: str | None = None  # relative to the config file

    @field_validator("policies")
    @classmethod
    def _known_policies(cls, names: tuple[str, ...]) -> tuple[str, ...]:
        unknown = [name for name in names if name not in POLICIES]
        if unknown:
            raise ValueError(f"unknown policies {unknown}; choose from {sorted(POLICIES)}")
        if len(set(names)) != len(names):
            raise ValueError("policies must be unique")
        return names

    @field_validator("placements")
    @classmethod
    def _known_placements(cls, names: tuple[str, ...]) -> tuple[str, ...]:
        unknown = [name for name in names if name not in PLACEMENTS]
        if unknown:
            raise ValueError(f"unknown placements {unknown}; choose from {sorted(PLACEMENTS)}")
        if len(set(names)) != len(names):
            raise ValueError("placements must be unique")
        return names

    @model_validator(mode="after")
    def _one_cluster_and_workload_source(self) -> Self:
        if (self.gpus is None) == (self.nodes is None):
            raise ValueError("set exactly one of gpus and nodes")
        if (self.synthetic is None) == (self.workload_file is None):
            raise ValueError("set exactly one of synthetic and workload_file")
        if bool(self.seeds) != (self.synthetic is not None):
            raise ValueError("seeds are required with synthetic and not allowed otherwise")
        if len(set(self.seeds)) != len(self.seeds):
            raise ValueError("seeds must be unique")
        return self

    @property
    def cluster(self) -> tuple[int, ...]:
        """GPUs on each node."""
        return self.nodes if self.nodes is not None else (self.gpus or 0,)

    @property
    def conditions(self) -> tuple[Condition, ...]:
        return tuple(product(self.policies, self.placements))


def load_config(path: Path) -> ExperimentConfig:
    return ExperimentConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def load_workloads(config: ExperimentConfig, config_dir: Path) -> dict[str, Workload]:
    """Return the experiment's workloads, keyed by a label that is safe in file names."""
    if config.synthetic is not None:
        return {f"seed-{seed}": generate(config.synthetic, seed) for seed in config.seeds}
    assert config.workload_file is not None
    path = config_dir / config.workload_file
    return {path.stem: load_workload(path)}


@dataclass(frozen=True, slots=True)
class Run:
    workload: str
    policy: str
    placement: str
    events: list[Event]
    metrics: Metrics

    @property
    def condition(self) -> Condition:
        return self.policy, self.placement


def execute(
    workloads: dict[str, Workload],
    cluster: int | Sequence[int],
    conditions: Sequence[Condition],
    horizon: int | None = None,
) -> list[Run]:
    """Run every condition on every workload. Workloads are immutable, so inputs are identical."""
    runs = []
    for label, workload in workloads.items():
        for policy, placement in conditions:
            events = simulate(workload, cluster, POLICIES[policy](), horizon, placement)
            metrics = compute_metrics(audit(workload, cluster, events, horizon))
            runs.append(Run(label, policy, placement, events, metrics))
    return runs


@dataclass(frozen=True, slots=True)
class PairedChange:
    """Mean per-workload change in mean JCT against the baseline condition, in percent."""

    policy: str
    placement: str
    baseline_policy: str
    baseline_placement: str
    workloads: int
    mean_percent: float
    ci95_low: float
    ci95_high: float


@dataclass(frozen=True, slots=True)
class Comparison:
    """Whether mean JCT may be compared across these runs, and the paired changes if so."""

    mean_jct_comparable: bool
    reason: str | None  # why there is no comparison, or no interval
    paired_mean_jct_change: tuple[PairedChange, ...]


def _check_grid(
    found: Sequence[tuple[str, Condition]],
    workloads: Iterable[str],
    conditions: Sequence[Condition],
) -> None:
    """Require exactly one run for every workload and condition, and no others."""
    expected = set(product(workloads, conditions))
    for problem, keys in (
        ("duplicate", {key for key, count in Counter(found).items() if count > 1}),
        ("missing", expected - set(found)),
        ("unexpected", set(found) - expected),
    ):
        if keys:
            raise ValueError(f"{len(keys)} {problem} run(s), including {min(keys)}")


def compare(
    runs: Sequence[Run], workloads: Iterable[str], conditions: Sequence[Condition]
) -> Comparison:
    """Compare each condition with the first one, pairing runs by workload label.

    Mean JCT is comparable only if every run drained. A run cut by a horizon describes fewer
    jobs, and keeping only the workloads that happened to drain would select the easy ones.

    The interval is a percentile bootstrap over workloads. It describes variation across
    seeds of one generator, not across real clusters, and it is too narrow for few seeds.
    The result does not depend on the order of `runs` or `workloads`.
    """
    labels = sorted(workloads)
    _check_grid([(run.workload, run.condition) for run in runs], labels, conditions)
    cut = Counter(run.metrics.outcome for run in runs if run.metrics.outcome != "drained")
    if cut:
        detail = ", ".join(f"{kind}: {count}" for kind, count in sorted(cut.items()))
        return Comparison(False, f"{cut.total()} of {len(runs)} runs did not drain ({detail})", ())
    jct = {}
    for run in runs:
        if run.metrics.mean_jct is None:
            return Comparison(False, f"workload {run.workload} has no jobs", ())
        jct[run.workload, run.condition] = run.metrics.mean_jct
    if len(labels) < 2:
        return Comparison(True, "an interval needs at least 2 workloads", ())
    baseline = conditions[0]
    changes = []
    for condition in conditions[1:]:
        percent = [100 * (jct[label, condition] / jct[label, baseline] - 1) for label in labels]
        rng = random.Random("bootstrap")  # the same resamples of workloads for every condition
        means = sorted(
            statistics.fmean(rng.choices(percent, k=len(percent))) for _ in range(RESAMPLES)
        )
        low, high = means[int(0.025 * RESAMPLES)], means[int(0.975 * RESAMPLES) - 1]
        changes.append(
            PairedChange(*condition, *baseline, len(labels), statistics.fmean(percent), low, high)
        )
    return Comparison(True, None, tuple(changes))


@dataclass(frozen=True, slots=True)
class Objective:
    """The provisional objective: least mean JCT within a P99 wait limit relative to EASY."""

    status: str
    minimize: str
    baseline_policy: str
    limit_percent: int
    floor_seconds: int
    reason: str | None  # why the limit could not be evaluated
    sensitivity: tuple[Sensitivity, ...]
    checks: tuple[FairnessCheck, ...]


def evaluate_objective(runs: Sequence[Run]) -> Objective:
    """Check every run against EASY on the same workload and placement."""

    def result(reason: str | None, checks: Sequence[FairnessCheck] = ()) -> Objective:
        return Objective(
            "provisional",
            "mean_jct",
            BASELINE,
            LIMIT_PERCENT,
            FLOOR_SECONDS,
            reason,
            summarize(checks),
            tuple(checks),
        )

    if any(run.metrics.p99_wait is None for run in runs):
        return result("some runs did not drain or have no jobs")
    baselines = {(r.workload, r.placement): r.metrics for r in runs if r.policy == BASELINE}
    if not baselines:
        return result(f"{BASELINE} is not among the policies")
    return result(
        None,
        [
            check(r.workload, r.condition, r.events, baselines[r.workload, r.placement])
            for r in runs
        ],
    )


def _git(*args: str) -> str | None:
    try:
        done = subprocess.run(
            ["git", *args],
            cwd=Path(__file__).parent,
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip()


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")


def results_dict(
    config: ExperimentConfig, workloads: dict[str, Workload], runs: Sequence[Run]
) -> dict[str, Any]:
    comparison = compare(runs, workloads, config.conditions)
    # In the order of the config, so that the result does not depend on the order of `runs`.
    order = {key: i for i, key in enumerate(product(sorted(workloads), config.conditions))}
    runs = sorted(runs, key=lambda run: order[run.workload, run.condition])
    results = {
        "schema_version": SCHEMA_VERSION,
        # GPU ids in the event logs are consecutive: node 0 holds the first ones, and so on.
        "cluster": {"nodes": list(config.cluster)},
        "workloads": {
            label: {
                "sha256": workload.sha256,
                "jobs": len(workload.jobs),
                "estimates_are_exact": workload.estimates_are_exact,
            }
            for label, workload in workloads.items()
        },
        "runs": [
            {
                "workload": run.workload,
                "policy": run.policy,
                "placement": run.placement,
                "oracle": POLICIES[run.policy]().oracle,
                "metrics": asdict(run.metrics),
            }
            for run in runs
        ],
        "comparison": asdict(comparison),
        "objective": asdict(evaluate_objective(runs)),
    }
    return cast(dict[str, Any], json.loads(json.dumps(results)))  # exactly what a file holds


def save(
    out: Path, config: ExperimentConfig, workloads: dict[str, Workload], runs: Sequence[Run]
) -> None:
    """Write artifacts to `out`, which must be new or empty.

    Everything except manifest.json is a pure function of the config, the workload files and
    the code, so two saved runs can be compared byte for byte.
    """
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(f"{out} is not empty; choose a new output directory")
    status = _git("status", "--porcelain")
    _write_json(
        out / "manifest.json",
        {
            "schema_version": SCHEMA_VERSION,
            "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "git_commit": _git("rev-parse", "HEAD"),
            "git_dirty": None if status is None else bool(status),
            "versions": {
                "orgsim": version("orgsim"),
                "python": platform.python_version(),
                "pydantic": version("pydantic"),
            },
            "platform": platform.system(),
            "config": config.model_dump(mode="json"),
        },
    )
    _write_json(out / "results.json", results_dict(config, workloads, runs))
    for label, workload in workloads.items():
        _write_json(
            out / "workloads" / f"{label}.json",
            workload.model_dump(mode="json", exclude_defaults=True),
        )
    for run in runs:
        path = out / _event_file(run.workload, run.condition)
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = (json.dumps(asdict(event)) + "\n" for event in run.events)
        path.write_text("".join(lines), encoding="utf-8", newline="\n")


def _first_difference(recorded: Any, expected: Any, where: str) -> str | None:
    """Describe the first place where two JSON values differ."""
    if isinstance(recorded, dict) and isinstance(expected, dict):
        if recorded.keys() != expected.keys():
            return f"{where}: fields differ: {sorted(recorded.keys() ^ expected.keys())}"
        pairs = [(f"{where}.{key}", recorded[key], expected[key]) for key in expected]
    elif isinstance(recorded, list) and isinstance(expected, list):
        if len(recorded) != len(expected):
            return f"{where}: {len(recorded)} entries, expected {len(expected)}"
        pairs = [
            (f"{where}[{i}]", a, b) for i, (a, b) in enumerate(zip(recorded, expected, strict=True))
        ]
    else:
        return None if recorded == expected else f"{where} is {recorded}, expected {expected}"
    return next(filter(None, (_first_difference(a, b, name) for name, a, b in pairs)), None)


def _event_file(workload: str, condition: Condition) -> str:
    policy, placement = condition
    return f"events/{workload}/{policy}/{placement}.jsonl"


def _check_files(run_dir: Path, workloads: Iterable[str], conditions: Sequence[Condition]) -> None:
    expected = {f"workloads/{label}.json" for label in workloads}
    expected |= {_event_file(*key) for key in product(workloads, conditions)}
    found = {
        path.relative_to(run_dir).as_posix()
        for folder in ("workloads", "events")
        for path in (run_dir / folder).rglob("*")
        if path.is_file()
    }
    for problem, names in (("missing", expected - found), ("unexpected", found - expected)):
        if names:
            raise ValueError(f"{problem} file {min(names)}")


def verify(run_dir: Path) -> int:
    """Check that a saved experiment is complete and consistent; return the number of runs.

    The expected results are rebuilt from the recorded config, workloads and event logs
    alone, then compared with everything in results.json. Synthetic workloads are generated
    again from the config. No policy is called, so this also works for the recorded decisions
    of a stochastic agent.

    This shows that the files agree with each other. It does not show who produced them, with
    which code, or that a log came from the policy it names. See docs/VALIDATION.md.
    """
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    results = json.loads((run_dir / "results.json").read_text(encoding="utf-8"))
    for name, data in (("manifest.json", manifest), ("results.json", results)):
        found = data.get("schema_version") if isinstance(data, dict) else None
        if found != SCHEMA_VERSION:
            raise ValueError(f"{name}: schema version {found}, expected {SCHEMA_VERSION}")
    config = ExperimentConfig.model_validate(manifest.get("config"))

    if config.workload_file is None:
        generated = load_workloads(config, run_dir)
        labels = list(generated)
    else:
        generated = {}  # the source file is not saved, so its contents cannot be rechecked
        labels = [Path(config.workload_file).stem]
    _check_files(run_dir, labels, config.conditions)
    workloads = {}
    for label in labels:
        workloads[label] = load_workload(run_dir / "workloads" / f"{label}.json")
        if label in generated and workloads[label] != generated[label]:
            raise ValueError(f"workload {label} is not what the config generates")

    runs = []
    for label, condition in product(labels, config.conditions):
        path = run_dir / _event_file(label, condition)
        try:
            events = [_EVENT.validate_json(line, strict=True) for line in path.open("rb")]
            schedule = audit(workloads[label], config.cluster, events, config.horizon)
        except ValueError as error:
            raise ValueError(f"{path}: {error}") from error
        runs.append(Run(label, *condition, events, compute_metrics(schedule)))

    def by_key(entries: Any) -> dict[tuple[str, Condition], Any]:
        try:
            keys = [(e["workload"], (e["policy"], e["placement"])) for e in entries]
        except (KeyError, TypeError) as error:
            raise ValueError("results.json: malformed run entry") from error
        _check_grid(keys, labels, config.conditions)
        return dict(zip(keys, entries, strict=True))

    expected = results_dict(config, workloads, runs)
    recorded = results | {"runs": by_key(results.get("runs"))}
    difference = _first_difference(
        recorded, expected | {"runs": by_key(expected["runs"])}, "results.json"
    )
    if difference:
        raise ValueError(difference)
    return len(runs)
