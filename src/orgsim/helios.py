"""Turn the SenseTime Helios trace into workloads, and split them for development and testing.

    python -m orgsim.helios data/helios/data.zip data/helios/workloads

One workload is one virtual cluster (VC) in one calendar month. In Helios a VC owns whole
8-GPU nodes and has its own queue, so it is an independent cluster. The split is by month and by
cluster, and is recorded with a hash of every workload in configs/helios_split.json.
docs/DATASET.md lists what this conversion keeps, approximates and loses.
"""

import argparse
import csv
import hashlib
import heapq
import io
import json
import statistics
import zipfile
from collections import Counter, defaultdict, deque
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from orgsim.workload import Job, Workload

URL = (
    "https://raw.githubusercontent.com/S-Lab-System-Group/HeliosData/"
    "159f0caeec16600b9b6017862952a36aae01c43f/data.zip"
)
SHA256 = "3d22a5f6c0ae669e2fcbfe4200fa9c48664507bc397c677bad8f085222c032ac"
GPUS_PER_NODE = 8
EPOCH = datetime(2020, 1, 1)
LAST_DAY = date(2020, 9, 27)  # the last day with submissions

# (cluster, month) -> split. Held out: later months of three clusters, and all of a fourth.
SPLIT = {
    **{(c, m): "development" for c in ("Venus", "Earth", "Saturn") for m in (4, 5, 6)},
    **{(c, 7): "validation" for c in ("Venus", "Earth", "Saturn")},
    **{(c, m): "held_out" for c in ("Venus", "Earth", "Saturn") for m in (8, 9)},
    **{("Uranus", m): "held_out" for m in range(4, 10)},
}
# A VC-month is used only if it passes these. They were fixed before any policy was run on it.
MIN_JOBS = 500  # so that at least five jobs lie beyond P99
MIN_LOAD = 0.5  # requested GPU-seconds / available; below this there is little to schedule
DEFAULT_ESTIMATE = 3600  # for a job with no finished predecessor at all


@dataclass(frozen=True, slots=True)
class Row:
    """One GPU job of the trace. Times are seconds since EPOCH."""

    submit: int
    start: int
    end: int
    gpus: int
    nodes: int
    user: str
    vc: str

    @property
    def runtime(self) -> int:
        return max(1, self.end - self.start)


def read_rows(lines: Iterable[str]) -> tuple[list[Row], int]:
    """Read cluster_log.csv. Return its GPU jobs in submission order and the number of CPU jobs."""

    def seconds(text: str) -> int:
        return int((datetime.fromisoformat(text) - EPOCH).total_seconds())

    rows, cpu_only = [], 0
    for r in csv.DictReader(lines):
        if int(r["gpu_num"]) == 0:
            cpu_only += 1
            continue
        row = Row(
            seconds(r["submit_time"]),
            seconds(r["start_time"]),
            seconds(r["end_time"]),
            int(r["gpu_num"]),
            int(r["node_num"]),
            r["user"],
            r["vc"],
        )
        if not row.submit <= row.start <= row.end:
            raise ValueError(f"job {r['job_id']}: times are out of order")
        rows.append(row)
    return sorted(rows, key=lambda row: row.submit), cpu_only


def predict_runtimes(rows: Sequence[Row]) -> list[int]:
    """Estimate each job's runtime from jobs that had finished when it was submitted.

    The estimate is the mean of the last two finished jobs of the same user with the same number
    of GPUs, or else of the same user, or else of the same VC. This follows Tsafrir et al. (2007),
    who use the user's last two jobs. "Finished" refers to the recorded history. A simulated
    schedule may finish those jobs a little earlier or later.
    """
    recent: defaultdict[tuple[object, ...], deque[int]] = defaultdict(lambda: deque(maxlen=2))
    unfinished: list[tuple[int, int]] = []  # heap of (end, index)

    def keys(row: Row) -> tuple[tuple[object, ...], ...]:
        return (row.user, row.gpus), (row.user,), (row.vc, None)

    estimates = []
    for index, row in enumerate(rows):
        while unfinished and unfinished[0][0] <= row.submit:
            done = rows[heapq.heappop(unfinished)[1]]
            for key in keys(done):
                recent[key].append(done.runtime)
        known = next((recent[key] for key in keys(row) if key in recent), None)
        estimates.append(round(statistics.fmean(known)) if known else DEFAULT_ESTIMATE)
        heapq.heappush(unfinished, (row.end, index))
    return estimates


def build_workload(jobs: Sequence[tuple[Row, int]], begin: int, end: int) -> Workload:
    """The workload of one VC between two times, from its (row, estimate) pairs.

    Jobs already running at `begin` arrive at time 0 with the runtime they had left, widest first
    so that they can all start, and jobs already queued arrive at 1. Later ones keep their
    arrival times, shifted by 1. Job ids are new, so they reveal nothing about the source.
    """
    running, queued, arriving = [], [], []
    for row, estimate in jobs:
        if row.submit >= end or row.end <= begin:
            continue
        if row.start < begin:
            left = max(1, estimate - (begin - row.start))
            running.append((0, row.gpus, row.end - begin, left))
        elif row.submit < begin:
            queued.append((1, row.gpus, row.runtime, estimate))
        else:
            arriving.append((row.submit - begin + 1, row.gpus, row.runtime, estimate))
    running.sort(key=lambda job: -job[1])
    return Workload(
        jobs=tuple(
            Job(job_id=i, submit_time=t, gpus=g, runtime=p, estimate=max(1, e), colocated=g > 1)
            for i, (t, g, p, e) in enumerate(running + queued + arriving)
        )
    )


def month_bounds(month: int) -> tuple[date, date]:
    """First day of a month, and the day after its last one with data."""
    after = date(2020, month + 1, 1)
    return date(2020, month, 1), min(after, LAST_DAY + timedelta(days=1))


def why_excluded(rows: Sequence[Row], capacity: set[int], seconds: int) -> str | None:
    """Why a VC-month is not used, or None. `rows` are the jobs submitted in it."""
    if len(capacity) != 1:
        return "capacity changed"
    (gpus,) = capacity
    if gpus == 0:
        return "no capacity recorded"
    if len(rows) < MIN_JOBS:
        return f"under {MIN_JOBS} jobs"
    if any(row.gpus > gpus for row in rows):
        return "a job is larger than the VC"
    if sum(row.gpus * row.runtime for row in rows) < MIN_LOAD * gpus * seconds:
        return f"load under {MIN_LOAD}"
    return None


def convert_cluster(
    archive: zipfile.ZipFile, cluster: str
) -> Iterator[tuple[dict[str, Any], Workload | None]]:
    """Yield (description, workload or None) for every VC-month, then the counts of the cluster."""
    with archive.open(f"data/{cluster}/cluster_log.csv") as raw:
        rows, cpu_only = read_rows(io.TextIOWrapper(raw, "utf-8"))
    with archive.open(f"data/{cluster}/cluster_gpu_number.csv") as raw:
        days = list(csv.DictReader(io.TextIOWrapper(raw, "utf-8")))
    by_vc: defaultdict[str, list[tuple[Row, int]]] = defaultdict(list)
    for row, estimate in zip(rows, predict_runtimes(rows), strict=True):
        by_vc[row.vc].append((row, estimate))

    counted = 0
    for month in sorted(m for c, m in SPLIT if c == cluster):
        first, after = month_bounds(month)
        begin, end = (
            int((datetime(d.year, d.month, d.day) - EPOCH).total_seconds()) for d in (first, after)
        )
        for vc, jobs in sorted(by_vc.items()):
            inside = [row for row, _ in jobs if begin <= row.submit < end]
            if not inside:
                continue
            counted += len(inside)
            capacity = {
                int(day.get(vc) or 0)
                for day in days
                if first <= date.fromisoformat(day["date"]) < after
            }
            entry: dict[str, Any] = {
                "name": f"{cluster.lower()}-{vc}-{month:02}",
                "split": SPLIT[cluster, month],
                "submitted": len(inside),
            }
            reason = why_excluded(inside, capacity, end - begin)
            if reason:
                yield entry | {"excluded": reason}, None
                continue
            (gpus,) = capacity
            workload = build_workload(jobs, begin, end)
            area = sum(row.gpus * row.runtime for row in inside)
            yield (
                entry
                | {
                    "nodes": gpus // GPUS_PER_NODE,
                    "jobs": len(workload.jobs),
                    "carried_over": len(workload.jobs) - len(inside),
                    "spread_wider": sum(r.nodes > -(-r.gpus // GPUS_PER_NODE) for r in inside),
                    "load": round(area / (gpus * (end - begin)), 3),
                    "sha256": workload.sha256,
                },
                workload,
            )
    yield (
        {
            "cluster": cluster,
            "cpu_only_jobs": cpu_only,
            "gpu_jobs": len(rows),
            "before_april": len(rows) - counted,
        },
        None,
    )


def convert(source: Path, out: Path) -> dict[str, Any]:
    """Write every usable workload to `out`/<split>/ and return the split manifest."""
    if hashlib.sha256(source.read_bytes()).hexdigest() != SHA256:
        raise ValueError(f"{source} is not the pinned Helios archive; download it from {URL}")
    entries, clusters = [], []
    with zipfile.ZipFile(source) as archive:
        for cluster in dict.fromkeys(c for c, _ in SPLIT):
            for entry, workload in convert_cluster(archive, cluster):
                if "cluster" in entry:
                    clusters.append(entry)
                    continue
                entries.append(entry)
                if workload is not None:
                    path = out / entry["split"] / f"{entry['name']}.json"
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(
                        workload.model_dump_json(exclude_defaults=True), "utf-8", newline="\n"
                    )
    used = [entry for entry in entries if "excluded" not in entry]
    excluded: defaultdict[str, Counter[str]] = defaultdict(Counter)
    for entry in entries:
        if "excluded" in entry:
            excluded[entry["split"]][entry["excluded"]] += 1
            excluded[entry["split"]]["jobs"] += entry["submitted"]
    return {
        "source": URL,
        "sha256": SHA256,
        "gpus_per_node": GPUS_PER_NODE,
        "clusters": clusters,
        "excluded": {split: dict(sorted(counts.items())) for split, counts in excluded.items()},
        "workloads": used,
    }


def load_split(
    split: str, folder: Path, manifest: Path
) -> dict[str, tuple[Workload, tuple[int, ...]]]:
    """Load the workloads of one split with their clusters, checking each against its hash."""
    loaded = {}
    for entry in json.loads(manifest.read_text("utf-8"))["workloads"]:
        if entry["split"] == split:
            path = folder / split / f"{entry['name']}.json"
            workload = Workload.model_validate_json(path.read_bytes())
            if workload.sha256 != entry["sha256"]:
                raise ValueError(f"{path} does not match the frozen split")
            loaded[entry["name"]] = workload, (GPUS_PER_NODE,) * entry["nodes"]
    return loaded


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--manifest", type=Path, default=Path("configs/helios_split.json"))
    args = parser.parse_args()
    manifest = json.dumps(convert(args.source, args.out), indent=1) + "\n"
    if args.manifest.exists() and args.manifest.read_text("utf-8") != manifest:
        raise SystemExit(f"error: the result differs from the frozen split in {args.manifest}")
    args.manifest.write_text(manifest, "utf-8", newline="\n")


if __name__ == "__main__":
    main()
