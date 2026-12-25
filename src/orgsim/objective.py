"""The provisional scheduling objective: low mean JCT without extreme waits.

Minimize mean JCT, subject to P99 wait staying within a percentage of what EASY backfilling
gives on the same workload with the same placement rule.

The 125% limit is a starting point, not an established threshold, so every result is also
given at the other limits. docs/OBJECTIVE.md describes what the rule cannot detect.
"""

import statistics
from collections.abc import Sequence
from dataclasses import dataclass

from orgsim.engine import Event
from orgsim.evaluation import Metrics, nearest_rank

BASELINE = "easy_backfill"
LIMIT_PERCENT = 125
SENSITIVITY_PERCENTS = (100, 125, 150, 200)
# A percentage of zero allows no wait at all, and a percentage of a few seconds is noise.
# Every policy is therefore allowed a P99 wait of one minute, whatever the baseline is.
FLOOR_SECONDS = 60


@dataclass(frozen=True, slots=True)
class FairnessCheck:
    """One run against EASY backfilling on the same workload and placement."""

    workload: str
    policy: str
    placement: str
    p99_wait: int
    baseline_p99_wait: int
    wait_ratio: float | None  # None if the baseline is zero
    met: dict[str, bool]  # limit in percent -> whether P99 wait is within it
    floor_decided: bool  # at LIMIT_PERCENT, met only because of FLOOR_SECONDS
    jobs_over_limit: int  # jobs that waited longer than the LIMIT_PERCENT limit
    max_wait: int
    baseline_max_wait: int


@dataclass(frozen=True, slots=True)
class Sensitivity:
    """How many workloads a condition meets the limit on, for each limit."""

    policy: str
    placement: str
    workloads: int
    met: dict[str, int]
    median_wait_ratio: float | None
    floor_decided: int
    jobs_over_limit: int
    # Workloads where the limit is met although some job waited over twice EASY's maximum.
    met_with_extreme_wait: int


def waits(events: Sequence[Event]) -> list[int]:
    """Waiting time of every job that started, from an audited log."""
    submitted = {e.job_id: e.time for e in events if e.kind == "submitted"}
    return [e.time - submitted[e.job_id] for e in events if e.kind == "started"]


def limit_seconds(baseline_p99_wait: int, percent: int) -> float:
    return max(baseline_p99_wait * percent / 100, FLOOR_SECONDS)


def check(
    workload: str,
    condition: tuple[str, str],
    events: Sequence[Event],
    baseline: Metrics,
) -> FairnessCheck:
    """Compare a drained run with the drained baseline run it is paired with."""
    all_waits = waits(events)
    p99, base = nearest_rank(all_waits, 99), baseline.p99_wait
    assert base is not None and baseline.max_wait is not None
    limit = limit_seconds(base, LIMIT_PERCENT)
    return FairnessCheck(
        workload=workload,
        policy=condition[0],
        placement=condition[1],
        p99_wait=p99,
        baseline_p99_wait=base,
        wait_ratio=p99 / base if base else None,
        met={str(percent): p99 <= limit_seconds(base, percent) for percent in SENSITIVITY_PERCENTS},
        floor_decided=base * LIMIT_PERCENT / 100 < p99 <= limit,
        jobs_over_limit=sum(wait > limit for wait in all_waits),
        max_wait=max(all_waits),
        baseline_max_wait=baseline.max_wait,
    )


def summarize(checks: Sequence[FairnessCheck]) -> tuple[Sensitivity, ...]:
    """Count, for each condition and limit, the workloads on which it is met."""
    conditions = dict.fromkeys((c.policy, c.placement) for c in checks)
    result = []
    for policy, placement in conditions:
        own = [c for c in checks if (c.policy, c.placement) == (policy, placement)]
        ratios = [c.wait_ratio for c in own if c.wait_ratio is not None]
        result.append(
            Sensitivity(
                policy=policy,
                placement=placement,
                workloads=len(own),
                met={key: sum(c.met[key] for c in own) for key in own[0].met},
                median_wait_ratio=statistics.median(ratios) if ratios else None,
                floor_decided=sum(c.floor_decided for c in own),
                jobs_over_limit=sum(c.jobs_over_limit for c in own),
                met_with_extreme_wait=sum(
                    c.met[str(LIMIT_PERCENT)]
                    and c.max_wait > 2 * max(c.baseline_max_wait, FLOOR_SECONDS)
                    for c in own
                ),
            )
        )
    return tuple(result)
