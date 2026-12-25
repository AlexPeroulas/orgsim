"""Property tests: invariants, plus comparisons with independent reference algorithms."""

import itertools
import statistics

import pytest
from helpers import starts, workload
from hypothesis import given, settings
from hypothesis import strategies as st

from orgsim.bound import mean_jct_bound
from orgsim.engine import simulate
from orgsim.evaluation import audit, compute_metrics, fragmented_time
from orgsim.placement import PLACEMENTS, fits, place
from orgsim.policies import POLICIES, EasyBackfill, reserve
from orgsim.workload import Workload

GPUS = 4
ALL = sorted(POLICIES)
REALISTIC = [name for name in ALL if not POLICIES[name]().oracle]


def workloads(max_size: int = 12, estimate=None) -> st.SearchStrategy[Workload]:
    """Small time ranges make ties and contention common."""
    row = st.tuples(st.integers(0, 15), st.integers(1, GPUS), st.integers(1, 10))
    slack = st.integers(-9, 9) if estimate is None else estimate
    rows = st.tuples(row, slack).map(lambda pair: (*pair[0], max(1, pair[0][2] + pair[1])))
    return st.lists(rows, max_size=max_size).map(lambda drawn: workload(*drawn))


# Clusters with GPUS GPUs in total, so one-node results bound the others.
CLUSTERS = [(4,), (2, 2), (3, 1), (1, 1, 2), (1, 1, 1, 1)]


@st.composite
def scenarios(draw, **options) -> tuple[Workload, tuple[int, ...], str]:
    """A workload, a cluster it can run on, and a placement rule."""
    nodes = draw(st.sampled_from(CLUSTERS))
    jobs = tuple(
        job.model_copy(update={"colocated": draw(st.booleans())})
        for job in draw(workloads(**options)).jobs
    )
    return Workload(jobs=jobs), nodes, draw(st.sampled_from(sorted(PLACEMENTS)))


@pytest.mark.parametrize("policy", ALL)
@given(scenario=scenarios())
def test_every_run_drains_passes_the_audit_and_repeats_exactly(policy, scenario):
    jobs, nodes, rule = scenario
    events = simulate(jobs, nodes, POLICIES[policy](), placement=rule)
    schedule = audit(jobs, nodes, events)
    assert schedule.outcome == "drained"
    assert all(r.start_time >= r.submit_time for r in schedule.records)
    if jobs.jobs:
        m = compute_metrics(schedule)
        work = sum(job.gpus * job.runtime for job in jobs.jobs)
        assert m.gpu_allocation == pytest.approx(work / (GPUS * m.makespan))
        assert m.mean_jct == pytest.approx(
            m.mean_wait + statistics.fmean(job.runtime for job in jobs.jobs)
        )
    assert simulate(jobs, nodes, POLICIES[policy](), placement=rule) == events


@pytest.mark.parametrize("policy", ALL)
@given(scenario=scenarios(), horizon=st.integers(0, 40))
def test_a_horizon_run_is_a_prefix_of_the_drained_run(policy, scenario, horizon):
    jobs, nodes, rule = scenario
    full = simulate(jobs, nodes, POLICIES[policy](), placement=rule)
    cut = simulate(jobs, nodes, POLICIES[policy](), horizon, rule)
    audit(jobs, nodes, cut, horizon)
    assert cut[:-1] == [event for event in full[:-1] if event.time <= horizon]


@given(jobs=workloads(max_size=30))
def test_fifo_matches_an_independent_recurrence(jobs):
    """Under FIFO, a job starts once it has arrived, its predecessor has started, and enough
    GPUs are free. That needs no event queue: track when each GPU next becomes free."""
    free_at, previous, expected = [0] * GPUS, 0, {}
    for job in jobs.jobs:
        free_at.sort()
        start = max(job.submit_time, previous, free_at[job.gpus - 1])
        free_at[: job.gpus] = [start + job.runtime] * job.gpus
        expected[job.job_id] = previous = start
    assert starts(simulate(jobs, GPUS, POLICIES["fifo"]())) == expected


class RecordingEasy(EasyBackfill):
    """Records the first reservation that each blocked head job receives."""

    def __init__(self):
        self.promised = {}

    def schedule(self, state):
        started = super().schedule(state)
        rest = [job for job in state.pending if job.job_id not in started]
        if rest:
            # Recompute from the final state: backfilled jobs must not move the shadow time.
            by_id = {job.job_id: job for job in state.pending}
            running = [(r.start_time + r.estimate, dict(r.gpus_by_node)) for r in state.running]
            free = list(state.free_by_node)
            for i in started:
                job = by_id[i]
                allocation = place(job.gpus, job.max_nodes, free, state.placement)
                free = [count - allocation.get(node, 0) for node, count in enumerate(free)]
                running.append((state.now + job.estimate, allocation))
            promise = reserve(state.now, rest[0], free, running).shadow_time
            self.promised.setdefault(rest[0].job_id, promise)
        return started


@given(scenario=scenarios(max_size=20, estimate=st.integers(0, 9)))
def test_easy_never_breaks_a_reservation_if_no_estimate_is_too_low(scenario):
    jobs, nodes, rule = scenario
    policy = RecordingEasy()
    actual = starts(simulate(jobs, nodes, policy, placement=rule))
    assert all(actual[job_id] <= promise for job_id, promise in policy.promised.items())


@given(jobs=workloads(max_size=25, estimate=st.just(0)))
def test_conservative_backfilling_keeps_every_promise_when_estimates_are_exact(jobs):
    """By definition each arriving job is promised the earliest gap that moves no earlier job.
    With exact estimates nothing ends early, so those promises are the whole schedule."""
    used = [0] * (16 + 25 * 10)
    promised = {}
    for job in jobs.jobs:
        start = job.submit_time
        while any(used[t] + job.gpus > GPUS for t in range(start, start + job.runtime)):
            start += 1
        for t in range(start, start + job.runtime):
            used[t] += job.gpus
        promised[job.job_id] = start
    assert starts(simulate(jobs, GPUS, POLICIES["conservative_backfill"]())) == promised


@pytest.mark.parametrize("policy", REALISTIC)
@given(scenario=scenarios(), cutoff=st.integers(0, 20), data=st.data())
def test_realistic_policies_cannot_depend_on_the_future(policy, scenario, cutoff, data):
    """Change everything not yet observable at `cutoff`; history up to it must not change."""
    jobs, nodes, rule = scenario
    events = simulate(jobs, nodes, POLICIES[policy](), placement=rule)
    begun = starts(events)
    changed = []
    for job in jobs.jobs:
        if job.submit_time > cutoff:
            continue  # erase future arrivals
        start = begun[job.job_id]
        if start + job.runtime > cutoff:
            shortest = cutoff - start + 1 if start <= cutoff else 1
            runtime = data.draw(st.integers(shortest, shortest + 10))
            job = job.model_copy(update={"runtime": runtime})
        changed.append(job)
    other = simulate(Workload(jobs=tuple(changed)), nodes, POLICIES[policy](), placement=rule)

    def history(log):
        return [event for event in log[:-1] if event.time <= cutoff]

    assert history(other) == history(events)


def optimal_total_jct(jobs: Workload) -> int:
    """Exact optimum by brute force. Placing jobs at their earliest feasible time, over every
    order, generates all active schedules, which include one minimizing total JCT."""
    limit = 16 + sum(job.runtime for job in jobs.jobs)
    best = None
    for order in itertools.permutations(jobs.jobs):
        used = [0] * limit
        total = 0
        for job in order:
            start = job.submit_time
            while any(used[t] + job.gpus > GPUS for t in range(start, start + job.runtime)):
                start += 1
            for t in range(start, start + job.runtime):
                used[t] += job.gpus
            total += start + job.runtime - job.submit_time
        best = total if best is None else min(best, total)
    return best


@settings(max_examples=60, deadline=None)
@given(scenario=scenarios(max_size=5).filter(lambda s: s[0].jobs))
def test_no_policy_beats_the_brute_force_optimum(scenario):
    """The optimum ignores node boundaries, so it bounds every cluster of the same size."""
    jobs, nodes, rule = scenario
    best = optimal_total_jct(jobs)
    for name in ALL:
        events = simulate(jobs, nodes, POLICIES[name](), placement=rule)
        records = audit(jobs, nodes, events).records
        assert sum(r.end_time - r.submit_time for r in records) >= best


@settings(max_examples=60, deadline=None)
@given(jobs=workloads(max_size=5).filter(lambda w: w.jobs))
def test_the_lower_bound_never_exceeds_the_brute_force_optimum(jobs):
    bound = mean_jct_bound(jobs, GPUS)
    assert bound <= optimal_total_jct(jobs) / len(jobs.jobs) + 1e-9
    assert bound >= statistics.fmean(job.runtime for job in jobs.jobs)


def test_the_lower_bound_is_exact_when_jobs_need_the_whole_cluster():
    """Jobs of 1, 2 and 3 s run one after another: they end at 1, 3 and 6."""
    jobs = workload((0, 4, 3), (0, 4, 1), (0, 4, 2))
    assert mean_jct_bound(jobs, 4) == pytest.approx((1 + 3 + 6) / 3)


def test_oracle_sjf_is_not_an_upper_bound():
    """Optimal pairs jobs 0 and 2, then runs job 1 (5 + 5 + 9). SJF starts with job 1."""
    jobs = workload((0, 1, 5), (0, 4, 4), (0, 3, 5))
    records = audit(jobs, GPUS, simulate(jobs, GPUS, POLICIES["sjf_oracle"]())).records
    assert sum(r.end_time - r.submit_time for r in records) == 4 + 9 + 9
    assert optimal_total_jct(jobs) == 5 + 5 + 9


# --- Nodes ---


@pytest.mark.parametrize("policy", ALL)
@given(jobs=workloads(), colocated=st.booleans())
def test_on_one_node_neither_placement_nor_colocation_matters(policy, jobs, colocated):
    expected = simulate(jobs, GPUS, POLICIES[policy]())
    marked = Workload(
        jobs=tuple(job.model_copy(update={"colocated": colocated}) for job in jobs.jobs)
    )
    for rule in PLACEMENTS:
        assert simulate(marked, (GPUS,), POLICIES[policy](), placement=rule) == expected
    assert fragmented_time(audit(marked, GPUS, expected)) == 0


@given(
    gpus=st.integers(1, 12),
    max_nodes=st.integers(1, 5),
    free=st.lists(st.integers(0, 8), min_size=1, max_size=5),
    rule=st.sampled_from(sorted(PLACEMENTS)),
)
def test_placement_is_exact_and_never_splits_a_job_needlessly(gpus, max_nodes, free, rule):
    allocation = place(gpus, max_nodes, free, rule)
    choices = itertools.combinations(free, min(max_nodes, len(free)))
    assert (allocation is not None) == any(sum(chosen) >= gpus for chosen in choices)
    assert (allocation is not None) == fits(gpus, max_nodes, free)
    if allocation is not None:
        assert sum(allocation.values()) == gpus
        assert all(0 < count <= free[node] for node, count in allocation.items())
        assert (len(allocation) == 1) == (max(free) >= gpus)
        assert len(allocation) <= max_nodes


def fifo_second_by_second(jobs: Workload, nodes, rule) -> dict[int, tuple[int, tuple[int, ...]]]:
    """FIFO on nodes, written without events, heaps or the placement module."""
    free_from = [[0] * size for size in nodes]  # when each GPU next becomes free
    first_id = [sum(nodes[:node]) for node in range(len(nodes))]
    queue, now, result = list(jobs.jobs), 0, {}
    while queue:
        while queue and queue[0].submit_time <= now:
            job = queue[0]
            free = [[gpu for gpu, t in enumerate(node) if t <= now] for node in free_from]
            ranked = list(range(len(nodes)))
            if rule != "first_fit":
                ranked.sort(key=lambda n: len(free[n]), reverse=rule == "worst_fit")
            whole = [n for n in ranked if len(free[n]) >= job.gpus]
            use = whole[:1] or ranked
            if job.colocated and not whole:
                sizes, limit = sorted(nodes), 1
                while sum(sizes[-limit:]) < job.gpus:
                    limit += 1
                freest = sorted(ranked, key=lambda n: (-len(free[n]), n))[: limit - 1]
                rest = job.gpus - sum(len(free[n]) for n in freest)
                last = [n for n in ranked if n not in freest and len(free[n]) >= rest]
                if not last:
                    break
                use = ranked if limit == len(nodes) else freest + last[:1]
            chosen = [(n, gpu) for n in use for gpu in free[n]][: job.gpus]
            if len(chosen) < job.gpus:
                break
            for n, gpu in chosen:
                free_from[n][gpu] = now + job.runtime
            result[job.job_id] = (now, tuple(sorted(first_id[n] + gpu for n, gpu in chosen)))
            queue.pop(0)
        now += 1
    return result


@given(scenario=scenarios(max_size=20))
def test_fifo_on_nodes_matches_an_independent_simulation(scenario):
    jobs, nodes, rule = scenario
    events = simulate(jobs, nodes, POLICIES["fifo"](), placement=rule)
    actual = {e.job_id: (e.time, e.gpu_ids) for e in events if e.kind == "started"}
    assert actual == fifo_second_by_second(jobs, nodes, rule)


def can_hold(gpus: int, free, nodes) -> bool:
    """Whether some smallest group of nodes that could hold the job has room now."""
    for size in range(1, len(nodes) + 1):
        groups = list(itertools.combinations(range(len(nodes)), size))
        if any(sum(nodes[n] for n in group) >= gpus for group in groups):
            return any(sum(free[n] for n in group) >= gpus for group in groups)
    return False


@pytest.mark.parametrize("policy", ["fifo", "easy_backfill", "sjf_skip"])
@given(scenario=scenarios(), horizon=st.integers(0, 60))
def test_fragmented_time_matches_counting_every_second(policy, scenario, horizon):
    jobs, nodes, rule = scenario
    schedule = audit(jobs, nodes, simulate(jobs, nodes, POLICIES[policy](), horizon, rule), horizon)
    count = 0
    for now in range(schedule.end_time):
        free = list(nodes)
        for r in schedule.records:
            if r.start_time is not None and r.start_time <= now < (r.end_time or 10**9):
                for gpu in r.gpu_ids:
                    node = 0
                    while gpu >= nodes[node]:
                        gpu -= nodes[node]
                        node += 1
                    free[node] -= 1
        count += any(
            r.colocated
            and r.submit_time <= now
            and (r.start_time is None or now < r.start_time)
            and r.gpus <= sum(free)
            and not can_hold(r.gpus, free, nodes)
            for r in schedule.records
        )
    assert fragmented_time(schedule) == count
