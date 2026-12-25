"""The provisional objective and the tail metrics behind it, checked by hand."""

import pytest
from helpers import workload

from orgsim.engine import Event, simulate
from orgsim.evaluation import WaitGroup, audit, compute_metrics
from orgsim.experiment import evaluate_objective, execute
from orgsim.objective import check, limit_seconds, summarize
from orgsim.policies import Fifo


def test_tail_metrics_and_groups_by_hand():
    # One GPU, FIFO: starts 0, 300, 301; waits 0, 299, 299.
    jobs = workload((0, 1, 300), (1, 1, 1), (2, 1, 1800))
    metrics = compute_metrics(audit(jobs, 1, simulate(jobs, 1, Fifo())))
    assert metrics.p99_wait == 299
    # Slowdowns: 300/300 = 1; (299 + 1)/10 = 30; (299 + 1800)/1800.
    assert metrics.p99_bounded_slowdown == 30
    assert metrics.wait_by_gpus == (WaitGroup("1", 3, pytest.approx(598 / 3), 299, 299),)
    # Bounds are exclusive: 300 s is not under 5 minutes, 1800 s is not under 30.
    assert metrics.wait_by_runtime == (
        WaitGroup("<5m", 1, 299, 299, 299),
        WaitGroup("5-30m", 1, 0, 0, 0),
        WaitGroup("30m-2h", 1, 299, 299, 299),
    )


def test_groups_and_tails_are_missing_when_jobs_are_unfinished():
    jobs = workload((0, 1, 5), (0, 1, 5))
    metrics = compute_metrics(audit(jobs, 1, simulate(jobs, 1, Fifo(), 6), 6))
    assert metrics.p99_wait is None
    assert metrics.p99_bounded_slowdown is None
    assert metrics.wait_by_gpus is None
    assert metrics.wait_by_runtime is None


def log(waits: list[int]) -> list[Event]:
    return [Event(0, "submitted", i) for i in range(len(waits))] + [
        Event(wait, "started", i, (i,)) for i, wait in enumerate(waits)
    ]


def baseline(p99: int, maximum: int):
    class Fake:
        p99_wait = p99
        max_wait = maximum

    return Fake()


@pytest.mark.parametrize(
    ("p99", "met"),
    [
        (1000, [True, True, True, True]),
        (1001, [False, True, True, True]),
        (1250, [False, True, True, True]),  # exactly on the limit is within it
        (1251, [False, False, True, True]),
        (2001, [False, False, False, False]),
    ],
)
def test_each_limit_is_inclusive(p99, met):
    result = check("w", ("fifo", "first_fit"), log([p99]), baseline(1000, 1000))
    assert list(result.met.values()) == met
    assert list(result.met) == ["100", "125", "150", "200"]


def test_a_zero_or_tiny_baseline_uses_the_floor():
    assert limit_seconds(0, 200) == 60
    assert limit_seconds(48, 125) == 60
    assert limit_seconds(49, 125) == 61.25
    zero = check("w", ("fifo", "first_fit"), log([60]), baseline(0, 0))
    assert zero.wait_ratio is None  # undefined, not infinite
    assert zero.met["125"] and zero.floor_decided
    assert not check("w", ("fifo", "first_fit"), log([61]), baseline(0, 0)).met["125"]


def test_p99_does_not_see_under_one_percent_of_starved_jobs():
    # 5 of 500 jobs wait a day. Rank 495 is the last ordinary job, so P99 stays at 100.
    hidden = check("w", ("fifo", "first_fit"), log([100] * 495 + [86_400] * 5), baseline(100, 100))
    assert hidden.met["100"]
    assert hidden.jobs_over_limit == 5
    assert summarize([hidden])[0].met_with_extreme_wait == 1
    # One more starved job moves the percentile.
    seen = check("w", ("fifo", "first_fit"), log([100] * 494 + [86_400] * 6), baseline(100, 100))
    assert not seen.met["200"]


def test_each_run_is_compared_with_easy_on_its_own_workload_and_placement():
    a = workload((0, 3, 100), (1, 4, 100), (2, 1, 50))
    b = workload((0, 4, 500), (1, 4, 100))
    conditions = [(p, q) for p in ("fifo", "easy_backfill") for q in ("first_fit", "best_fit")]
    runs = execute({"a": a, "b": b}, 4, conditions)
    objective = evaluate_objective(runs)
    assert objective.reason is None
    # On a, FIFO starts job 2 at 200 (wait 198). EASY backfills it at 2, leaving job 1's wait of 99.
    waits = {(c.workload, c.policy): (c.p99_wait, c.baseline_p99_wait) for c in objective.checks}
    assert waits["a", "fifo"] == (198, 99)
    assert waits["b", "fifo"] == (499, 499)
    assert all(c.wait_ratio == 1 for c in objective.checks if c.policy == "easy_backfill")
    fifo = objective.sensitivity[0]
    assert (fifo.workloads, fifo.met) == (2, {"100": 1, "125": 1, "150": 1, "200": 2})


def test_the_limit_is_not_evaluated_without_a_baseline_or_with_cut_runs():
    jobs = workload((0, 1, 5), (0, 1, 5))
    without = evaluate_objective(execute({"w": jobs}, 1, [("fifo", "first_fit")]))
    assert without.reason == "easy_backfill is not among the policies"
    cut = evaluate_objective(execute({"w": jobs}, 1, [("easy_backfill", "first_fit")], 6))
    assert cut.reason == "some runs did not drain or have no jobs"
    assert not cut.checks
