"""How much better than the baselines could a scheduler be? Tuned and clairvoyant references.

    python studies/helios_headroom.py development runs/helios-headroom-development.json
    python studies/helios_headroom.py validation runs/helios-headroom-validation.json --exact

One family of policies with two settings is run in full. With estimates it is a realistic
scheduler, to be tuned on development and checked on validation. With exact runtimes (--exact) it
is an ORACLE, and picking its best member for each workload afterwards adds
hindsight. What that reaches is achievable by some schedule, so the room for improvement is at
least that large. The lower bound in `orgsim.bound` limits it from the other side.
"""

import argparse
import json
import math
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import ClassVar

from helios_baselines import FOLDER, MANIFEST, WORKERS, with_exact_estimates

from orgsim.bound import mean_jct_bound
from orgsim.engine import simulate
from orgsim.evaluation import Metrics, audit, compute_metrics
from orgsim.helios import load_split
from orgsim.objective import check
from orgsim.policies import ClusterState, EasyBackfill, JobView, _FreeGpus, _start_what_fits
from orgsim.workload import Workload

HOUR = 3600
KEYS = {
    "arrival": lambda job: 0,
    "short": lambda job: job.estimate,
    "small": lambda job: job.gpus * job.estimate,
    "narrow": lambda job: (job.gpus, job.estimate),
}
PATIENCE_HOURS = (0, 4, 12, 24, math.inf)


@dataclass(frozen=True)
class Patient:
    """Best-ranked jobs first, skipping those that do not fit, until some job has waited longer
    than `patience`. Then overdue jobs go first, by arrival, and the first that does not fit gets
    an EASY reservation."""

    oracle: ClassVar[bool] = False
    key: str
    patience: float

    def schedule(self, state: ClusterState) -> Sequence[int]:
        def overdue(job: JobView) -> bool:
            return state.now - job.submit_time >= self.patience

        late = [job for job in state.pending if overdue(job)]
        rest = sorted((job for job in state.pending if not overdue(job)), key=KEYS[self.key])
        if not late:
            return list(_start_what_fits(rest, _FreeGpus(state)))
        return EasyBackfill().schedule(replace(state, pending=(*late, *rest)))


def at_load(workload: Workload, load: float, target: float) -> Workload:
    """SEMI-SYNTHETIC: the same jobs with the gaps between arrivals scaled to give another load."""
    return Workload(
        jobs=tuple(
            job.model_copy(update={"submit_time": 1 + round((job.submit_time - 1) * load / target)})
            if job.submit_time > 1
            else job
            for job in workload.jobs
        )
    )


def easy(task: tuple[str, Workload, tuple[int, ...]]) -> tuple[str, Metrics, float]:
    name, workload, nodes = task
    events = simulate(workload, nodes, EasyBackfill(), placement="best_fit")
    bound = mean_jct_bound(workload, sum(nodes))
    return name, compute_metrics(audit(workload, nodes, events)), bound


def run_one(task: tuple[str, Workload, tuple[int, ...], str, float, bool, Metrics, float]) -> dict:
    name, workload, nodes, key, hours, exact, baseline, bound = task
    jobs = with_exact_estimates(workload) if exact else workload
    events = simulate(jobs, nodes, Patient(key, hours * HOUR), placement="best_fit")
    metrics = compute_metrics(audit(jobs, nodes, events))
    label = f"{key}/{hours}h" + ("+exact" if exact else "")
    return {
        "workload": name,
        "policy": label,
        "placement": "best_fit",
        "metrics": asdict(metrics),
        "check": asdict(check(name, (label, "best_fit"), events, baseline)),
        "easy_mean_jct": baseline.mean_jct,
        "easy_mean_wait": baseline.mean_wait,
        "bound": bound,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", choices=["development", "validation"])
    parser.add_argument("out", type=Path)
    parser.add_argument("--exact", action="store_true", help="add the oracle versions")
    parser.add_argument("--load", type=float, help="scale arrivals to this offered load")
    parser.add_argument("--max-jobs", type=int, default=10**9, help="leave out larger workloads")
    args = parser.parse_args()
    loaded = {
        name: work
        for name, work in load_split(args.split, FOLDER, MANIFEST).items()
        if len(work[0].jobs) <= args.max_jobs
    }
    if args.load:
        loads = {w["name"]: w["load"] for w in json.loads(MANIFEST.read_text())["workloads"]}
        loaded = {n: (at_load(w, loads[n], args.load), nodes) for n, (w, nodes) in loaded.items()}
    with ProcessPoolExecutor(WORKERS) as pool:
        baselines = {
            name: (metrics, bound)
            for name, metrics, bound in pool.map(easy, [(n, *w) for n, w in loaded.items()])
        }
        tasks = [
            (name, workload, nodes, key, hours, exact, *baselines[name])
            for name, (workload, nodes) in loaded.items()
            for key in KEYS
            for hours in PATIENCE_HOURS
            for exact in ((False, True) if args.exact else (False,))
        ]
        tasks.sort(key=lambda task: -len(task[1].jobs))
        results = list(pool.map(run_one, tasks))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(results), "utf-8")
    print(f"{len(results)} runs saved to {args.out}")


if __name__ == "__main__":
    main()
