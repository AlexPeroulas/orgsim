"""Tune a policy on one set of saved headroom runs and report it on another.

    python studies/helios_choose.py runs/helios-headroom-development.json \\
        runs/helios-headroom-validation.json

Rule, fixed before looking at the results: among family members within the 125% limit on at least
90% of the first set's workloads, take the lowest geometric mean of JCT relative to EASY.
In this family arrival/infh is skip-ahead FIFO and patience 0 is EASY.
"""

import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

SHARE = 0.9


def load(path: str) -> dict[str, dict[str, dict]]:
    by_policy: dict[str, dict[str, dict]] = defaultdict(dict)
    for run in json.loads(Path(path).read_text("utf-8")):
        by_policy[run["policy"]][run["workload"]] = run
    return by_policy


def ratio(run: dict) -> float:
    return run["metrics"]["mean_jct"] / run["easy_mean_jct"]


def gain(runs: list[dict]) -> str:
    change = math.expm1(statistics.fmean(math.log(ratio(r)) for r in runs))
    within = sum(r["check"]["met"]["125"] for r in runs)
    return f"{change:+7.1%}  within 125%: {within}/{len(runs)}"


def main() -> None:
    tuning, report = load(sys.argv[1]), load(sys.argv[2])

    def score(name: str) -> float:
        return statistics.fmean(math.log(ratio(r)) for r in tuning[name].values())

    realistic = [name for name in tuning if not name.endswith("+exact")]
    ranked = sorted(realistic, key=score)
    print("tuning set, best first")
    for name in ranked:
        print(f"  {name:16}{gain(list(tuning[name].values()))}")
    chosen = next(
        name
        for name in ranked
        if statistics.fmean(r["check"]["met"]["125"] for r in tuning[name].values()) >= SHARE
    )
    print(f"\nchosen: {chosen}\n\nreported on the second set")

    easy, skip = report["arrival/0h"], report["arrival/infh"]
    exact = [runs for name, runs in report.items() if name.endswith("+exact")]
    estimated = [report[name] for name in realistic]

    def best(pool: list[dict[str, dict]], workload: str, limited: bool) -> dict:
        runs = [p[workload] for p in pool if not limited or p[workload]["check"]["met"]["125"]]
        return min([*runs, easy[workload]], key=ratio)

    rows = {
        "fifo_skip": list(skip.values()),
        f"tuned: {chosen}": [report[chosen][n] for n in skip],
        "tuned, ignoring the limit: " + ranked[0]: [report[ranked[0]][n] for n in skip],
        "HINDSIGHT, best per workload, within 125%": [best(estimated, n, True) for n in skip],
        "ORACLE, best per workload, within 125%": [best(exact, n, True) for n in skip],
        "ORACLE, best per workload": [best(exact, n, False) for n in skip],
    }
    for name, runs in rows.items():
        against = [ratio(r) / ratio(s) for r, s in zip(runs, skip.values(), strict=True)]
        print(
            f"  {name:42}{gain(runs)}  against fifo_skip "
            f"{math.expm1(statistics.fmean(map(math.log, against))):+.1%}, "
            f"median {statistics.median(against) - 1:+.1%}"
        )
    bounds = [run["bound"] / run["metrics"]["mean_jct"] for run in skip.values()]
    limit = math.expm1(statistics.fmean(map(math.log, bounds)))
    print(f"  no schedule can be more than this below fifo_skip: {limit:+.1%}")

    print("\nby workload: share of fifo_skip's JCT spent waiting, then change against fifo_skip:")
    print(f"  {'':18}{'wait':>5}{'tuned':>8}{'oracle':>8}{'bound':>8}")
    table = []
    for (n, s), limit in zip(skip.items(), bounds, strict=True):
        share = s["metrics"]["mean_wait"] / s["metrics"]["mean_jct"]
        table.append(
            (share, n, ratio(report[chosen][n]), ratio(best(exact, n, True)), ratio(s), limit)
        )
    for share, n, tuned, oracle, own, limit in sorted(table, reverse=True):
        print(
            f"  {n:18}{share:5.0%}{tuned / own - 1:+8.1%}{oracle / own - 1:+8.1%}{limit - 1:+8.1%}"
        )


if __name__ == "__main__":
    main()
