from orgsim.engine import Event
from orgsim.workload import Job, Workload


def workload(*rows: tuple[int, ...], colocated: bool = False) -> Workload:
    """Build a workload from (submit, gpus, runtime[, estimate]) rows; ids are row numbers."""
    return Workload(
        jobs=tuple(
            Job(
                job_id=i,
                submit_time=r[0],
                gpus=r[1],
                runtime=r[2],
                estimate=r[-1],
                colocated=colocated,
            )
            for i, r in enumerate(rows)
        )
    )


def starts(events: list[Event]) -> dict[int, int]:
    return {e.job_id: e.time for e in events if e.kind == "started" and e.job_id is not None}
