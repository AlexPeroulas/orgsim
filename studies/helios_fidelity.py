"""Does the simulator reproduce the queueing delays that Helios recorded? Development months only.

    python studies/helios_fidelity.py data/helios/data.zip

The real scheduler is described as FIFO within each VC. This compares recorded waits with those
simulated under FIFO variants, and counts how often the recorded schedule itself broke FIFO order.
"""

import io
import json
import statistics
import sys
import zipfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path

from orgsim import helios
from orgsim.engine import simulate
from orgsim.objective import waits
from orgsim.policies import POLICIES

POLICY_NAMES = ("fifo", "fifo_skip", "easy_backfill")


def measure(cluster: str, source: str) -> list[dict]:
    used = {
        w["name"]: w for w in json.loads(Path("configs/helios_split.json").read_text())["workloads"]
    }
    log = f"data/{cluster}/cluster_log.csv"
    with zipfile.ZipFile(source) as archive, archive.open(log) as raw:
        rows, _ = helios.read_rows(io.TextIOWrapper(raw, "utf-8"))
    by_vc = defaultdict(list)
    for row in rows:
        by_vc[row.vc].append((row, row.runtime))
    result = []
    for name, entry in used.items():
        source_cluster, vc, month = name.split("-")
        if source_cluster != cluster.lower() or entry["split"] != "development":
            continue
        begin, end = (
            int((datetime(d.year, d.month, d.day) - helios.EPOCH).total_seconds())
            for d in helios.month_bounds(int(month))
        )
        jobs = by_vc[vc]
        workload = helios.build_workload(jobs, begin, end)
        arriving = [row for row, _ in jobs if begin <= row.submit < end]
        skip = len(workload.jobs) - len(arriving)  # carried-over jobs
        recorded = [row.start - row.submit for row in arriving]
        # A job was overtaken if one submitted later started before it did.
        overtaken, earliest_later = 0, float("inf")
        for row in reversed(arriving):
            if row.start - row.submit > 60:
                overtaken += earliest_later < row.start - 1
            earliest_later = min(earliest_later, row.start)
        out = {
            "name": name,
            "jobs": len(arriving),
            "recorded": statistics.fmean(recorded),
            "queued": sum(w > 60 for w in recorded),
            "overtaken": overtaken,
        }
        for policy in POLICY_NAMES:
            events = simulate(
                workload, (8,) * entry["nodes"], POLICIES[policy](), placement="best_fit"
            )
            began = {e.job_id: e.time for e in events if e.kind == "started"}
            simulated = [began[j.job_id] - j.submit_time for j in workload.jobs[skip:]]
            assert len(waits(events)) == len(workload.jobs)
            close = sum(abs(a - b) <= 60 for a, b in zip(recorded, simulated, strict=True))
            out[policy] = statistics.fmean(simulated)
            out[policy + "_close"] = close
        result.append(out)
    return result


def main() -> None:
    clusters = ("Venus", "Earth", "Saturn")
    with ProcessPoolExecutor(3) as pool:
        rows = [r for part in pool.map(measure, clusters, [sys.argv[1]] * 3) for r in part]
    print(
        f"{'workload':20} {'jobs':>6} {'recorded':>9} " + " ".join(f"{p:>13}" for p in POLICY_NAMES)
    )
    for r in rows:
        print(
            f"{r['name']:20} {r['jobs']:6} {r['recorded']:9.0f} "
            + " ".join(f"{r[p]:13.0f}" for p in POLICY_NAMES)
        )
    jobs, queued = sum(r["jobs"] for r in rows), sum(r["queued"] for r in rows)
    print(
        f"\n{len(rows)} workloads, {jobs} jobs; {queued} waited over 60 s, and "
        f"{sum(r['overtaken'] for r in rows) / queued:.0%} of those were overtaken by a later job"
    )
    print(
        "mean of workload mean waits, recorded:",
        round(statistics.fmean(r["recorded"] for r in rows)),
    )
    for p in POLICY_NAMES:
        recorded, simulated = [r["recorded"] for r in rows], [r[p] for r in rows]
        rank = statistics.correlation(recorded, simulated, method="ranked")
        ratios = [r[p] / r["recorded"] for r in rows if r["recorded"] >= 60]
        print(
            f"{p:14} mean wait {statistics.fmean(r[p] for r in rows):7.0f}  "
            f"median simulated/recorded {statistics.median(ratios):5.2f}  "
            f"within 2x on {sum(0.5 <= x <= 2 for x in ratios)}/{len(ratios)} workloads  "
            f"waits within 60 s for {sum(r[p + '_close'] for r in rows) / jobs:.0%} of jobs  "
            f"rank correlation {rank:.2f}"
        )


if __name__ == "__main__":
    main()
