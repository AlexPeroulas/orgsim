"""The scheduling-policy interface and the Phase 0 baselines.

A policy is called once per distinct event time, after every completion and arrival at
that time has been applied. It returns the ids of the pending jobs to start now, in order.
It does not choose GPUs: the placement rule does (see `orgsim.placement`).

Policies receive views, never `Job` objects, so true runtimes and future arrivals are not
reachable through the interface. This stops accidental leakage only. Code running in the
same process can still inspect the interpreter, so untrusted policies need a separate
process (see docs/VALIDATION.md).
"""

from bisect import bisect_left
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import ClassVar, Protocol

from orgsim.placement import Allocation, fits, place


@dataclass(frozen=True, slots=True)
class JobView:
    """What a realistic scheduler knows about a pending job."""

    job_id: int
    submit_time: int
    gpus: int
    estimate: int
    max_nodes: int  # how many nodes its GPUs may be spread over; 1 means a single node


@dataclass(frozen=True, slots=True)
class OracleJobView(JobView):
    """A pending job plus its true runtime. Only policies with `oracle = True` get this."""

    runtime: int


@dataclass(frozen=True, slots=True)
class RunningView:
    job_id: int
    gpus: int
    start_time: int
    estimate: int
    gpus_by_node: tuple[tuple[int, int], ...]  # (node, GPUs held there)


@dataclass(frozen=True, slots=True)
class ClusterState:
    now: int
    nodes: tuple[int, ...]  # GPUs on each node
    free_by_node: tuple[int, ...]
    placement: str  # the rule the engine will apply to the jobs a policy returns, in order
    pending: tuple[JobView, ...]  # (submit_time, job_id) order
    running: tuple[RunningView, ...]  # start order


class Policy(Protocol):
    oracle: ClassVar[bool]

    def schedule(self, state: ClusterState) -> Sequence[int]: ...


class _FreeGpus:
    """Free GPUs on each node during one scheduling call, updated as jobs are started.

    It applies the same placement rule as the engine, in the same order, so a policy knows
    whether each further job will fit.
    """

    def __init__(self, state: ClusterState) -> None:
        self.by_node = list(state.free_by_node)
        self.total = sum(self.by_node)
        self._placement = state.placement
        # Answers by job shape, valid until a job is started. Long queues repeat few shapes.
        self._known: dict[tuple[int, int], Allocation | None] = {}

    def place(self, job: JobView) -> Allocation | None:
        """Where the job would go now, or None if it does not fit."""
        shape = job.gpus, job.max_nodes
        if shape not in self._known:
            self._known[shape] = place(*shape, self.by_node, self._placement)
        return self._known[shape]

    def take(self, allocation: Allocation) -> None:
        for node, gpus in allocation.items():
            self.by_node[node] -= gpus
            self.total -= gpus
        self._known.clear()


def _start_in_order(jobs: Sequence[JobView], free: _FreeGpus) -> dict[int, Allocation]:
    """Start jobs in the given order, stopping at the first that does not fit."""
    started = {}
    for job in jobs:
        allocation = free.place(job)
        if allocation is None:
            break
        free.take(allocation)
        started[job.job_id] = allocation
    return started


def _start_what_fits(jobs: Sequence[JobView], free: _FreeGpus) -> dict[int, Allocation]:
    """Start jobs in the given order, passing over any that does not fit."""
    started = {}
    for job in jobs:
        if not free.total:
            break  # a full cluster ends the scan, which matters when the queue is long
        allocation = free.place(job)
        if allocation is not None:
            free.take(allocation)
            started[job.job_id] = allocation
    return started


def _true_runtime(job: JobView) -> int:
    assert isinstance(job, OracleJobView)
    return job.runtime


class Fifo:
    """Strict arrival order (identical to FCFS). A blocked head job blocks everyone."""

    oracle: ClassVar[bool] = False

    def schedule(self, state: ClusterState) -> Sequence[int]:
        return list(_start_in_order(state.pending, _FreeGpus(state)))


class FifoSkip:
    """Skip-ahead FIFO: arrival order, passing over any job that does not fit.

    Nothing is held back for a job that was passed over, so a wide job can wait for as long as
    narrower ones keep arriving.
    """

    oracle: ClassVar[bool] = False

    def schedule(self, state: ClusterState) -> Sequence[int]:
        return list(_start_what_fits(state.pending, _FreeGpus(state)))


class SjfEstimate:
    """Shortest estimated runtime first. The shortest job blocks the rest if it does not fit."""

    oracle: ClassVar[bool] = False

    def schedule(self, state: ClusterState) -> Sequence[int]:
        # sorted() is stable, so ties keep arrival order.
        return list(
            _start_in_order(sorted(state.pending, key=lambda j: j.estimate), _FreeGpus(state))
        )


class SjfSkip:
    """Shortest estimated runtime first, skipping jobs that do not fit.

    No job ever holds GPUs back for another, so wide jobs can starve under sustained load.
    It is kept because it is simple and hard to beat on mean JCT alone.
    """

    oracle: ClassVar[bool] = False

    def schedule(self, state: ClusterState) -> Sequence[int]:
        return list(
            _start_what_fits(sorted(state.pending, key=lambda j: j.estimate), _FreeGpus(state))
        )


class SjfOracle:
    """ORACLE: shortest true runtime first. Not realizable, and not an upper bound.

    "Oracle" describes the information used. With multi-GPU jobs or staggered arrivals,
    shortest-job-first is not optimal even with perfect information.
    """

    oracle: ClassVar[bool] = True

    def schedule(self, state: ClusterState) -> Sequence[int]:
        return list(_start_in_order(sorted(state.pending, key=_true_runtime), _FreeGpus(state)))


class SjfSkipOracle:
    """ORACLE: `SjfSkip` ordered by true runtime.

    The gap to `SjfSkip` measures what perfect runtime prediction is worth to that heuristic.
    It says nothing about how close either is to optimal.
    """

    oracle: ClassVar[bool] = True

    def schedule(self, state: ClusterState) -> Sequence[int]:
        return list(_start_what_fits(sorted(state.pending, key=_true_runtime), _FreeGpus(state)))


@dataclass(frozen=True, slots=True)
class Reservation:
    shadow_time: int  # when the blocked head job is expected to be able to start
    free_by_node: tuple[int, ...]  # free GPUs expected then, before the head job takes its own


def reserve(
    now: int, head: JobView, free: Sequence[int], running: Sequence[tuple[int, Allocation]]
) -> Reservation:
    """Find the earliest expected time `head` fits, given (expected_end, allocation) pairs.

    A job that has outrun its estimate is expected to end at now + 1, the earliest time it
    still can: completions at `now` have already been applied.
    """
    by_node = list(free)
    shadow_time = now
    for end, allocation in sorted(running, key=lambda item: item[0]):
        end = max(end, now + 1)
        if end > shadow_time and fits(head.gpus, head.max_nodes, by_node):
            break
        shadow_time = end
        for node, gpus in allocation.items():
            by_node[node] += gpus
    return Reservation(shadow_time, tuple(by_node))


class EasyBackfill:
    """EASY (aggressive) backfilling, using estimates only.

    Jobs start in arrival order until the head job does not fit. The head job, and only it,
    gets a reservation. A later job may start now if it fits and either is expected to end by
    the shadow time, or leaves room for the head job at the shadow time. The reservation is
    recomputed on every call. If no estimate is too low, backfilling never delays the head
    job past its reservation. If some are too low, it can.

    A later job is tested only where the placement rule would put it. It is held back if that
    would block the head job, even if another node would not.
    """

    oracle: ClassVar[bool] = False

    def order(self, waiting: Sequence[JobView]) -> Sequence[JobView]:
        """The order in which jobs behind the head are tried."""
        return waiting

    def schedule(self, state: ClusterState) -> Sequence[int]:
        free = _FreeGpus(state)
        started = _start_in_order(state.pending, free)
        blocked = state.pending[len(started) :]
        if not blocked:
            return list(started)

        head = blocked[0]
        running = [(job.start_time + job.estimate, dict(job.gpus_by_node)) for job in state.running]
        running += [
            (state.now + job.estimate, started[job.job_id]) for job in state.pending[: len(started)]
        ]
        reservation = reserve(state.now, head, free.by_node, running)

        at_shadow = list(reservation.free_by_node)
        delays_head: set[tuple[int, int]] = set()  # job shapes, valid until a job is started
        for job in self.order(blocked[1:]):
            if not free.total:
                break
            allocation = free.place(job)
            if allocation is None:
                continue
            if state.now + job.estimate > reservation.shadow_time:
                shape = job.gpus, job.max_nodes
                if shape in delays_head:
                    continue
                left = [gpus - allocation.get(node, 0) for node, gpus in enumerate(at_shadow)]
                if not fits(head.gpus, head.max_nodes, left):
                    delays_head.add(shape)
                    continue
                at_shadow = left
            free.take(allocation)
            delays_head.clear()
            started[job.job_id] = allocation
        return list(started)


class EasySjbf(EasyBackfill):
    """EASY with shortest-first backfilling: the same reservation for the head job, but the jobs
    behind it are tried from shortest to longest estimate instead of in arrival order."""

    def order(self, waiting: Sequence[JobView]) -> Sequence[JobView]:
        return sorted(waiting, key=lambda j: j.estimate)


class _Plan:
    """Free GPUs by node over future time, as a step function that never ends."""

    def __init__(self, state: ClusterState) -> None:
        self.times = [state.now]
        self.free = [list(state.free_by_node)]
        ends = sorted(
            (max(job.start_time + job.estimate, state.now + 1), job.gpus_by_node)
            for job in state.running
        )
        for end, gpus_by_node in ends:
            if end > self.times[-1]:
                self.times.append(end)
                self.free.append(self.free[-1].copy())
            for node, gpus in gpus_by_node:
                self.free[-1][node] += gpus

    def _step_at(self, time: int) -> int:
        """The index of the step that starts at `time`, splitting one if needed."""
        index = bisect_left(self.times, time)
        if index == len(self.times) or self.times[index] != time:
            self.times.insert(index, time)
            self.free.insert(index, self.free[index - 1].copy())
        return index

    def take(self, start: int, end: int, allocation: Allocation) -> None:
        for step in range(self._step_at(start), self._step_at(end)):
            for node, gpus in allocation.items():
                self.free[step][node] -= gpus

    def earliest(self, job: JobView, first: int) -> tuple[int, list[int]]:
        """The first step, from `first` on, at which `job` could start and run to its estimated
        end without moving, and the GPUs that stay free on each node for that long."""
        start = first
        while True:
            end = self.times[start] + job.estimate
            lowest = self.free[start]
            for step in range(start, len(self.times)):
                if self.times[step] >= end:
                    break
                lowest = [min(pair) for pair in zip(lowest, self.free[step], strict=True)]
                if not fits(job.gpus, job.max_nodes, lowest):
                    # If this step is too full by itself, no earlier start can work either.
                    alone = fits(job.gpus, job.max_nodes, self.free[step])
                    start = start + 1 if alone else step + 1
                    break
            else:
                return start, lowest
            if self.times[step] >= end:
                return start, lowest


class ConservativeBackfill:
    """Conservative backfilling: every waiting job gets a reservation, not only the first.

    Jobs are planned in arrival order, each at the earliest time that disturbs no job planned
    before it. Those planned for now are started. The plan is made again on every call, so jobs
    move up when others end early. If estimates are exact and there is one node, no job starts
    later than it was first promised.

    Like EASY, a job starts now only where the placement rule would put it.
    """

    oracle: ClassVar[bool] = False

    def schedule(self, state: ClusterState) -> Sequence[int]:
        free = _FreeGpus(state)
        jobs = state.pending
        # Fewest GPUs wanted by this job or any after it. Once that is more than are free, no
        # further job can start now, and later reservations no longer matter.
        smallest = [job.gpus for job in jobs]
        for i in range(len(jobs) - 2, -1, -1):
            smallest[i] = min(smallest[i], smallest[i + 1])

        plan = _Plan(state)
        started = []
        for job, fewest in zip(jobs, smallest, strict=True):
            if fewest > free.total:
                break
            step, lowest = plan.earliest(job, 0)
            allocation = free.place(job) if step == 0 else None
            if allocation is not None and any(
                gpus > lowest[node] for node, gpus in allocation.items()
            ):
                allocation = None
                step, lowest = plan.earliest(job, 1)
            if allocation is not None:
                free.take(allocation)
                started.append(job.job_id)
            else:
                allocation = place(job.gpus, job.max_nodes, lowest, state.placement)
                assert allocation is not None
            begin = plan.times[step]
            plan.take(begin, begin + job.estimate, allocation)
        return started


POLICIES: dict[str, Callable[[], Policy]] = {
    "fifo": Fifo,
    "fifo_skip": FifoSkip,
    "easy_backfill": EasyBackfill,
    "easy_sjbf": EasySjbf,
    "conservative_backfill": ConservativeBackfill,
    "sjf_estimate": SjfEstimate,
    "sjf_skip": SjfSkip,
    "sjf_oracle": SjfOracle,
    "sjf_skip_oracle": SjfSkipOracle,
}
