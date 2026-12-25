"""Is a limit on P99 wait relative to EASY meaningful on Helios? Development workloads only.

    python studies/helios_p99.py runs/helios-development.json

1. How much does EASY's own P99 wait move when arrivals are shifted by a few seconds? A limit
   tighter than that rejects policies for noise.
2. Who waits, by GPUs requested?
"""

import json
import random
import statistics
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from helios_baselines import FOLDER, MANIFEST, WORKERS

from orgsim.engine import simulate
from orgsim.evaluation import audit, compute_metrics
from orgsim.helios import load_split
from orgsim.policies import POLICIES
from orgsim.workload import Workload

SHIFTS = 4  # shifted copies of every workload
SHIFT_SECONDS = 60


def shifted(workload: Workload, seed: int) -> Workload:
    """The same jobs in the same order, each arriving up to a minute later. Those already in the
    cluster at the start do not move."""
    rng = random.Random(f"shift-{seed}")
    times = sorted(
        job.submit_time + (rng.randint(0, SHIFT_SECONDS) if job.submit_time > 1 else 0)
        for job in workload.jobs
    )
    return Workload(
        jobs=tuple(
            job.model_copy(update={"submit_time": time})
            for job, time in zip(workload.jobs, times, strict=True)
        )
    )


def measure(task: tuple[str, Workload, tuple[int, ...], str, int]) -> tuple[str, str, dict]:
    name, workload, nodes, policy, seed = task
    jobs = shifted(workload, seed) if seed else workload
    events = simulate(jobs, nodes, POLICIES[policy](), placement="best_fit")
    m = compute_metrics(audit(jobs, nodes, events))
    return (
        name,
        policy,
        {"p99": m.p99_wait, "max": m.max_wait, "mean": m.mean_wait, "jct": m.mean_jct},
    )


def spread(values: list[float]) -> str:
    cuts = statistics.quantiles(values, n=20)
    return "  ".join(f"{label} {cuts[i]:.2f}" for label, i in (("p5", 0), ("p50", 9), ("p95", 18)))


def main() -> None:
    loaded = load_split("development", FOLDER, MANIFEST)
    tasks = [
        (name, *work, policy, seed)
        for name, work in loaded.items()
        for policy in ("easy_backfill", "fifo_skip")
        for seed in range(SHIFTS + 1)
    ]
    tasks.sort(key=lambda task: -len(task[1].jobs))
    runs = defaultdict(list)
    with ProcessPoolExecutor(WORKERS) as pool:
        for name, policy, result in pool.map(measure, tasks):
            runs[policy, name].append(result)  # in order of seed; the first is not shifted
    print(f"The same policy on the same jobs, arriving up to {SHIFT_SECONDS} s later, as a ratio:")
    for policy in ("easy_backfill", "fifo_skip"):
        for metric in ("p99", "max", "mean", "jct"):
            ratios = [
                run[metric] / own[0][metric]
                for (p, _), own in runs.items()
                if p == policy and own[0][metric] >= 60
                for run in own[1:]
            ]
            over = [sum(x > limit for x in ratios) / len(ratios) for limit in (1, 1.25, 1.5, 2)]
            print(
                f"  {policy:14}{metric:>5}  {spread(ratios)}   above 100/125/150/200%: "
                + " / ".join(f"{x:.0%}" for x in over)
            )

    waits: dict = defaultdict(lambda: defaultdict(list))
    for run in json.loads(Path(sys.argv[1]).read_text("utf-8")):
        for group in run["metrics"]["wait_by_gpus"]:
            waits[run["policy"]][group["group"]].append(group)
    print("\nMean wait in hours by GPUs requested, over all jobs of the split")
    sizes = ("1", "2", "4", "8", "16", "32", "64")
    print(f"  {'policy':22}" + "".join(f"{s:>8}" for s in sizes))
    for policy, groups in sorted(waits.items()):
        cells = []
        for size in sizes:
            jobs = sum(g["jobs"] for g in groups[size])
            cells.append(sum(g["jobs"] * g["mean_wait"] for g in groups[size]) / jobs / 3600)
        print(f"  {policy:22}" + "".join(f"{x:8.2f}" for x in cells))
    print("  jobs".ljust(24) + "".join(f"{sum(g['jobs'] for g in groups[s]):8}" for s in sizes))


if __name__ == "__main__":
    main()
