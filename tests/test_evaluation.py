"""The evaluator must reject any log that is not a real execution of the workload."""

from dataclasses import replace

import pytest
from helpers import workload

from orgsim.engine import Event, simulate
from orgsim.evaluation import AuditError, audit, nearest_rank
from orgsim.policies import Fifo

JOBS = workload((0, 1, 5), (1, 1, 5), (2, 2, 5))
LOG = simulate(JOBS, 2, Fifo())
# 0 submit0  1 start0  2 submit1  3 start1  4 submit2
# 5 complete0  6 complete1  7 start2  8 complete2  9 drained


def test_valid_log_passes():
    assert audit(JOBS, 2, LOG).outcome == "drained"


def edit(index: int, **changes) -> list[Event]:
    return [*LOG[:index], replace(LOG[index], **changes), *LOG[index + 1 :]]


def overlap() -> list[Event]:
    """Job 1 consistently claims GPU 0 while job 0 is using it."""
    log = edit(3, gpu_ids=(0,))
    log[6] = replace(log[6], gpu_ids=(0,))
    return log


TAMPERED = {
    "log is empty": [],
    "does not end with a run outcome": LOG[:-1],
    "unknown run outcome": edit(9, kind="won"),
    "run ended before its last event": edit(9, time=1),
    "unknown job": [*LOG[:5], LOG[9], *LOG[5:]],
    "before the end of the log": edit(5, kind="paused"),
    "time moved backward": edit(5, time=0),
    "unknown job 42": edit(0, job_id=42),
    "submitted at the wrong time": edit(4, time=1),
    "submitted twice": [LOG[0], *LOG],
    "arrival missing": [*LOG[:4], *LOG[5:7], LOG[9]],
    "started before it arrived": [LOG[1], LOG[0], *LOG[2:]],
    "started twice": [*LOG[:2], LOG[1], *LOG[2:]],
    "GPU already in use": overlap(),
    "nonexistent GPU": edit(3, gpu_ids=(2,)),
    "wrong GPU count": edit(7, gpu_ids=(0,)),
    "2 at t=6: wrong GPU count": edit(7, gpu_ids=(0, 0)),
    "released the wrong GPUs": edit(5, gpu_ids=(1,)),
    "wrong completion time": edit(8, time=8),
    "completed while not running": [*LOG[:7], *LOG[8:]],
    "drained with 1 unfinished": [*LOG[:7], Event(6, "drained")],
    "stalled but could still progress": [*LOG[:8], Event(6, "stalled")],
}


@pytest.mark.parametrize(("message", "log"), TAMPERED.items(), ids=TAMPERED.keys())
def test_tampered_logs_are_rejected_for_the_right_reason(message, log):
    with pytest.raises(AuditError, match=message):
        audit(JOBS, 2, log)


def test_nearest_rank():
    values = list(range(1, 101))
    assert nearest_rank(values, 95) == 95
    assert nearest_rank(values, 99) == 99
    assert nearest_rank([3, 1, 2], 95) == 3
    assert nearest_rank([7], 95) == 7


def test_the_audit_enforces_the_configured_horizon():
    cut = simulate(JOBS, 2, Fifo(), horizon=8)
    assert audit(JOBS, 2, cut, horizon=8).outcome == "horizon"
    for log, horizon, message in (
        (cut, None, "no horizon was set"),  # a cut run passed off as a full one
        (cut, 9, "ended at t=8, not at the horizon"),
        (LOG, 8, "after the horizon"),
        ([*LOG[:8], Event(11, "horizon")], 11, "completion missing"),
    ):
        with pytest.raises(AuditError, match=message):
            audit(JOBS, 2, log, horizon)
