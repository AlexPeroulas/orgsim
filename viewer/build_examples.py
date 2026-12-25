"""Record the viewer's bundled examples with the real simulator.

    uv run python viewer/build_examples.py

Every number the viewer shows for an example comes from the files written here.
tests/test_viewer_examples.py fails if they no longer match the simulator.
"""

import json
import shutil
import tempfile
from pathlib import Path

from orgsim.experiment import execute, load_config, load_workloads, save, verify

ROOT = Path(__file__).parents[1]
OUT = ROOT / "viewer" / "public" / "examples"

# `label` is one of the three provenance labels of docs/VISUALIZATION.md. `view` is what the
# viewer opens with: two runs, a moment and a job.
EXAMPLES = [
    {
        "id": "fragmentation",
        "title": "Fragmentation",
        "label": "illustration",
        "summary": "Job 4 needs 3 GPUs on one node. First fit leaves 3 free but split across"
        " two nodes, so it waits. Best fit packed job 3 onto node 1, so job 4 starts.",
        "caveat": "Constructed to show the effect. Not evidence that best fit is better in"
        " general.",
        "view": {"a": ["fifo", "first_fit"], "b": ["fifo", "best_fit"], "time": 6, "job": 4},
    },
    {
        "id": "handworked",
        "title": "Backfilling",
        "label": "illustration",
        "summary": "Job 1 needs all 4 GPUs and blocks the queue. FIFO leaves a GPU idle behind it."
        " EASY lets job 2 use that GPU, because its estimate says it"
        " will finish before job 1 can start.",
        "caveat": "Five jobs constructed to be checked by hand. Not evidence about real workloads.",
        "view": {
            "a": ["fifo", "first_fit"],
            "b": ["easy_backfill", "first_fit"],
            "time": 2,
            "job": 2,
        },
    },
    {
        "id": "cluster",
        "title": "32-GPU cluster",
        "label": "single_run",
        "summary": "160 synthetic jobs on four 8-GPU nodes. Choose any two of three policies and"
        " three placement rules, and watch where they part.",
        "caveat": "One synthetic workload (seed 1). Another seed may give a different order.",
        "view": {
            "a": ["fifo", "best_fit"],
            "b": ["easy_backfill", "best_fit"],
            "time": 7800,
            "job": None,
        },
    },
    {
        "id": "fairness",
        "title": "Fairness tradeoff",
        "label": "single_run",
        "summary": "SJF Skip finishes the average job sooner by letting small jobs pass. The 8-GPU"
        " jobs pay for it. Follow job 81, which waits longest of all under SJF Skip.",
        "caveat": "One synthetic workload (seed 1). The result over 20 seeds is in"
        " docs/OBJECTIVE.md.",
        "view": {
            "a": ["easy_backfill", "first_fit"],
            "b": ["sjf_skip", "first_fit"],
            "time": 40000,
            "job": 81,
        },
    },
]


def build(out: Path) -> None:
    """Write every example to `out`, which must not exist yet."""
    for example in EXAMPLES:
        path = ROOT / "configs" / f"{example['id']}.yaml"
        config = load_config(path)
        workloads = load_workloads(config, path.parent)
        runs = execute(workloads, config.cluster, config.conditions, config.horizon)
        target = out / str(example["id"])
        save(target, config, workloads, runs)
        verify(target)
        (target / "manifest.json").unlink()  # differs on every machine and at every run
    index = json.dumps({"examples": EXAMPLES}, indent=2) + "\n"
    (out / "index.json").write_text(index, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temporary:
        fresh = Path(temporary) / "examples"
        build(fresh)
        if OUT.exists():
            shutil.rmtree(OUT)
        shutil.copytree(fresh, OUT)
    print(f"Wrote {len(EXAMPLES)} examples to {OUT}")
