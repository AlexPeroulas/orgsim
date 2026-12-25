"""Command-line interface: run, compare, verify."""

import argparse
import statistics
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

import yaml

from orgsim.evaluation import RUNTIME_GROUPS, audit
from orgsim.experiment import (
    Condition,
    ExperimentConfig,
    Objective,
    Run,
    compare,
    evaluate_objective,
    execute,
    load_config,
    load_workloads,
    save,
    verify,
)
from orgsim.objective import SENSITIVITY_PERCENTS
from orgsim.placement import PLACEMENTS
from orgsim.policies import POLICIES
from orgsim.workload import Workload

COLUMNS = {
    "mean_jct": "mean JCT",
    "mean_wait": "mean wait",
    "p99_wait": "p99 wait",
    "max_wait": "max wait",
    "mean_bounded_slowdown": "slowdown",
    "p99_bounded_slowdown": "p99 slowd.",
    "throughput_per_hour": "jobs/h",
    "gpu_allocation": "GPU alloc",
    "fragmentation_share": "fragmented",
}


GROUPS = {"wait_by_gpus": "GPUs requested", "wait_by_runtime": "true runtime"}


def _number(value: float | None) -> str:
    if value is None:
        return "-"
    return f"{value:,.3f}" if abs(value) < 10 else f"{value:,.1f}"


def _label(config: ExperimentConfig, condition: Condition) -> str:
    policy, placement = condition
    label = f"{policy} / {placement}" if len(config.cluster) > 1 else policy
    return f"{label} [ORACLE]" if POLICIES[policy]().oracle else label


def _cluster(nodes: Sequence[int]) -> str:
    if len(nodes) == 1:
        return f"{nodes[0]} GPUs"
    sizes = f"{nodes[0]} each" if len(set(nodes)) == 1 else " + ".join(map(str, nodes))
    return f"{sum(nodes)} GPUs on {len(nodes)} nodes ({sizes})"


def _print_table(rows: list[list[str]]) -> None:
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    for row in rows:
        cells = [row[0].ljust(widths[0])]
        cells += [cell.rjust(width) for cell, width in zip(row[1:], widths[1:], strict=True)]
        print("  ".join(cells).rstrip())


def _print_header(config: ExperimentConfig, workloads: dict[str, Workload]) -> None:
    jobs = sum(len(w.jobs) for w in workloads.values())
    mode = "drained" if config.horizon is None else f"fixed horizon {config.horizon} s"
    size = f"{len(workloads)} workload(s), {jobs} jobs"
    print(f"{config.name}: {size}, {_cluster(config.cluster)}, {mode}")
    if any(w.estimates_are_exact for w in workloads.values()):
        print("NOTE: estimates equal true runtimes, so every estimate-based policy is privileged.")


def _print_run(config: ExperimentConfig, workload: Workload, run: Run) -> None:
    print(f"policy: {_label(config, run.condition)}   workload: {run.workload}")
    metrics = asdict(run.metrics)
    groups = {name: metrics.pop(name) for name in GROUPS}
    for name, value in metrics.items():
        print(f"  {name:<22}{value if isinstance(value, str | int) else _number(value)}")
    for name, title in GROUPS.items():
        if groups[name]:
            rows = [[f"wait by {title}", "jobs", "mean", "p99", "max"]]
            rows += [
                [g["group"], str(g["jobs"]), _number(g["mean_wait"])]
                + [_number(g[key]) for key in ("p99_wait", "max_wait")]
                for g in groups[name]
            ]
            print()
            _print_table(rows)
    if len(workload.jobs) <= 20:
        print()
        rows = [["job", "submit", "gpus", "runtime", "estimate", "start", "end", "wait"]]
        if len(config.cluster) > 1:
            rows[0] += ["colocated", "GPU ids"]
        estimates = {job.job_id: job.estimate for job in workload.jobs}
        for r in audit(workload, config.cluster, run.events, config.horizon).records:
            wait = "-" if r.start_time is None else r.start_time - r.submit_time
            cells: list[int | str] = [
                r.job_id,
                r.submit_time,
                r.gpus,
                r.runtime,
                estimates[r.job_id],
            ]
            cells += ["-" if t is None else t for t in (r.start_time, r.end_time)]
            cells.append(wait)
            if len(config.cluster) > 1:
                cells += ["yes" if r.colocated else "no", ",".join(map(str, r.gpu_ids)) or "-"]
            rows.append([str(cell) for cell in cells])
        _print_table(rows)


def _print_comparison(config: ExperimentConfig, runs: Sequence[Run]) -> None:
    drained = all(run.metrics.outcome == "drained" for run in runs)
    # Null averages would leave a cut run's table empty; the bound is defined for every run.
    columns = COLUMNS if drained else COLUMNS | {"mean_jct_lower_bound": "JCT lower bound"}
    if len(config.cluster) == 1:  # always zero on one node
        columns = {name: title for name, title in columns.items() if name != "fragmentation_share"}
    rows = [["policy", "unfinished", "not arrived", *columns.values()]]
    for condition in config.conditions:
        metrics = [run.metrics for run in runs if run.condition == condition]
        row = [_label(config, condition), str(sum(m.jobs_unfinished for m in metrics))]
        row.append(str(sum(m.jobs_not_submitted for m in metrics)))
        for name in columns:
            values = [getattr(m, name) for m in metrics]
            row.append("-" if None in values else _number(statistics.fmean(values)))
        rows.append(row)
    _print_table(rows)
    print("\nValues are averages over workloads. Times are in seconds.")
    result = compare(runs, {run.workload for run in runs}, config.conditions)
    if not result.mean_jct_comparable:
        print(f"\nNOT COMPARABLE on mean JCT: {result.reason}.")
    if result.paired_mean_jct_change:
        baseline = _label(config, config.conditions[0])
        print(f"\nPaired change in mean JCT vs {baseline} (95% bootstrap CI):")
        names = [_label(config, (c.policy, c.placement)) for c in result.paired_mean_jct_change]
        width = max(map(len, names)) + 1
        for name, c in zip(names, result.paired_mean_jct_change, strict=True):
            print(
                f"  {name:<{width}}{c.mean_percent:+7.1f}%"
                f"  [{c.ci95_low:+.1f}, {c.ci95_high:+.1f}]  n={c.workloads}"
            )

    _print_groups(config, runs)
    _print_objective(config, evaluate_objective(runs))


def _print_groups(config: ExperimentConfig, runs: Sequence[Run]) -> None:
    """Mean wait of each kind of job, over all its jobs in all workloads."""
    for name, title in GROUPS.items():
        if any(getattr(run.metrics, name) is None for run in runs):
            return
        groups: dict[str, None] = {}
        rows = []
        for condition in config.conditions:
            total: Counter[str] = Counter()
            jobs: Counter[str] = Counter()
            for run in runs:
                if run.condition == condition:
                    for g in getattr(run.metrics, name):
                        total[g.group] += g.mean_wait * g.jobs
                        jobs[g.group] += g.jobs
                        groups[g.group] = None
            rows.append((_label(config, condition), {g: total[g] / jobs[g] for g in jobs}))
        order = [label for label, _ in RUNTIME_GROUPS] if name == "wait_by_runtime" else []
        columns = [g for g in order if g in groups] or sorted(groups, key=int)
        print(f"\nMean wait by {title}, over all jobs of all workloads:")
        _print_table(
            [["policy", *columns]]
            + [[label, *(_number(means.get(g)) for g in columns)] for label, means in rows]
        )


def _print_objective(config: ExperimentConfig, objective: Objective) -> None:
    print(
        f"\nProvisional limit: P99 wait at most {objective.limit_percent}% of"
        f" {objective.baseline_policy} on the same workload and placement,"
        f" or {objective.floor_seconds} s if that is more."
    )
    if objective.reason:
        print(f"NOT EVALUATED: {objective.reason}.")
        return
    rows = [["workloads within limit at", *(f"{p}%" for p in SENSITIVITY_PERCENTS)]]
    rows[0] += ["median ratio", "jobs over", "hidden extremes"]
    for s in objective.sensitivity:
        row = [_label(config, (s.policy, s.placement))]
        row += [f"{s.met[str(p)]}/{s.workloads}" for p in SENSITIVITY_PERCENTS]
        row += [_number(s.median_wait_ratio), str(s.jobs_over_limit), str(s.met_with_extreme_wait)]
        rows.append(row)
    _print_table(rows)
    print(
        f"Jobs over: jobs beyond the {objective.limit_percent}% limit. Hidden extremes: workloads"
        " within it although a job waited over twice EASY's maximum."
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="orgsim", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="simulate one policy on the config's first workload")
    run.add_argument("--policy", choices=sorted(POLICIES), help="default: the config's first")
    run.add_argument("--placement", choices=sorted(PLACEMENTS), help="default: the config's first")
    compare = commands.add_parser("compare", help="simulate every policy on every workload")
    for command in (run, compare):
        command.add_argument("--config", type=Path, required=True)
        command.add_argument("--out", type=Path, help="save results to this new directory")
    check = commands.add_parser("verify", help="re-audit saved event logs and metrics")
    check.add_argument("run_dir", type=Path)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "verify":
            count = verify(args.run_dir)
            print(
                f"OK: {count} run(s) verified: complete and consistent. Authorship is not checked."
            )
            return 0
        config = load_config(args.config)
        workloads = load_workloads(config, args.config.parent)
        if args.command == "run":
            label = next(iter(workloads))
            workloads = {label: workloads[label]}
            config = config.model_copy(
                update={
                    "policies": (args.policy or config.policies[0],),
                    "placements": (args.placement or config.placements[0],),
                    "seeds": config.seeds[:1],
                }
            )
        runs = execute(workloads, config.cluster, config.conditions, config.horizon)
        _print_header(config, workloads)
        if args.command == "run":
            _print_run(config, workloads[runs[0].workload], runs[0])
        else:
            _print_comparison(config, runs)
        if args.out:
            save(args.out, config, workloads, runs)
            print(f"\nSaved to {args.out}")
    except (OSError, ValueError, yaml.YAMLError) as error:  # includes pydantic, audit, policy
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0
