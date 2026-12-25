"""Nodes, placement and fragmentation: schedules worked out by hand, and their audit."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from helpers import starts, workload
from pydantic import ValidationError

from orgsim.cli import main
from orgsim.engine import Event, PolicyError, simulate
from orgsim.evaluation import AuditError, audit, compute_metrics
from orgsim.experiment import ExperimentConfig, execute, load_config, load_workloads
from orgsim.placement import PLACEMENTS, node_limit, place
from orgsim.policies import POLICIES, Fifo
from orgsim.workload import SyntheticSpec, Workload, generate

ROOT = Path(__file__).parent.parent


def run(jobs: Workload, nodes, policy="fifo", placement="first_fit"):
    events = simulate(jobs, nodes, POLICIES[policy](), placement=placement)
    return events, compute_metrics(audit(jobs, nodes, events))


def gpus_of(events: list[Event]) -> dict[int, tuple[int, ...]]:
    return {e.job_id: e.gpu_ids for e in events if e.kind == "started"}


# --- Placement rules ---


@pytest.mark.parametrize(
    ("rule", "one_node", "spread"),
    [
        ("first_fit", {1: 2}, {0: 1, 1: 3, 2: 1}),
        ("best_fit", {2: 2}, {0: 1, 2: 2, 1: 2}),
        ("worst_fit", {3: 2}, {3: 4, 1: 1}),
    ],
)
def test_rules_differ_only_in_node_order(rule, one_node, spread):
    assert place(2, 1, [1, 3, 2, 4], rule) == one_node
    assert place(2, 4, [1, 3, 2, 4], rule) == one_node  # kept together when possible
    free = [1, 3, 2, 4] if rule == "worst_fit" else [1, 3, 2, 0]
    assert place(5, 4, free, rule) == spread
    assert place(5, 1, free, rule) is None


@pytest.mark.parametrize(
    ("rule", "remainder"), [("first_fit", 0), ("best_fit", 2), ("worst_fit", 4)]
)
def test_a_node_limit_takes_the_freest_nodes_and_the_rule_places_the_remainder(rule, remainder):
    """12 GPUs on at most two 8-GPU nodes: all of node 1, then 4 more somewhere."""
    assert place(12, 2, [5, 8, 4, 1, 8], rule) == {1: 8, remainder: 4}
    assert place(16, 2, [5, 8, 4, 1, 8], rule) == {1: 8, 4: 8}
    assert place(16, 2, [7, 8, 7, 7, 7], rule) is None  # 36 are free, but only 15 on two nodes


def test_a_colocated_job_may_use_only_as_many_nodes_as_it_must():
    assert [node_limit(gpus, True, (8,) * 4) for gpus in (1, 8, 9, 16, 32)] == [1, 1, 2, 2, 4]
    assert node_limit(5, True, (2, 4, 1)) == 2
    assert node_limit(1, False, (8,) * 4) == 4


def test_ties_go_to_the_lowest_numbered_node():
    assert {rule: place(2, 1, [0, 4, 4], rule) for rule in PLACEMENTS} == {
        rule: {1: 2} for rule in PLACEMENTS
    }


# --- Hand-worked schedules ---


def test_colocated_job_waits_although_enough_gpus_are_free():
    """Jobs 0 and 1 leave 1 GPU free on each node. Job 2 needs 2 together, so it waits to 10."""
    rows = ((0, 1, 10), (0, 1, 20), (1, 2, 5))
    colocated, m = run(workload(*rows, colocated=True), (2, 2), placement="worst_fit")
    assert gpus_of(colocated) == {0: (0,), 1: (2,), 2: (0, 1)}
    assert starts(colocated)[2] == 10
    assert m.fragmentation_share == (10 - 1) / 20
    # The same job may span nodes if it is not colocated, and then nothing is fragmented.
    flexible, m = run(workload(*rows), (2, 2), placement="worst_fit")
    assert gpus_of(flexible)[2] == (1, 3)
    assert starts(flexible)[2] == 1
    assert m.fragmentation_share == 0


def test_a_colocated_job_wider_than_a_node_waits_for_whole_nodes():
    """Job 2 needs two whole nodes. Four GPUs are free from the start, but on three nodes."""
    rows = ((0, 1, 10), (0, 1, 20), (1, 4, 5))
    events, m = run(workload(*rows, colocated=True), (2, 2, 2), placement="worst_fit")
    assert gpus_of(events) == {0: (0,), 1: (2,), 2: (0, 1, 4, 5)}
    assert starts(events)[2] == 10
    assert m.fragmentation_share == (10 - 1) / 20
    assert starts(run(workload(*rows), (2, 2, 2), placement="worst_fit")[0])[2] == 1


def test_a_shortage_of_gpus_is_not_counted_as_fragmentation():
    """Job 2 needs 2 GPUs and only 1 is free anywhere, so node boundaries are not to blame."""
    jobs = workload((0, 2, 10), (0, 1, 10), (0, 2, 5), colocated=True)
    events, m = run(jobs, (2, 2))
    assert starts(events)[2] == 10
    assert m.fragmentation_share == 0


FRAGMENTATION = {
    # start times, GPUs of jobs 2 and 3, mean JCT, share of the 25 s run spent fragmented
    "first_fit": ({0: 0, 1: 0, 2: 1, 3: 5, 4: 21}, (4, 5), (1, 2), 83 / 5, 15 / 25),
    "best_fit": ({0: 0, 1: 0, 2: 1, 3: 5, 4: 6}, (4, 5), (6, 7), 68 / 5, 0),
    "worst_fit": ({0: 0, 1: 0, 2: 1, 3: 5, 4: 21}, (1, 2), (4, 5), 83 / 5, 15 / 25),
}


@pytest.mark.parametrize("rule", FRAGMENTATION)
def test_placement_alone_changes_the_schedule(rule):
    """The walkthrough in docs/SIMULATION.md."""
    config = load_config(ROOT / "configs" / "fragmentation.yaml")
    (jobs,) = load_workloads(config, ROOT / "configs").values()
    events, m = run(jobs, config.cluster, placement=rule)
    expected_starts, job2, job3, mean_jct, fragmented = FRAGMENTATION[rule]
    assert starts(events) == expected_starts
    assert (gpus_of(events)[2], gpus_of(events)[3]) == (job2, job3)
    assert m.mean_jct == pytest.approx(mean_jct)
    assert m.makespan == 25
    assert m.fragmentation_share == pytest.approx(fragmented)


def test_easy_reserves_a_node_not_just_a_number_of_gpus():
    """Job 2 is blocked until job 0 frees node 0 at 10. One GPU is spare then, but on node 1.

    First-fit would put job 3 on node 0 and delay job 2 to 52, so EASY must hold it back.
    Counting GPUs without nodes would miss this. Best-fit puts job 3 on node 1 at once.
    """
    jobs = workload((0, 2, 10), (0, 3, 100), (1, 4, 5), (2, 1, 50), colocated=True)
    assert starts(run(jobs, (4, 4), "easy_backfill", "first_fit")[0]) == {0: 0, 1: 0, 2: 10, 3: 10}
    assert starts(run(jobs, (4, 4), "easy_backfill", "best_fit")[0]) == {0: 0, 1: 0, 2: 10, 3: 2}
    assert starts(run(jobs, (4, 4), "sjf_skip", "first_fit")[0])[2] == 52


def test_nodes_may_have_different_sizes():
    events, _ = run(workload((0, 1, 9), (0, 4, 9), (0, 2, 9), colocated=True), (2, 4, 1))
    assert gpus_of(events) == {0: (0,), 1: (2, 3, 4, 5), 2: (0, 1)}
    assert starts(events)[2] == 9


# --- Invalid input ---


@pytest.mark.parametrize("colocated", [False, True])
def test_a_job_larger_than_the_cluster_is_rejected_not_dropped(colocated):
    assert starts(run(workload((0, 4, 1), colocated=colocated), (2, 2))[0]) == {0: 0}
    with pytest.raises(ValueError, match="more than the cluster has"):
        simulate(workload((0, 5, 1), colocated=colocated), (2, 2), Fifo())


@pytest.mark.parametrize("nodes", [0, (), (4, 0), (-1,)])
def test_invalid_clusters_are_rejected(nodes):
    with pytest.raises(ValueError, match="at least one node"):
        simulate(workload(), nodes, Fifo())


def test_unknown_placement_is_rejected():
    with pytest.raises(ValueError, match="unknown placement"):
        simulate(workload(), 1, Fifo(), placement="magic")


def test_the_engine_rejects_a_start_that_fits_the_cluster_but_no_node():
    class StartAll(Fifo):
        def schedule(self, state):
            return [job.job_id for job in state.pending]

    jobs = workload((0, 1, 9), (0, 1, 9), (0, 2, 9), colocated=True)
    with pytest.raises(
        PolicyError, match=r"needs 2 GPUs on at most 1 node.*; free by node: \[1, 1\]"
    ):
        simulate(jobs, (2, 2), StartAll(), placement="worst_fit")


CONFIG = {
    "name": "t",
    "nodes": [4, 4],
    "policies": ["fifo", "easy_backfill"],
    "placements": ["first_fit", "best_fit"],
    "workload_file": "x.json",
}


@pytest.mark.parametrize(
    "change",
    [
        {"gpus": 8},
        {"nodes": None},
        {"nodes": []},
        {"nodes": [4, 0]},
        {"placements": []},
        {"placements": ["magic"]},
        {"placements": ["best_fit", "best_fit"]},
    ],
    ids=str,
)
def test_invalid_node_configs_are_rejected(change):
    assert ExperimentConfig.model_validate(CONFIG).cluster == (4, 4)
    with pytest.raises(ValidationError):
        ExperimentConfig.model_validate(CONFIG | change)


# --- Audit ---


def test_the_audit_rejects_a_colocated_job_split_across_nodes():
    jobs = workload((0, 2, 5), colocated=True)
    log = simulate(jobs, (2, 2), Fifo())
    split = [replace(e, gpu_ids=(1, 2)) if e.gpu_ids else e for e in log]
    with pytest.raises(AuditError, match="colocated job is split across nodes"):
        audit(jobs, (2, 2), split)
    audit(jobs, 4, split)  # the same GPUs are fine if they share a node
    audit(workload((0, 2, 5)), (2, 2), split)  # or if the job may span nodes
    wide = workload((0, 3, 5), colocated=True)  # needs two of three nodes, not all of them
    log = simulate(wide, (2, 2, 2), Fifo())
    audit(wide, (2, 2, 2), log)
    split = [replace(e, gpu_ids=(0, 2, 4)) if e.gpu_ids else e for e in log]
    with pytest.raises(AuditError, match="colocated job is split across nodes"):
        audit(wide, (2, 2, 2), split)


# --- Synthetic colocation ---

SPEC = {
    "jobs": 300,
    "mean_interarrival": 60,
    "runtime_median": 200,
    "runtime_sigma": 1.0,
    "runtime_max": 5000,
    "gpu_weights": {1: 0.5, 2: 0.3, 4: 0.2},
    "estimate_factor": (1.0, 2.0),
}


def test_raising_the_colocated_fraction_only_adds_colocated_jobs():
    none, some, every = (
        generate(SyntheticSpec(**SPEC, colocated_fraction=f), 1).jobs for f in (0, 0.5, 1)
    )
    for a, b, c in zip(none, some, every, strict=True):
        assert not a.colocated and b.colocated <= c.colocated == (c.gpus > 1)
        assert (
            a
            == b.model_copy(update={"colocated": False})
            == c.model_copy(update={"colocated": False})
        )
    assert 0 < sum(job.colocated for job in some) < sum(job.colocated for job in every)


def test_fragmentation_costs_time_on_the_shipped_config():
    """nodes.yaml is example.yaml split into two nodes, so the difference is node boundaries."""
    split = load_config(ROOT / "configs" / "nodes.yaml")
    pooled = load_config(ROOT / "configs" / "example.yaml")
    assert sum(split.cluster) == sum(pooled.cluster)
    assert split.seeds == pooled.seeds
    assert split.synthetic.model_copy(update={"colocated_fraction": 0.0}) == pooled.synthetic
    workloads = load_workloads(split, ROOT)
    policies = ("easy_backfill", "sjf_skip")

    def mean_jct(cluster, placement):
        runs = execute(workloads, cluster, [(policy, placement) for policy in policies])
        fragmented = {run.metrics.fragmentation_share > 0 for run in runs}
        assert fragmented == {len(cluster) > 1}
        return [
            sum(r.metrics.mean_jct for r in runs if r.policy == policy) / len(workloads)
            for policy in policies
        ]

    # Values quoted in docs/EXPERIMENTS.md. How much it costs depends on the scheduling policy.
    assert mean_jct(pooled.cluster, "first_fit") == pytest.approx([2567.8, 1795.2], abs=0.05)
    assert mean_jct(split.cluster, "first_fit") == pytest.approx([2637.2, 2229.0], abs=0.05)
    assert mean_jct(split.cluster, "worst_fit") == pytest.approx([2680.3, 2647.6], abs=0.05)


# --- Saved results ---


@pytest.fixture
def saved(tmp_path):
    config = ROOT / "configs" / "fragmentation.yaml"
    assert main(["compare", "--config", str(config), "--out", str(tmp_path / "a")]) == 0
    return tmp_path / "a"


def test_node_results_save_and_verify(saved, capsys):
    assert main(["verify", str(saved)]) == 0
    assert "3 run(s) verified" in capsys.readouterr().out


@pytest.mark.parametrize("nodes", [[8], [2, 6], [4, 4, 4]], ids=str)
def test_verify_rejects_a_changed_cluster_layout(saved, nodes, capsys):
    for name in ("manifest.json", "results.json"):
        data = json.loads((saved / name).read_text())
        data.get("config", data.get("cluster"))["nodes"] = nodes
        (saved / name).write_text(json.dumps(data))
    assert main(["verify", str(saved)]) == 1
    assert "error:" in capsys.readouterr().err


def test_a_viewer_can_rebuild_every_moment_from_the_saved_files_alone(saved):
    """docs/VISUALIZATION.md: which job is on which GPU of which node, and who is waiting."""
    layout = json.loads((saved / "results.json").read_text())["cluster"]["nodes"]
    jobs = json.loads((saved / "workloads" / "fragmentation.json").read_text())["jobs"]
    log = (saved / "events" / "fragmentation" / "fifo" / "first_fit.jsonl").read_text()

    def frame(time):
        gpus, waiting = [None] * sum(layout), []
        for event in map(json.loads, log.splitlines()):
            if event["time"] > time:
                break
            for gpu in event["gpu_ids"]:
                gpus[gpu] = event["job_id"] if event["kind"] == "started" else None
            if event["kind"] == "submitted":
                waiting.append(event["job_id"])
            elif event["kind"] == "started":
                waiting.remove(event["job_id"])
        return [[gpus.pop(0) for _ in range(size)] for size in layout], waiting

    assert frame(3) == ([[0, 1, 1, 1], [2, 2, None, None]], [])
    assert frame(6) == ([[0, 3, 3, None], [2, 2, None, None]], [4])  # 3 free, 3 needed, blocked
    assert jobs[4]["gpus"] == 3 and jobs[4]["colocated"]
    assert frame(21) == ([[None, 3, 3, None], [4, 4, 4, None]], [])
