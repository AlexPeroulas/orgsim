"""Run scheduling policies on one split of the Helios workloads and save what they achieved.

    python studies/helios_baselines.py development runs/helios-development.json

Held-out workloads are refused: they are for the final evaluation of a finished method.
"""

import argparse
import json
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path

from orgsim.bound import mean_jct_bound
from orgsim.engine import simulate
from orgsim.evaluation import audit, compute_metrics
from orgsim.helios import load_split
from orgsim.objective import check
from orgsim.policies import POLICIES
from orgsim.workload import Workload

FOLDER, MANIFEST = Path("data/helios/workloads"), Path("configs/helios_split.json")
WORKERS = max(1, (os.cpu_count() or 2) - 2)


def with_exact_estimates(workload: Workload) -> Workload:
    """ORACLE: the same jobs with estimates that reveal the true runtimes."""
    return Workload(
        jobs=tuple(job.model_copy(update={"estimate": job.runtime}) for job in workload.jobs)
    )


def run_one(task: tuple[str, Workload, tuple[int, ...], str, str, bool]) -> dict:
    name, workload, nodes, policy, placement, exact = task
    jobs = with_exact_estimates(workload) if exact else workload
    events = simulate(jobs, nodes, POLICIES[policy](), placement=placement)
    metrics = compute_metrics(audit(jobs, nodes, events))
    baseline_events = simulate(workload, nodes, POLICIES["easy_backfill"](), placement=placement)
    baseline = compute_metrics(audit(workload, nodes, baseline_events))
    label = f"{policy}+exact" if exact else policy
    return {
        "workload": name,
        "policy": label,
        "placement": placement,
        "metrics": asdict(metrics),
        "check": asdict(check(name, (label, placement), events, baseline)),
        "easy_mean_jct": baseline.mean_jct,
        "bound": mean_jct_bound(workload, sum(nodes)) if policy == "easy_backfill" else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", choices=["development", "validation"])
    parser.add_argument("out", type=Path)
    parser.add_argument("--placement", default="best_fit")
    parser.add_argument("--policies", nargs="+", default=sorted(POLICIES))
    parser.add_argument(
        "--exact",
        nargs="*",
        default=["easy_backfill", "easy_sjbf"],
        help="policies to repeat with exact runtime estimates (oracle)",
    )
    parser.add_argument("--max-jobs", type=int, default=10**9, help="leave out larger workloads")
    args = parser.parse_args()
    loaded = load_split(args.split, FOLDER, MANIFEST)
    large = [name for name, (workload, _) in loaded.items() if len(workload.jobs) > args.max_jobs]
    print(f"left out for their size: {', '.join(large) or 'none'}")
    tasks = [
        (name, workload, nodes, policy, args.placement, exact)
        for name, (workload, nodes) in loaded.items()
        if name not in large
        for exact, policies in ((False, args.policies), (True, args.exact))
        for policy in policies
    ]
    tasks.sort(key=lambda task: -len(task[1].jobs) * (1 + 4 * (task[3] == "conservative_backfill")))
    with ProcessPoolExecutor(WORKERS) as pool:
        results = list(pool.map(run_one, tasks))
    results.sort(key=lambda r: (r["workload"], r["policy"]))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(results), "utf-8")
    print(f"{len(results)} runs saved to {args.out}")


if __name__ == "__main__":
    main()
