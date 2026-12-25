"""A lower bound on the mean JCT that any schedule could reach, even with perfect foresight.

It allows what no real schedule can do: pausing jobs, splitting them over any number of GPUs and
ignoring nodes. No policy can beat it, but it may be far below the best schedule that exists.
"""

import heapq
from collections.abc import Sequence

from orgsim.workload import Job, Workload


def _fluid_middles(jobs: Sequence[Job], gpus: int) -> dict[int, float]:
    """The mean time at which each job is processed when the whole cluster works on one job at a
    time, always the one with the least total work among those that have arrived.

    That order minimizes the sum of these means: giving a moment to a job with less total work, in
    exchange for a later one, always lowers the sum.
    `jobs` must be in order of arrival.
    """
    middle = {job.job_id: 0.0 for job in jobs}
    left = {job.job_id: job.gpus * job.runtime / gpus for job in jobs}
    total = dict(left)
    waiting: list[tuple[float, int]] = []
    clock = 0.0
    for index, job in enumerate(jobs):
        clock = max(clock, float(job.submit_time))
        heapq.heappush(waiting, (total[job.job_id], job.job_id))
        until = jobs[index + 1].submit_time if index + 1 < len(jobs) else float("inf")
        while waiting and clock < until:
            job_id = waiting[0][1]
            spent = min(left[job_id], until - clock)
            middle[job_id] += (clock + spent / 2) * spent / total[job_id]
            clock += spent
            left[job_id] -= spent
            if clock < until or left[job_id] <= 0:
                heapq.heappop(waiting)
    return middle


def mean_jct_bound(workload: Workload, gpus: int) -> float:
    """No schedule on `gpus` GPUs has a lower mean JCT than this.

    A job that runs without a break from s to s + p is processed at s + p/2 on average, so its
    completion is that mean plus p/2. Summing gives a bound for any set of jobs. The other jobs
    are counted as if they never waited. Every choice of the set gives a valid bound, so this
    drops jobs that would be counted for less than their runtime and keeps the best result.
    """
    jobs = list(workload.jobs)
    runtimes = sum(job.runtime for job in jobs)
    best = float(runtimes)
    while jobs:
        middle = _fluid_middles(jobs, gpus)
        extra = {job.job_id: middle[job.job_id] - job.runtime / 2 - job.submit_time for job in jobs}
        best = max(best, runtimes + sum(extra.values()))
        kept = [job for job in jobs if extra[job.job_id] > 0]
        if len(kept) == len(jobs):
            break
        jobs = kept
    return best / len(workload.jobs)
