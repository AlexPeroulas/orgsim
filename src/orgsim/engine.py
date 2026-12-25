"""Discrete-event simulation of a cluster: one or more nodes of identical GPUs.

The engine's only output is an event log. Metrics are derived from that log by
`orgsim.evaluation`, which does not trust the engine.
"""

import heapq
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from orgsim.placement import PLACEMENTS, node_limit, place
from orgsim.policies import ClusterState, JobView, OracleJobView, Policy, RunningView
from orgsim.workload import Job, Workload, cluster_nodes

EventKind = Literal["submitted", "started", "completed", "drained", "horizon", "stalled"]


class PolicyError(ValueError):
    """A policy asked for something the cluster cannot do."""


@dataclass(frozen=True, slots=True)
class Event:
    """`gpu_ids` is set for started/completed. `job_id` is None only for the final event."""

    time: int
    kind: EventKind
    job_id: int | None = None
    gpu_ids: tuple[int, ...] = ()


def _view(job: Job, nodes: Sequence[int], oracle: bool) -> JobView:
    seen = (job.job_id, job.submit_time, job.gpus, job.estimate)
    limit = node_limit(job.gpus, job.colocated, nodes)
    return OracleJobView(*seen, limit, job.runtime) if oracle else JobView(*seen, limit)


def simulate(
    workload: Workload,
    cluster: int | Sequence[int],
    policy: Policy,
    horizon: int | None = None,
    placement: str = "first_fit",
) -> list[Event]:
    """Run `policy` on `workload` and return the event log.

    `cluster` lists the GPUs on each node; a plain number is one node. The policy picks the
    jobs to start and their order. `placement` then picks the GPUs for each, in that order.

    With no horizon the workload is drained. With one, events at `horizon` are applied and
    later ones are not. The log always ends with exactly one of:
      drained  every job completed
      horizon  time ran out first
      stalled  jobs are pending, nothing is running or due to arrive, and the policy
               started nothing, so no further event can ever occur
    """
    nodes = cluster_nodes(cluster)
    if placement not in PLACEMENTS:
        raise ValueError(f"unknown placement {placement!r}; choose from {sorted(PLACEMENTS)}")
    if horizon is not None and horizon < 0:
        raise ValueError("horizon must not be negative")
    too_big = [job.job_id for job in workload.jobs if job.gpus > sum(nodes)]
    if too_big:
        raise ValueError(f"jobs {too_big[:5]} need more than the cluster has, even when empty")

    jobs = {job.job_id: job for job in workload.jobs}
    arrivals = workload.jobs
    next_arrival = 0
    now = 0
    node_of = [node for node, size in enumerate(nodes) for _ in range(size)]  # by GPU id
    # One heap per node, so the lowest-numbered free GPUs of a node are used first.
    free: list[list[int]] = [[] for _ in nodes]
    for gpu, node in enumerate(node_of):
        free[node].append(gpu)
    pending: dict[int, JobView] = {}
    running: dict[int, RunningView] = {}
    gpus_of: dict[int, tuple[int, ...]] = {}
    completions: list[tuple[int, int]] = []  # heap of (end_time, job_id)
    log: list[Event] = []

    while completions or next_arrival < len(arrivals):
        times = []
        if completions:
            times.append(completions[0][0])
        if next_arrival < len(arrivals):
            times.append(arrivals[next_arrival].submit_time)
        if horizon is not None and min(times) > horizon:
            log.append(Event(horizon, "horizon"))
            return log
        now = min(times)

        while completions and completions[0][0] == now:
            _, job_id = heapq.heappop(completions)
            del running[job_id]
            released = gpus_of.pop(job_id)
            for gpu in released:
                heapq.heappush(free[node_of[gpu]], gpu)
            log.append(Event(now, "completed", job_id, released))

        while next_arrival < len(arrivals) and arrivals[next_arrival].submit_time == now:
            job = arrivals[next_arrival]
            next_arrival += 1
            pending[job.job_id] = _view(job, nodes, policy.oracle)
            log.append(Event(now, "submitted", job.job_id))

        if not pending:
            continue
        # shortcut: copies the queue on every call, so cost grows with events x queue length;
        # profile before replaying traces of more than about 100k jobs.
        state = ClusterState(
            now,
            nodes,
            tuple(len(gpus) for gpus in free),
            placement,
            tuple(pending.values()),
            tuple(running.values()),
        )
        for job_id in policy.schedule(state):
            if job_id not in pending:
                raise PolicyError(f"t={now}: job {job_id!r} is not pending")
            job = jobs[job_id]
            limit = pending[job_id].max_nodes
            free_by_node = [len(gpus) for gpus in free]
            allocation = place(job.gpus, limit, free_by_node, placement)
            if allocation is None:
                raise PolicyError(
                    f"t={now}: job {job_id} needs {job.gpus} GPUs on at most {limit} node(s); "
                    f"free by node: {free_by_node}"
                )
            del pending[job_id]
            gpu_ids = tuple(
                sorted(
                    heapq.heappop(free[n]) for n, count in allocation.items() for _ in range(count)
                )
            )
            gpus_of[job_id] = gpu_ids
            running[job_id] = RunningView(
                job_id, job.gpus, now, job.estimate, tuple(sorted(allocation.items()))
            )
            heapq.heappush(completions, (now + job.runtime, job_id))
            log.append(Event(now, "started", job_id, gpu_ids))

    log.append(Event(now, "stalled" if pending else "drained"))
    return log
