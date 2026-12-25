"""The Helios converter, on hand-made rows. No trace data is needed or included."""

import json
import zipfile
from pathlib import Path

import pytest

from orgsim import helios
from orgsim.helios import Row, build_workload, predict_runtimes, read_rows, why_excluded

HEADER = (
    "job_id,user,vc,gpu_num,cpu_num,node_num,state,submit_time,start_time,end_time,duration,queue"
)

DAY = "2020-01-01 "


def csv_row(job, gpus, submit, start, end, state="COMPLETED", vc="v"):
    return f"{job},a,{vc},{gpus},1,1,{state},{submit},{start},{end},0,0"


def row(submit, start, end, gpus=1, user="u", vc="v"):
    return Row(submit, start, end, gpus, 1, user, vc)


def test_rows_are_gpu_jobs_in_submission_order_and_cpu_jobs_are_counted():
    rows, cpu_only = read_rows(
        [
            HEADER,
            csv_row(1, 8, DAY + "00:01:00", DAY + "00:02:00", DAY + "00:03:00"),
            csv_row(2, 0, DAY + "00:00:00", DAY + "00:00:00", DAY + "00:00:10"),
            csv_row(3, 1, DAY + "00:00:05", DAY + "00:00:05", DAY + "00:00:05", "FAILED"),
        ]
    )
    assert [(r.submit, r.start, r.end, r.gpus) for r in rows] == [(5, 5, 5, 1), (60, 120, 180, 8)]
    assert rows[0].runtime == 1  # a job of zero seconds still occupies its GPUs once
    assert cpu_only == 1


def test_rows_with_impossible_times_are_refused():
    with pytest.raises(ValueError, match="out of order"):
        read_rows(
            [
                HEADER,
                csv_row(1, 1, DAY + "00:01:00", DAY + "00:00:00", DAY + "00:03:00"),
            ]
        )


def test_predictions_use_only_jobs_that_had_finished():
    rows = [
        row(0, 0, 100),  # nothing known: the default
        row(50, 50, 60),  # the first is still running: the default
        row(60, 60, 1000),  # the second has just finished: 10
        row(100, 100, 110),  # both have finished: (10 + 100) / 2
        row(200, 200, 210, gpus=8),  # no 8-GPU job yet: the user's last two, 100 and 10
        row(200, 200, 210, user="w"),  # a new user: the last two in the VC
        row(200, 200, 210, user="x", vc="other"),
    ]
    default = helios.DEFAULT_ESTIMATE
    assert predict_runtimes(rows) == [default, default, 10, 55, 55, 55, default]


def test_predictions_do_not_change_with_the_future():
    rows = [row(0, 0, 10), row(20, 20, 500), row(30, 30, 40), row(45, 45, 46)]
    changed = [*rows[:3], row(45, 60, 9999)]
    changed[1] = row(20, 20, 7000)  # still running at 45 either way
    assert predict_runtimes(rows) == predict_runtimes(changed)


def test_a_window_starts_with_the_jobs_that_were_running_or_queued():
    jobs = [
        (row(0, 0, 90), 90),  # ended before the window
        (row(10, 20, 130, gpus=2), 60),  # running: 30 s left, estimated 60 - 80 < 1
        (row(15, 40, 300, gpus=8), 500),  # running: 200 s left, estimated 440
        (row(50, 110, 120), 7),  # queued
        (row(100, 100, 105), 5),  # arrives exactly at the start
        (row(150, 150, 170, gpus=4), 9),
        (row(200, 200, 210), 1),  # arrives after the window
    ]
    built = build_workload(jobs, begin=100, end=200)
    assert [(j.submit_time, j.gpus, j.runtime, j.estimate) for j in built.jobs] == [
        (0, 8, 200, 440),
        (0, 2, 30, 1),
        (1, 1, 10, 7),
        (1, 1, 5, 5),
        (51, 4, 20, 9),
    ]
    assert [j.colocated for j in built.jobs] == [True, True, False, False, True]
    assert [j.job_id for j in built.jobs] == [0, 1, 2, 3, 4]


def test_exclusion_reasons():
    enough = [row(0, 0, 100)] * helios.MIN_JOBS
    assert why_excluded(enough, {8, 16}, 1000) == "capacity changed"
    assert why_excluded(enough, {0}, 1000) == "no capacity recorded"
    assert why_excluded(enough[1:], {8}, 1000) == "under 500 jobs"
    assert (
        why_excluded([*enough, row(0, 0, 1, gpus=16)], {8}, 1000) == "a job is larger than the VC"
    )
    assert why_excluded(enough, {16}, 10_000) == "load under 0.5"  # 50,000 of 160,000
    assert why_excluded(enough, {8}, 10_000) is None  # 50,000 of 80,000


def test_every_gpu_job_is_used_or_counted(tmp_path, monkeypatch):
    lines = [HEADER]
    for i in range(500):
        day = f"2020-07-{1 + i % 20:02} "
        lines.append(csv_row(i, 8, day + "00:00:00", day + "00:00:00", day + "01:00:00", vc="vcA"))
    early, one = "2020-03-20 ", "2020-07-02 "
    lines.append(csv_row("x", 1, one + "00:00:00", one + "00:00:00", one + "01:00:00", vc="vcB"))
    lines.append(csv_row("y", 1, early + "00:00:00", early + "00:00:00", early + "01:00:00"))
    capacity = ["date,total,vcA,vcB"] + [f"2020-07-{d:02},16,8,8" for d in range(1, 32)]
    source = tmp_path / "data.zip"
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("data/Venus/cluster_log.csv", "\n".join(lines))
        archive.writestr("data/Venus/cluster_gpu_number.csv", "\n".join(capacity))
    monkeypatch.setattr(helios, "SPLIT", {("Venus", 7): "validation"})
    with pytest.raises(ValueError, match="not the pinned Helios archive"):
        helios.convert(source, tmp_path / "out")
    monkeypatch.setattr(helios, "SHA256", helios.hashlib.sha256(source.read_bytes()).hexdigest())
    result = helios.convert(source, tmp_path / "out")

    (used,) = result["workloads"]
    assert (used["name"], used["jobs"], used["nodes"]) == ("venus-vcA-07", 500, 1)
    excluded = result["excluded"]["validation"]
    assert excluded == {"jobs": 1, "under 500 jobs": 1}
    (cluster,) = result["clusters"]
    assert cluster["gpu_jobs"] == used["submitted"] + excluded["jobs"] + cluster["before_april"]

    manifest = tmp_path / "split.json"
    manifest.write_text(json.dumps(result), "utf-8")
    loaded = helios.load_split("validation", tmp_path / "out", manifest)
    workload, nodes = loaded["venus-vcA-07"]
    assert len(workload.jobs) == 500 and nodes == (8,)
    path = tmp_path / "out/validation/venus-vcA-07.json"
    path.write_text(path.read_text("utf-8").replace('"runtime":3600', '"runtime":3601', 1), "utf-8")
    with pytest.raises(ValueError, match="does not match the frozen split"):
        helios.load_split("validation", tmp_path / "out", manifest)


def test_the_committed_split_is_complete_and_keeps_periods_apart():
    root = Path(__file__).parents[1]
    manifest = json.loads((root / "configs/helios_split.json").read_text("utf-8"))
    assert manifest["sha256"] == helios.SHA256
    for cluster in manifest["clusters"]:
        assert set(cluster) == {"cluster", "cpu_only_jobs", "gpu_jobs", "before_april"}
    used = manifest["workloads"]
    assert len({w["name"] for w in used}) == len(used)
    for workload in used:
        cluster, _, month = workload["name"].split("-")
        assert workload["split"] == helios.SPLIT[cluster.title(), int(month)]
    total = sum(w["submitted"] for w in used) + sum(
        s["jobs"] for s in manifest["excluded"].values()
    )
    assert total == sum(c["gpu_jobs"] - c["before_april"] for c in manifest["clusters"])
