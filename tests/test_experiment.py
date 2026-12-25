"""Config validation, reproducibility, saved artifacts and the command line."""

import json
import random
import shutil
from pathlib import Path

import pytest
from helpers import workload
from pydantic import ValidationError

from orgsim.cli import main
from orgsim.experiment import (
    ExperimentConfig,
    compare,
    execute,
    load_config,
    load_workloads,
    verify,
)
from orgsim.workload import SyntheticSpec, generate

CONFIGS = Path(__file__).parent.parent / "configs"
SPEC = {
    "jobs": 200,
    "mean_interarrival": 50,
    "runtime_median": 100,
    "runtime_sigma": 1.0,
    "runtime_max": 5000,
    "gpu_weights": {1: 0.7, 4: 0.3},
    "estimate_factor": (0.5, 2.0),
}
CONFIG = {
    "name": "t",
    "gpus": 4,
    "policies": ["fifo", "easy_backfill"],
    "synthetic": SPEC,
    "seeds": [1, 2],
}


def test_generation_is_reproducible_and_seed_dependent():
    spec = SyntheticSpec(**SPEC)
    assert generate(spec, 1) == generate(spec, 1)
    assert generate(spec, 1).sha256 != generate(spec, 2).sha256


def test_generated_values_are_pinned():
    """Fails if a Python version, platform or refactor changes the generator's output."""
    first = generate(SyntheticSpec(**SPEC), 1).jobs[:3]
    rows = [(j.submit_time, j.gpus, j.runtime, j.estimate) for j in first]
    assert rows == [(33, 1, 469, 569), (34, 1, 58, 51), (79, 1, 236, 355)]


def test_changing_the_estimate_model_changes_only_estimates():
    noisy = generate(SyntheticSpec(**SPEC), 1)
    exact = generate(SyntheticSpec(**(SPEC | {"estimate_factor": (1, 1)})), 1)
    assert exact.estimates_are_exact and not noisy.estimates_are_exact
    for a, b in zip(noisy.jobs, exact.jobs, strict=True):
        assert a.model_dump(exclude={"estimate"}) == b.model_dump(exclude={"estimate"})


@pytest.mark.parametrize(
    "change",
    [
        {"policies": ["magic"]},
        {"policies": []},
        {"policies": ["fifo", "fifo"]},
        {"gpus": 0},
        {"seeds": []},
        {"seeds": [1, 1]},
        {"workload_file": "x.json"},
        {"synthetic": None},
        {"horizon": -1},
        {"name": "../escape"},
        {"typo": 1},
        {"synthetic": SPEC | {"estimate_factor": (2.0, 1.0)}},
        {"synthetic": SPEC | {"gpu_weights": {}}},
        {"synthetic": SPEC | {"mean_interarrival": 0}},
    ],
    ids=str,
)
def test_invalid_configs_are_rejected(change):
    ExperimentConfig.model_validate(CONFIG)
    with pytest.raises(ValidationError):
        ExperimentConfig.model_validate(CONFIG | change)


@pytest.mark.parametrize("path", sorted(CONFIGS.glob("*.yaml")), ids=lambda p: p.stem)
def test_shipped_configs_load(path):
    assert load_workloads(load_config(path), path.parent)


@pytest.fixture
def config_file(tmp_path):
    path = tmp_path / "t.yaml"
    path.write_text(json.dumps(CONFIG | {"synthetic": SPEC}))  # JSON is valid YAML
    return path


def first_fit(*policies: str) -> tuple[tuple[str, str], ...]:
    return tuple((policy, "first_fit") for policy in policies)


def files(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_compare_artifacts_are_reproducible_and_verifiable(config_file, tmp_path, capsys):
    a, b = tmp_path / "a", tmp_path / "b"
    for out in (a, b):
        assert main(["compare", "--config", str(config_file), "--out", str(out)]) == 0
    first, second = files(a), files(b)
    first.pop("manifest.json"), second.pop("manifest.json")
    assert first == second
    assert set(first) == {
        "results.json",
        *(f"workloads/seed-{s}.json" for s in (1, 2)),
        *(f"events/seed-{s}/{p}/first_fit.jsonl" for s in (1, 2) for p in CONFIG["policies"]),
    }
    assert main(["verify", str(a)]) == 0
    assert "4 run(s) verified" in capsys.readouterr().out


# --- Verification of saved results ---


@pytest.fixture(scope="module")
def saved(tmp_path_factory):
    """One saved experiment. Copy it before changing it."""
    root = tmp_path_factory.mktemp("saved")
    (root / "t.yaml").write_text(json.dumps(CONFIG))
    assert main(["compare", "--config", str(root / "t.yaml"), "--out", str(root / "a")]) == 0
    return root / "a"


def runs_of(results, *keys):
    return [r for r in results["runs"] if (r["workload"], r["policy"]) in keys]


def drop_a_run(results):
    results["runs"].remove(*runs_of(results, ("seed-2", "fifo")))


def drop_a_workload(results):
    del results["workloads"]["seed-2"]
    results["runs"] = [r for r in results["runs"] if r["workload"] != "seed-2"]


def set_paired(field, value):
    return lambda r: r["comparison"]["paired_mean_jct_change"][0].update({field: value})


TAMPERED_RESULTS = {
    "the reviewer's 999% statistic": (set_paired("mean_percent", 999), "mean_percent is 999"),
    "interval": (set_paired("ci95_low", -99.0), "ci95_low"),
    "sample size": (set_paired("workloads", 200), "workloads is 200"),
    "comparison removed": (lambda r: r.pop("comparison"), "comparison"),
    "eligibility": (lambda r: r["comparison"].update(reason="none"), "reason"),
    "the reviewer's missing run": (drop_a_run, r"1 missing run\(s\).*seed-2.*fifo"),
    "every run missing": (lambda r: r["runs"].clear(), "4 missing"),
    "duplicate run": (lambda r: r["runs"].append(r["runs"][0]), "1 duplicate"),
    "unexpected run": (
        lambda r: r["runs"].append(r["runs"][0] | {"policy": "sjf_skip"}),
        "1 unexpected",
    ),
    "missing workload": (drop_a_workload, "seed-2"),
    "metric": (lambda r: r["runs"][0]["metrics"].update(mean_jct=1.0), "mean_jct is 1.0"),
    "oracle label": (lambda r: r["runs"][0].update(oracle=True), "oracle is True"),
    "exact-estimate label": (
        lambda r: r["workloads"]["seed-1"].update(estimates_are_exact=True),
        "estimates_are_exact",
    ),
    "hash": (lambda r: r["workloads"]["seed-1"].update(sha256="0"), "sha256"),
    "extra field": (lambda r: r.update(note="hi"), "note"),
    "schema": (lambda r: r.update(schema_version=1), "schema version 1"),
}


def tamper(source: Path, target: Path, name: str, change) -> Path:
    shutil.copytree(source, target)
    data = json.loads((target / name).read_text())
    change(data)
    (target / name).write_text(json.dumps(data))
    return target


@pytest.mark.parametrize(("change", "message"), TAMPERED_RESULTS.values(), ids=TAMPERED_RESULTS)
def test_verify_rejects_edited_results(saved, tmp_path, change, message):
    with pytest.raises(ValueError, match=message):
        verify(tamper(saved, tmp_path / "x", "results.json", change))


TAMPERED_MANIFESTS = {
    "schema": (lambda m: m.update(schema_version=1), "schema version 1"),
    "no config": (lambda m: m.pop("config"), "ExperimentConfig"),
    "extra seed": (lambda m: m["config"].update(seeds=[1, 2, 3]), "seed-3"),
    "fewer seeds": (lambda m: m["config"].update(seeds=[1]), "seed-2"),
    "extra policy": (lambda m: m["config"]["policies"].append("sjf_skip"), "sjf_skip"),
    "generator setting": (
        lambda m: m["config"]["synthetic"].update(runtime_median=101),
        "seed-1 is not what the config generates",
    ),
    "fewer GPUs": (lambda m: m["config"].update(gpus=3), "nonexistent GPU|more than"),
    "horizon": (lambda m: m["config"].update(horizon=50), "after the horizon"),
}


@pytest.mark.parametrize(("change", "message"), TAMPERED_MANIFESTS.values(), ids=TAMPERED_MANIFESTS)
def test_verify_rejects_a_config_that_does_not_match(saved, tmp_path, change, message):
    with pytest.raises(ValueError, match=message):
        verify(tamper(saved, tmp_path / "x", "manifest.json", change))


def test_verify_rejects_an_edited_workload_even_with_a_matching_hash(saved, tmp_path):
    out = tamper(
        saved, tmp_path / "x", "workloads/seed-1.json", lambda w: w["jobs"][0].update(estimate=1)
    )
    with pytest.raises(ValueError, match="seed-1 is not what the config generates"):
        verify(out)


def test_verify_checks_that_artifact_files_are_complete(saved, tmp_path):
    missing = shutil.copytree(saved, tmp_path / "missing")
    (missing / "events/seed-1/fifo/first_fit.jsonl").unlink()
    with pytest.raises(ValueError, match=r"missing file events/seed-1/fifo/first_fit\.jsonl"):
        verify(missing)
    extra = shutil.copytree(saved, tmp_path / "extra")
    (extra / "events/seed-1/sjf_skip").mkdir()
    shutil.copy(
        extra / "events/seed-1/fifo/first_fit.jsonl",
        extra / "events/seed-1/sjf_skip/first_fit.jsonl",
    )
    with pytest.raises(
        ValueError, match=r"unexpected file events/seed-1/sjf_skip/first_fit\.jsonl"
    ):
        verify(extra)


@pytest.mark.parametrize("line", ['{"time": 1}', '{"time": "1", "kind": "submitted"}', "not json"])
def test_verify_reports_malformed_events_cleanly(saved, tmp_path, line, capsys):
    out = shutil.copytree(saved, tmp_path / "x")
    (out / "events/seed-1/fifo/first_fit.jsonl").write_text(line)
    assert main(["verify", str(out)]) == 1
    assert "error:" in capsys.readouterr().err


def test_verify_accepts_runs_listed_in_another_order(saved, tmp_path):
    """Order carries no information, because every run names its workload and policy."""
    assert verify(tamper(saved, tmp_path / "x", "results.json", lambda r: r["runs"].reverse())) == 4


def test_single_run_and_workload_file_results_verify(tmp_path, config_file):
    for i, args in enumerate(
        (
            ["run", "--config", str(config_file), "--policy", "easy_backfill"],
            ["compare", "--config", str(CONFIGS / "handworked.yaml")],
        )
    ):
        assert main([*args, "--out", str(tmp_path / str(i))]) == 0
        assert main(["verify", str(tmp_path / str(i))]) == 0


# --- Paired comparison ---


@pytest.fixture(scope="module")
def grid():
    spec = SyntheticSpec(**(SPEC | {"jobs": 60}))
    policies = first_fit("fifo", "easy_backfill", "sjf_skip")
    workloads = {f"seed-{seed}": generate(spec, seed) for seed in range(12)}
    return execute(workloads, 4, policies, None), workloads, policies


def test_paired_change_is_computed_per_workload():
    # FIFO mean JCTs: (4+6)/2 = 5 and (8+10)/2 = 9. SJF: (2+6)/2 = 4 and (2+10)/2 = 6.
    workloads = {"a": workload((0, 1, 4), (0, 1, 2)), "b": workload((0, 1, 8), (0, 1, 2))}
    policies = first_fit("fifo", "sjf_estimate")
    (change,) = compare(
        execute(workloads, 1, policies, None), workloads, policies
    ).paired_mean_jct_change
    assert change.mean_percent == pytest.approx((-20 - 100 / 3) / 2)
    assert (change.ci95_low, change.ci95_high) == pytest.approx((-100 / 3, -20))


def test_comparison_does_not_depend_on_input_order(grid):
    """Regression: pairing by list position turned -53.77% into -50.05%."""
    runs, workloads, policies = grid
    expected = compare(runs, workloads, policies)
    assert len(expected.paired_mean_jct_change) == 2
    one_policy_reversed = [r for r in runs if r.policy != "sjf_skip"]
    one_policy_reversed += [r for r in reversed(runs) if r.policy == "sjf_skip"]
    shuffled = random.Random(0).sample(runs, len(runs))
    for reordered in (one_policy_reversed, shuffled):
        assert compare(reordered, workloads, policies) == expected
        assert compare(reordered, list(workloads)[::-1], policies) == expected


def test_incomplete_or_ambiguous_pairs_are_rejected(grid):
    runs, workloads, policies = grid
    for bad, message in (
        (runs[1:], "1 missing"),
        ([*runs, runs[0]], "1 duplicate"),
        ([*runs[1:], runs[1]], "1 duplicate"),  # the right number of runs, but wrong
    ):
        with pytest.raises(ValueError, match=message):
            compare(bad, workloads, policies)
    with pytest.raises(ValueError, match="unexpected"):
        compare(runs, workloads, policies[:2])


# --- Which results may be compared ---

# A 10 s job, then two short ones. FIFO runs them at 0, 10, 12; a last job arrives at 100.
CUT = workload((0, 1, 10), (1, 1, 2), (2, 1, 1), (100, 1, 5))


@pytest.mark.parametrize(
    ("horizon", "unfinished", "not_submitted"),
    [(5, 3, 1), (50, 0, 1), (102, 1, 0)],
    ids=["work unfinished", "arrived work done, more to come", "last job running"],
)
def test_runs_cut_by_a_horizon_are_not_comparable_on_jct(horizon, unfinished, not_submitted):
    workloads = {"a": CUT, "b": CUT}
    runs = execute(workloads, 1, first_fit("fifo", "sjf_skip"), horizon)
    for run in runs:
        m = run.metrics
        assert (m.outcome, m.jobs_unfinished, m.jobs_not_submitted) == (
            "horizon",
            unfinished,
            not_submitted,
        )
        assert m.mean_jct is None and m.makespan is None and m.max_wait is None
        assert m.mean_jct_lower_bound is not None
    result = compare(runs, workloads, first_fit("fifo", "sjf_skip"))
    assert not result.mean_jct_comparable
    assert "4 of 4 runs did not drain" in result.reason
    assert result.paired_mean_jct_change == ()


def test_one_cut_run_makes_the_whole_comparison_ineligible():
    """Dropping only the workloads that did not drain would select the easy ones."""
    workloads = {"short": workload((0, 1, 5)), "long": workload((0, 1, 500))}
    result = compare(
        execute(workloads, 1, first_fit("fifo", "sjf_skip"), 100),
        workloads,
        first_fit("fifo", "sjf_skip"),
    )
    assert not result.mean_jct_comparable
    assert "2 of 4 runs did not drain" in result.reason


def test_a_horizon_that_every_run_beats_changes_nothing(grid):
    _, workloads, policies = grid
    drained = compare(execute(workloads, 4, policies, None), workloads, policies)
    assert drained.mean_jct_comparable
    assert compare(execute(workloads, 4, policies, 10**9), workloads, policies) == drained


def test_one_workload_is_comparable_but_has_no_interval():
    result = compare(
        execute({"a": CUT}, 1, first_fit("fifo", "sjf_skip"), None),
        {"a": CUT},
        first_fit("fifo", "sjf_skip"),
    )
    assert result.mean_jct_comparable and not result.paired_mean_jct_change
    assert "at least 2 workloads" in result.reason


def test_lower_bound_is_the_common_measure_at_a_shared_horizon():
    """At one horizon every policy has seen the same arrivals, so the bound is comparable: it
    is the total time jobs spent in the system so far, per arrived job."""
    bounds = {
        run.policy: run.metrics.mean_jct_lower_bound
        for run in execute({"a": CUT}, 1, first_fit("fifo", "sjf_skip"), 12)
    }
    # FIFO: jobs 0 and 1 end at 10 and 12; job 2 is 10 s old. SJF: jobs 0 and 2 end at 10 and
    # 11; job 1 is 11 s old.
    assert bounds == {"fifo": (10 + 11 + 10) / 3, "sjf_skip": (10 + 9 + 11) / 3}


def test_cli_says_when_results_are_not_comparable(config_file, tmp_path, capsys):
    config_file.write_text(json.dumps(CONFIG | {"horizon": 3000}))
    out = tmp_path / "a"
    assert main(["compare", "--config", str(config_file), "--out", str(out)]) == 0
    text = capsys.readouterr().out
    assert "NOT COMPARABLE on mean JCT: 4 of 4 runs did not drain" in text
    assert "not arrived" in text and "Paired change" not in text
    assert main(["verify", str(out)]) == 0


def test_oracle_sjf_skip_result_is_reproducible():
    """The 1,769 s figure quoted in docs/EXPERIMENTS.md, from the shipped config."""
    config = load_config(CONFIGS / "example.yaml")
    assert "sjf_skip_oracle" in config.policies
    workloads = load_workloads(config, CONFIGS)
    policies = first_fit("sjf_skip", "sjf_skip_oracle")
    runs = execute(workloads, config.cluster, policies, None)
    means = [
        sum(r.metrics.mean_jct for r in runs if r.policy == policy) / len(workloads)
        for policy, _ in policies
    ]
    assert means == pytest.approx([1795.2, 1769.3], abs=0.05)


def test_existing_results_are_never_overwritten(config_file, tmp_path, capsys):
    out = tmp_path / "a"
    out.mkdir()
    (out / "keep.txt").write_text("mine")
    assert main(["run", "--config", str(config_file), "--out", str(out)]) == 1
    assert files(out) == {"keep.txt": b"mine"}
    assert "not empty" in capsys.readouterr().err


def test_run_prints_the_hand_worked_schedule(capsys):
    args = ["run", "--config", str(CONFIGS / "handworked.yaml"), "--policy", "easy_backfill"]
    assert main(args) == 0
    out = capsys.readouterr().out
    assert "11.8" in out
    assert ["2", "2", "1", "4", "8", "2", "6", "0"] in [line.split() for line in out.splitlines()]


def test_privileged_conditions_are_labelled(config_file, capsys):
    exact = CONFIG | {
        "synthetic": SPEC | {"estimate_factor": [1, 1]},
        "policies": ["fifo", "sjf_oracle"],
    }
    config_file.write_text(json.dumps(exact))
    assert main(["compare", "--config", str(config_file)]) == 0
    out = capsys.readouterr().out
    assert "sjf_oracle [ORACLE]" in out
    assert "estimates equal true runtimes" in out


def test_missing_config_is_a_clean_error(capsys):
    assert main(["run", "--config", "nope.yaml"]) == 1
    assert "error:" in capsys.readouterr().err
