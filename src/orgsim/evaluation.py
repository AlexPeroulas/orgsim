"""Independent evaluation: audit an event log against its workload, then compute metrics.

This module deliberately shares no logic with the engine. It rebuilds the schedule from the
log and rejects any log that breaks a physical rule, so an engine bug or a tampered log
cannot silently produce a good score.
"""

import math
import statistics
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TypeVar

from orgsim.engine import Event
from orgsim.workload import Workload, cluster_nodes

_Number = TypeVar("_Number", int, float)

BOUNDED_SLOWDOWN_THRESHOLD = 10  # seconds
# Groups of jobs by true runtime: (label, upper bound in seconds, exclusive).
RUNTIME_GROUPS = (("<5m", 300), ("5-30m", 1800), ("30m-2h", 7200), (">=2h", math.inf))


class AuditError(ValueError):
    """The event log is not a valid execution of the workload."""


@dataclass(frozen=True, slots=True)
class JobRecord:
    job_id: int
    submit_time: int
    gpus: int
    runtime: int
    colocated: bool
    start_time: int | None
    end_time: int | None
    gpu_ids: tuple[int, ...]  # empty if the job never started


@dataclass(frozen=True, slots=True)
class Schedule:
    nodes: tuple[int, ...]  # GPUs on each node
    records: tuple[JobRecord, ...]  # submitted jobs only
    not_submitted: int  # jobs due after the horizon
    end_time: int
    outcome: str


def _check(condition: bool, message: str) -> None:
    if not condition:
        raise AuditError(message)


def _node_of_gpu(nodes: Sequence[int]) -> list[int]:
    return [node for node, size in enumerate(nodes) for _ in range(size)]


def _most_gpus(count: int, free: Sequence[int]) -> int:
    """The most GPUs that `count` nodes can offer together."""
    return sum(sorted(free)[-count:])


def _fewest_nodes(gpus: int, nodes: Sequence[int]) -> int:
    """How many nodes a job needs on an empty cluster."""
    return next(n for n in range(1, len(nodes) + 1) if _most_gpus(n, nodes) >= gpus)


def audit(
    workload: Workload,
    cluster: int | Sequence[int],
    events: Sequence[Event],
    horizon: int | None = None,
) -> Schedule:
    """Rebuild the schedule from `events`, raising AuditError on any violation."""
    nodes = cluster_nodes(cluster)
    node_of = _node_of_gpu(nodes)
    jobs = {job.job_id: job for job in workload.jobs}
    submitted: set[int] = set()
    starts: dict[int, int] = {}
    ends: dict[int, int] = {}
    held: dict[int, tuple[int, ...]] = {}
    used: dict[int, tuple[int, ...]] = {}
    busy: set[int] = set()
    clock = 0

    _check(bool(events), "log is empty")
    *body, final = events
    for event in body:
        _check(event.time >= clock, f"time moved backward to {event.time}")
        clock = event.time
        _check(event.job_id in jobs, f"unknown job {event.job_id}")
        assert event.job_id is not None
        job = jobs[event.job_id]
        where = f"job {job.job_id} at t={clock}"

        if event.kind == "submitted":
            _check(job.job_id not in submitted, f"{where}: submitted twice")
            _check(clock == job.submit_time, f"{where}: submitted at the wrong time")
            submitted.add(job.job_id)
        elif event.kind == "started":
            _check(job.job_id in submitted, f"{where}: started before it arrived")
            _check(job.job_id not in starts, f"{where}: started twice")
            gpus = set(event.gpu_ids)
            _check(len(event.gpu_ids) == len(gpus) == job.gpus, f"{where}: wrong GPU count")
            _check(gpus <= set(range(len(node_of))), f"{where}: nonexistent GPU")
            _check(
                not job.colocated
                or len({node_of[gpu] for gpu in gpus}) <= _fewest_nodes(job.gpus, nodes),
                f"{where}: colocated job is split across nodes needlessly",
            )
            _check(not gpus & busy, f"{where}: GPU already in use")
            busy |= gpus
            held[job.job_id] = used[job.job_id] = event.gpu_ids
            starts[job.job_id] = clock
        elif event.kind == "completed":
            _check(job.job_id in held, f"{where}: completed while not running")
            _check(clock == starts[job.job_id] + job.runtime, f"{where}: wrong completion time")
            _check(event.gpu_ids == held[job.job_id], f"{where}: released the wrong GPUs")
            busy -= set(held.pop(job.job_id))
            ends[job.job_id] = clock
        else:
            raise AuditError(f"{event.kind!r} event before the end of the log")

    _check(final.job_id is None, "log does not end with a run outcome")
    _check(final.time >= clock, "run ended before its last event")
    _check(horizon is None or final.time <= horizon, f"t={final.time} is after the horizon")
    for job in workload.jobs:
        due = job.submit_time <= final.time
        _check(due == (job.job_id in submitted), f"job {job.job_id}: arrival missing or early")
        if job.job_id in held:
            _check(
                starts[job.job_id] + job.runtime > final.time,
                f"job {job.job_id}: completion missing",
            )
    unfinished = len(jobs) - len(ends)
    if final.kind == "drained":
        _check(unfinished == 0, f"log claims to be drained with {unfinished} unfinished jobs")
    elif final.kind == "stalled":
        _check(
            unfinished > 0 and not held and len(submitted) == len(jobs),
            "log claims to be stalled but could still progress",
        )
    else:
        _check(final.kind == "horizon", f"unknown run outcome {final.kind!r}")
        _check(horizon is not None, "log was cut, but no horizon was set")
        _check(final.time == horizon, f"run ended at t={final.time}, not at the horizon")

    return Schedule(
        nodes=nodes,
        records=tuple(
            JobRecord(
                job.job_id,
                job.submit_time,
                job.gpus,
                job.runtime,
                job.colocated,
                starts.get(job.job_id),
                ends.get(job.job_id),
                used.get(job.job_id, ()),
            )
            for job in workload.jobs
            if job.job_id in submitted
        ),
        not_submitted=len(jobs) - len(submitted),
        end_time=final.time,
        outcome=final.kind,
    )


@dataclass(frozen=True, slots=True)
class WaitGroup:
    """Waiting time of one group of jobs. With under 100 jobs, P99 is the maximum."""

    group: str
    jobs: int
    mean_wait: float
    p99_wait: int
    max_wait: int


@dataclass(frozen=True, slots=True)
class Metrics:
    """Times are in seconds. JCT is completion minus submission; wait is start minus submission.

    Every job-time statistic is None unless the run drained, so it always describes the whole
    workload. Averaging only completed jobs would reward a policy for abandoning hard ones.
    `mean_jct_lower_bound` is always defined for a non-empty run: it averages over the jobs
    that arrived, counting each unfinished one at its age when the run ended.
    """

    outcome: str
    jobs_completed: int
    jobs_unfinished: int
    jobs_not_submitted: int
    mean_jct: float | None
    median_jct: float | None
    p95_jct: int | None
    p99_jct: int | None
    mean_wait: float | None
    p95_wait: int | None
    p99_wait: int | None
    max_wait: int | None
    mean_bounded_slowdown: float | None
    p99_bounded_slowdown: float | None
    makespan: int | None
    mean_jct_lower_bound: float | None
    gpu_allocation: float | None  # allocated / available GPU-seconds; NOT hardware utilization
    throughput_per_hour: float | None
    fragmentation_share: float | None  # share of the run; see fragmented_time
    wait_by_gpus: tuple[WaitGroup, ...] | None  # grouped by GPUs requested
    wait_by_runtime: tuple[WaitGroup, ...] | None  # grouped by true runtime


def nearest_rank(values: Sequence[_Number], percent: int) -> _Number:
    """Nearest-rank percentile: the smallest value with at least percent% at or below it."""
    return sorted(values)[math.ceil(percent * len(values) / 100) - 1]


def fragmented_time(schedule: Schedule) -> int:
    """Seconds in which some waiting job was blocked by node boundaries alone.

    That is, enough GPUs were free in total for a waiting colocated job, but spread over more
    nodes than it may use. Always 0 on one node, where a lack of GPUs is only a lack of GPUs.
    """
    node_of = _node_of_gpu(schedule.nodes)
    free = list(schedule.nodes)
    waiting: Counter[int] = Counter()  # GPUs needed -> number of waiting colocated jobs
    # (time, change in waiting jobs, change in free GPUs, job)
    changes: list[tuple[int, int, int, JobRecord]] = []
    for r in schedule.records:
        changes.append((r.submit_time, 1, 0, r))
        if r.start_time is not None:
            changes.append((r.start_time, -1, -1, r))
        if r.end_time is not None:
            changes.append((r.end_time, 0, 1, r))
    fewest = {g: _fewest_nodes(g, schedule.nodes) for g in {r.gpus for r in schedule.records}}

    def is_blocked() -> bool:
        return any(_most_gpus(fewest[g], free) < g <= sum(free) for g in +waiting)

    total = clock = 0
    for time, queued, released, r in sorted(changes, key=lambda change: change[0]):
        if time > clock:
            total += (time - clock) * is_blocked()
            clock = time
        waiting[r.gpus] += queued * r.colocated
        for gpu in r.gpu_ids if released else ():
            free[node_of[gpu]] += released
    return total + (schedule.end_time - clock) * is_blocked()


def _wait_groups(
    records: Sequence[JobRecord], label: Callable[[JobRecord], str], order: Sequence[str]
) -> tuple[WaitGroup, ...]:
    waits: dict[str, list[int]] = {name: [] for name in order}
    for r in records:
        assert r.start_time is not None
        waits[label(r)].append(r.start_time - r.submit_time)
    return tuple(
        WaitGroup(name, len(w), statistics.fmean(w), nearest_rank(w, 99), max(w))
        for name, w in waits.items()
        if w
    )


def compute_metrics(schedule: Schedule) -> Metrics:
    records, end = schedule.records, schedule.end_time
    finished = [
        (r, r.start_time, r.end_time)
        for r in records
        if r.start_time is not None and r.end_time is not None
    ]
    complete = bool(records) and schedule.outcome == "drained"
    jcts = [stop - r.submit_time for r, _, stop in finished] if complete else []
    waits = [start - r.submit_time for r, start, _ in finished] if complete else []
    slowdowns = [
        max(1.0, jct / max(r.runtime, BOUNDED_SLOWDOWN_THRESHOLD))
        for (r, _, _), jct in zip(finished, jcts, strict=False)
    ]
    first = records[0].submit_time if records else end
    span = end - first
    allocated = sum(
        r.gpus * ((r.end_time if r.end_time is not None else end) - r.start_time)
        for r in records
        if r.start_time is not None
    )
    ages = [(r.end_time if r.end_time is not None else end) - r.submit_time for r in records]
    return Metrics(
        outcome=schedule.outcome,
        jobs_completed=len(finished),
        jobs_unfinished=len(records) - len(finished),
        jobs_not_submitted=schedule.not_submitted,
        mean_jct=statistics.fmean(jcts) if jcts else None,
        median_jct=float(statistics.median(jcts)) if jcts else None,
        p95_jct=nearest_rank(jcts, 95) if jcts else None,
        p99_jct=nearest_rank(jcts, 99) if jcts else None,
        mean_wait=statistics.fmean(waits) if waits else None,
        p95_wait=nearest_rank(waits, 95) if waits else None,
        p99_wait=nearest_rank(waits, 99) if waits else None,
        max_wait=max(waits) if waits else None,
        mean_bounded_slowdown=statistics.fmean(slowdowns) if slowdowns else None,
        p99_bounded_slowdown=nearest_rank(slowdowns, 99) if slowdowns else None,
        makespan=max(stop for _, _, stop in finished) - first if complete else None,
        mean_jct_lower_bound=statistics.fmean(ages) if ages else None,
        gpu_allocation=allocated / (sum(schedule.nodes) * span) if span else None,
        throughput_per_hour=3600 * len(finished) / span if span else None,
        fragmentation_share=fragmented_time(schedule) / span if span else None,
        wait_by_gpus=_wait_groups(
            records, lambda r: str(r.gpus), [str(g) for g in sorted({r.gpus for r in records})]
        )
        if complete
        else None,
        wait_by_runtime=_wait_groups(
            records,
            lambda r: next(name for name, bound in RUNTIME_GROUPS if r.runtime < bound),
            [name for name, _ in RUNTIME_GROUPS],
        )
        if complete
        else None,
    )
