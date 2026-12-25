"""The viewer's bundled examples are exactly what the simulator produces today."""

import json
import runpy
from pathlib import Path

VIEWER = Path(__file__).parents[1] / "viewer"
BUNDLED = VIEWER / "public" / "examples"


def files(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_bundled_examples_match_the_simulator(tmp_path):
    runpy.run_path(str(VIEWER / "build_examples.py"))["build"](tmp_path / "fresh")
    fresh, bundled = files(tmp_path / "fresh"), files(BUNDLED)
    assert fresh.keys() == bundled.keys()
    changed = [name for name in fresh if fresh[name] != bundled[name]]
    assert not changed, "run: uv run python viewer/build_examples.py"


def test_the_claims_in_the_fairness_example_hold():
    runs = json.loads((BUNDLED / "fairness" / "results.json").read_bytes())["runs"]
    easy, skip = (run["metrics"] for run in runs)
    assert skip["mean_jct"] < easy["mean_jct"]
    assert skip["max_wait"] > easy["max_wait"]
    assert skip["wait_by_gpus"][-1]["group"] == "8"
    assert skip["wait_by_gpus"][-1]["mean_wait"] > easy["wait_by_gpus"][-1]["mean_wait"]
    jobs = json.loads((BUNDLED / "fairness" / "workloads" / "seed-1.json").read_bytes())["jobs"]
    log = (BUNDLED / "fairness" / "events" / "seed-1" / "sjf_skip" / "first_fit.jsonl").read_text()
    starts = {
        e["job_id"]: e["time"] for e in map(json.loads, log.splitlines()) if e["kind"] == "started"
    }
    longest = max(jobs, key=lambda job: starts[job["job_id"]] - job["submit_time"])
    assert (longest["job_id"], longest["gpus"]) == (81, 8)
