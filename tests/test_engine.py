"""Small workloads whose schedules were worked out by hand."""

import pytest
from helpers import starts, workload
from pydantic import ValidationError

from orgsim.engine import Event, PolicyError, simulate
from orgsim.evaluation import audit, compute_metrics
from orgsim.policies import (
    POLICIES,
    Fifo,
    JobView,
    OracleJobView,
    Reservation,
    RunningView,
    reserve,
)
from orgsim.workload import Job, Workload

ALL = sorted(POLICIES)


def run(jobs: Workload, gpus: int, policy: str = "fifo", horizon: int | None = None):
    events = simulate(jobs, gpus, POLICIES[policy](), horizon)
    return events, compute_metrics(audit(jobs, gpus, events, horizon))


@pytest.mark.parametrize("policy", ALL)
def test_empty_workload(policy):
    events, metrics = run(workload(), 4, policy)
    assert events == [Event(0, "drained")]
    assert metrics.jobs_completed == 0
    assert metrics.mean_jct is None and metrics.gpu_allocation is None


@pytest.mark.parametrize("policy", ALL)
def test_single_job_full_log(policy):
    events, metrics = run(workload((5, 2, 10)), 4, policy)
    assert events == [
        Event(5, "submitted", 0),
        Event(5, "started", 0, (0, 1)),
        Event(15, "completed", 0, (0, 1)),
        Event(15, "drained"),
    ]
    assert (metrics.mean_jct, metrics.mean_wait, metrics.makespan) == (10, 0, 10)
    assert metrics.gpu_allocation == 0.5  # 2 of 4 GPUs for the whole run


def test_simultaneous_arrivals_tie_break_by_id():
    events, _ = run(workload((0, 1, 5), (0, 1, 5), (0, 1, 5)), 1)
    assert starts(events) == {0: 0, 1: 5, 2: 10}


@pytest.mark.parametrize("policy", ["sjf_estimate", "sjf_oracle"])
def test_equal_runtimes_tie_break_by_arrival(policy):
    events, _ = run(workload((0, 1, 9), (2, 1, 5), (1, 1, 5)), 1, policy)
    assert starts(events) == {0: 0, 2: 9, 1: 14}


def test_simultaneous_completions_free_all_gpus_together():
    events, _ = run(workload((0, 1, 10), (0, 1, 10), (1, 2, 3)), 2)
    assert starts(events)[2] == 10


def test_job_arriving_at_a_completion_time_starts_at_once():
    events, metrics = run(workload((0, 2, 10), (10, 2, 5)), 2)
    assert starts(events) == {0: 0, 1: 10}
    assert metrics.max_wait == 0


def test_idle_period_counts_against_allocation():
    _, metrics = run(workload((0, 1, 10), (90, 1, 10)), 1)
    assert metrics.makespan == 100
    assert metrics.gpu_allocation == 0.2


def test_oversubscribed_cluster_with_known_metrics():
    # One GPU, runs back to back: ends 4, 10, 12 against submits 0, 1, 2.
    _, m = run(workload((0, 1, 4), (1, 1, 6), (2, 1, 2)), 1)
    assert m.mean_jct == pytest.approx((4 + 9 + 10) / 3)
    assert m.median_jct == 9
    assert m.p95_jct == m.p99_jct == 10
    assert m.mean_wait == pytest.approx((0 + 3 + 8) / 3)
    assert m.max_wait == 8
    assert m.mean_bounded_slowdown == pytest.approx((1 + 1 + 1) / 3)  # 10 s threshold
    assert m.gpu_allocation == 1.0
    assert m.throughput_per_hour == 3 * 3600 / 12


@pytest.mark.parametrize("policy", ALL)
def test_jobs_needing_every_gpu_run_one_at_a_time(policy):
    events, _ = run(workload((0, 4, 5), (0, 4, 5), (0, 4, 5)), 4, policy)
    assert sorted(starts(events).values()) == [0, 5, 10]


HAND_WORKED = {
    "fifo": ({0: 0, 1: 10, 2: 15, 3: 15, 4: 19}, 14.6),
    "fifo_skip": ({0: 0, 1: 10, 2: 2, 3: 6, 4: 15}, 9.4),
    "easy_backfill": ({0: 0, 1: 10, 2: 2, 3: 15, 4: 18}, 11.8),
    "easy_sjbf": ({0: 0, 1: 10, 2: 2, 3: 15, 4: 18}, 11.8),
    "conservative_backfill": ({0: 0, 1: 10, 2: 2, 3: 15, 4: 18}, 11.8),
    "sjf_estimate": ({0: 0, 1: 12, 2: 17, 3: 17, 4: 10}, 14.0),
    "sjf_skip": ({0: 0, 1: 12, 2: 2, 3: 6, 4: 10}, 8.8),
    "sjf_oracle": ({0: 0, 1: 15, 2: 2, 3: 12, 4: 10}, 10.6),
    "sjf_skip_oracle": ({0: 0, 1: 12, 2: 2, 3: 6, 4: 10}, 8.8),
}


@pytest.mark.parametrize("policy", ALL)
def test_hand_worked_example_separates_every_policy(policy):
    """The walkthrough in docs/SIMULATION.md; same jobs as examples/handworked.json."""
    jobs = workload((0, 3, 10, 10), (1, 4, 5, 6), (2, 1, 4, 8), (3, 1, 3, 12), (4, 4, 2, 2))
    events, metrics = run(jobs, 4, policy)
    expected_starts, expected_jct = HAND_WORKED[policy]
    assert starts(events) == expected_starts
    assert metrics.mean_jct == pytest.approx(expected_jct)


# --- EASY backfilling ---


def test_reservation_arithmetic():
    # 1 free now; +2 at t=10, +3 at t=20. Needing 5 waits until 20 and leaves 1 spare.
    head = lambda gpus: JobView(0, 0, gpus, 1, 1)  # noqa: E731
    assert reserve(0, head(5), [1], [(20, {0: 3}), (10, {0: 2})]) == Reservation(20, (6,))
    # Every release at the shadow time counts towards the spare GPUs.
    assert reserve(0, head(2), [1], [(10, {0: 1}), (10, {0: 4})]) == Reservation(10, (6,))
    # A job past its estimate is expected at now + 1.
    assert reserve(50, head(2), [0], [(10, {0: 2})]) == Reservation(51, (2,))


@pytest.mark.parametrize(
    ("job_f", "started_at_zero"), [((10, 480), "ABCG"), ((8, 480), "ABCF")], ids=["F=10", "F=8"]
)
def test_published_easy_example(job_f, started_at_zero):
    """The worked example in Lifka, "The ANL/IBM SP Scheduling System" (JSSPP 1995).

    A, B and C leave 8 of 128 nodes free. D is blocked, with shadow time 60 and 40 extra nodes.
    """
    queue = [(32, 120), (64, 60), (24, 180), (32, 120), (16, 120), job_f, (4, 30), (32, 120)]
    events, _ = run(workload(*((0, nodes, time) for nodes, time in queue)), 128, "easy_backfill")
    assert "".join("ABCDEFGH"[i] for i, t in starts(events).items() if t == 0) == started_at_zero


def test_backfill_may_end_exactly_at_the_shadow_time_but_not_after():
    fits = workload((0, 3, 10), (1, 4, 5), (2, 1, 8))
    late = workload((0, 3, 10), (1, 4, 5), (2, 1, 9))
    assert starts(run(fits, 4, "easy_backfill")[0]) == {0: 0, 1: 10, 2: 2}
    assert starts(run(late, 4, "easy_backfill")[0]) == {0: 0, 1: 10, 2: 15}


def test_backfill_accounts_for_jobs_started_in_the_same_call():
    jobs = workload((0, 3, 10), (0, 4, 5), (0, 1, 8), (0, 1, 9))
    assert starts(run(jobs, 4, "easy_backfill")[0]) == {0: 0, 1: 10, 2: 0, 3: 15}


def test_skip_ahead_fifo_passes_a_blocked_job_and_reserves_nothing_for_it():
    """Job 1 needs all 4 GPUs. Job 2 slips past it and then keeps it waiting to 22, not 10."""
    jobs = workload((0, 3, 10), (1, 4, 5), (2, 1, 20))
    assert starts(run(jobs, 4, "fifo_skip")[0]) == {0: 0, 1: 22, 2: 2}
    assert starts(run(jobs, 4, "easy_backfill")[0]) == {0: 0, 1: 10, 2: 15}


def test_shortest_first_backfilling_changes_only_who_fills_the_gap():
    """Job 1 is promised 10. The one spare GPU can finish job 2 (8 s) or job 3 (3 s) before then,
    not both: 8 + 3 > 9. EASY takes the first to arrive, EASY-SJBF the shorter one."""
    jobs = workload((0, 3, 10), (1, 4, 5), (1, 1, 8), (1, 1, 3))
    assert starts(run(jobs, 4, "easy_backfill")[0]) == {0: 0, 1: 10, 2: 1, 3: 15}
    assert starts(run(jobs, 4, "easy_sjbf")[0]) == {0: 0, 1: 10, 2: 15, 3: 1}


def test_conservative_backfilling_protects_every_waiting_job_not_only_the_first():
    """Job 1 is promised 10 and job 2 is promised 20. Job 3 would run from 2 to 22.

    That does not disturb job 1, which leaves one GPU spare, so EASY starts job 3 and pushes
    job 2 to 22. Conservative backfilling keeps job 2's promise and makes job 3 wait to 30.
    """
    jobs = workload((0, 2, 10), (1, 3, 10), (1, 4, 10), (2, 1, 20))
    assert starts(run(jobs, 4, "easy_backfill")[0]) == {0: 0, 1: 10, 2: 22, 3: 2}
    assert starts(run(jobs, 4, "conservative_backfill")[0]) == {0: 0, 1: 10, 2: 20, 3: 30}


def test_conservative_backfilling_moves_jobs_up_when_one_ends_early():
    """Job 0 was expected to hold 3 GPUs to 10 but ends at 4, so job 1 starts then."""
    jobs = workload((0, 3, 4, 10), (1, 4, 5), (2, 1, 9))
    assert starts(run(jobs, 4, "conservative_backfill")[0]) == {0: 0, 1: 4, 2: 9}


def test_wide_job_starves_under_sjf_skip_but_not_easy():
    # Narrow jobs overlap so that one GPU is always busy while any remain.
    jobs = workload((0, 1, 10), (1, 2, 20), *((5 * i, 1, 10) for i in range(1, 20)))
    assert starts(run(jobs, 2, "sjf_skip")[0])[1] == 105
    assert starts(run(jobs, 2, "easy_backfill")[0])[1] == 10


def test_long_job_may_backfill_onto_spare_gpus_only_once():
    # The head needs 3 of 4 GPUs at t=10, so one GPU is spare. Job 2 takes it; job 3 cannot.
    jobs = workload((0, 2, 10), (1, 3, 5), (2, 1, 100), (2, 1, 100))
    assert starts(run(jobs, 4, "easy_backfill")[0]) == {0: 0, 1: 10, 2: 2, 3: 15}


def test_underestimated_backfill_can_delay_the_head_job():
    """Documented limitation: the guarantee needs estimates that are never too low."""
    jobs = workload((0, 3, 10, 10), (1, 4, 5, 5), (2, 1, 50, 8))
    assert starts(run(jobs, 4, "fifo")[0])[1] == 10
    assert starts(run(jobs, 4, "easy_backfill")[0])[1] == 52


# --- Unfinished work ---


def test_horizon_reports_unfinished_jobs_and_withholds_averages():
    events, m = run(workload((0, 1, 10), (1, 1, 10), (99, 1, 1)), 1, horizon=15)
    assert events[-1] == Event(15, "horizon")
    assert (m.jobs_completed, m.jobs_unfinished, m.jobs_not_submitted) == (1, 1, 1)
    assert m.mean_jct is None and m.makespan is None
    assert m.mean_jct_lower_bound == (10 + 14) / 2
    assert m.gpu_allocation == 1.0


def test_completion_exactly_at_the_horizon_counts():
    _, m = run(workload((0, 1, 10)), 1, horizon=10)
    assert (m.outcome, m.jobs_completed) == ("drained", 1)


class Scripted:
    """Returns a fixed answer on every call."""

    oracle = False

    def __init__(self, *answer):
        self.answer = answer

    def schedule(self, state):
        return self.answer


def test_policy_that_never_starts_anything_is_reported_as_stalled():
    jobs = workload((0, 1, 10))
    events = simulate(jobs, 1, Scripted())
    m = compute_metrics(audit(jobs, 1, events))
    assert (m.outcome, m.jobs_unfinished, m.mean_jct) == ("stalled", 1, None)


# --- Rejection of invalid input and actions ---


@pytest.mark.parametrize("answer", [(7,), (0, 0), (0, 1)], ids=["unknown", "twice", "too big"])
def test_invalid_policy_actions_are_rejected(answer):
    with pytest.raises(PolicyError):
        simulate(workload((0, 1, 5), (0, 2, 5)), 2, Scripted(*answer))


@pytest.mark.parametrize(
    "field", [{"gpus": 0}, {"gpus": -1}, {"gpus": 0.5}, {"runtime": 0}, {"runtime": -3},
              {"runtime": 1.5}, {"estimate": 0}, {"submit_time": -1}, {"job_id": True}],
    ids=str,
)  # fmt: skip
def test_invalid_jobs_are_rejected(field):
    valid = {"job_id": 0, "submit_time": 0, "gpus": 1, "runtime": 1, "estimate": 1}
    with pytest.raises(ValidationError):
        Job(**(valid | field))


def test_duplicate_ids_are_rejected():
    job = Job(job_id=0, submit_time=0, gpus=1, runtime=1, estimate=1)
    with pytest.raises(ValidationError, match="unique"):
        Workload(jobs=(job, job))


def test_job_larger_than_the_cluster_is_rejected_not_dropped():
    with pytest.raises(ValueError, match="need more than the cluster has"):
        simulate(workload((0, 5, 1)), 4, Fifo())


def test_workload_is_immutable():
    with pytest.raises(ValidationError):
        workload((0, 1, 1)).jobs[0].runtime = 99


# --- Information access ---


class Spy(Fifo):
    def __init__(self):
        self.states = []

    def schedule(self, state):
        self.states.append(state)
        return super().schedule(state)


def test_non_oracle_policies_are_never_given_runtimes_or_future_arrivals():
    spy = Spy()
    simulate(workload((0, 1, 7, 9), (3, 1, 7, 9)), 1, spy)
    assert [[job.job_id for job in state.pending] for state in spy.states] == [[0], [1], [1]]
    assert spy.states[1].running == (RunningView(0, 1, 0, 9, ((0, 1),)),)  # the estimate, not 7
    for state in spy.states:
        assert all(type(job) is JobView for job in state.pending)
        assert not any(hasattr(job, "runtime") for job in (*state.pending, *state.running))


def test_only_the_labelled_oracle_receives_runtimes():
    assert [name for name in ALL if POLICIES[name]().oracle] == ["sjf_oracle", "sjf_skip_oracle"]
    spy = Spy()
    spy.oracle = True
    simulate(workload((0, 1, 7, 9)), 1, spy)
    assert spy.states[0].pending == (OracleJobView(0, 0, 1, 9, 1, 7),)
