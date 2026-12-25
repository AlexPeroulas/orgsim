"""Summarize saved runs of studies/helios_baselines.py. Pass the files of one split together.

Every workload counts once. Changes are paired with EASY on the same workload and averaged as
ratios (geometric mean). The interval resamples virtual clusters, not workloads, because months
of the same virtual cluster resemble each other.
"""

import json
import math
import random
import statistics
import sys
from collections import defaultdict
from pathlib import Path

LIMITS = ("100", "125", "150", "200")


def interval(by_vc: dict[str, list[float]]) -> tuple[float, float, float]:
    """Geometric mean ratio with a 95% cluster-bootstrap interval, as percent changes."""
    rng, groups = random.Random("bootstrap"), list(by_vc.values())
    logs = [x for group in groups for x in group]
    means = sorted(
        statistics.fmean(x for group in rng.choices(groups, k=len(groups)) for x in group)
        for _ in range(2000)
    )
    return tuple(100 * math.expm1(x) for x in (statistics.fmean(logs), means[49], means[1949]))


def main() -> None:
    runs = [run for path in sys.argv[1:] for run in json.loads(Path(path).read_text("utf-8"))]
    by_policy = defaultdict(list)
    for run in runs:
        by_policy[run["policy"], run["placement"]].append(run)
    print(
        f"{'policy':24}{'JCT vs EASY':>23}{'pooled JCT':>11}{'wait':>8}{'P99 ratio':>10}"
        f"{'max ratio':>10}   within " + " ".join(f"{x:>4}" for x in LIMITS) + "  hides extreme"
    )
    for (policy, _), own in sorted(
        by_policy.items(),
        key=lambda kv: statistics.fmean(
            r["metrics"]["mean_jct"] / r["easy_mean_jct"] for r in kv[1]
        ),
    ):
        ratios = defaultdict(list)
        for r in own:
            ratios[r["workload"].rsplit("-", 1)[0]].append(
                math.log(r["metrics"]["mean_jct"] / r["easy_mean_jct"])
            )
        mean, low, high = interval(ratios)
        checks = [r["check"] for r in own]
        jobs = sum(r["metrics"]["jobs_completed"] for r in own)
        pooled = sum(r["metrics"]["mean_jct"] * r["metrics"]["jobs_completed"] for r in own) / jobs
        wait = statistics.fmean(r["metrics"]["mean_wait"] for r in own)
        p99 = statistics.median(c["wait_ratio"] for c in checks if c["wait_ratio"])
        worst = statistics.median(
            c["max_wait"] / c["baseline_max_wait"] for c in checks if c["baseline_max_wait"]
        )
        hides = sum(
            c["met"]["125"] and c["max_wait"] > 2 * max(60, c["baseline_max_wait"]) for c in checks
        )
        print(
            f"{policy:24}{mean:+7.1f}% [{low:+5.1f},{high:+6.1f}]"
            f"{pooled:11.0f}{wait:8.0f}{p99:10.2f}{worst:10.2f}"
            f"   of {len(own):3} "
            + " ".join(f"{sum(c['met'][x] for c in checks):4}" for x in LIMITS)
            + f"{hides:8}"
        )
    easy = [r for r in runs if r["policy"] == "easy_backfill"]
    if not easy:
        return
    share = sorted(r["metrics"]["mean_wait"] / r["metrics"]["mean_jct"] for r in easy)
    room = sorted(1 - r["bound"] / r["easy_mean_jct"] for r in easy)
    for label, values in (
        ("waiting as a share of EASY's mean JCT", share),
        ("gap from EASY to the lower bound", room),
    ):
        q = [values[int(len(values) * x)] for x in (0.1, 0.25, 0.5, 0.75, 0.9)]
        print(f"{label}: p10/25/50/75/90 = " + " / ".join(f"{x:.0%}" for x in q))


if __name__ == "__main__":
    main()
