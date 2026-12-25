"""Immutable workloads: job definitions, JSON loading, and synthetic generation.

All times are integer seconds. Integer time makes event ties exact, so results do
not depend on floating-point rounding.
"""

import hashlib
import math
import random
from collections.abc import Sequence
from pathlib import Path
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

PositiveInt = Annotated[int, Field(gt=0, strict=True)]
NonNegativeInt = Annotated[int, Field(ge=0, strict=True)]


def cluster_nodes(cluster: int | Sequence[int]) -> tuple[int, ...]:
    """Normalize a cluster to its GPUs per node. A plain number means one node.

    GPU ids are consecutive: node 0 holds the first ones, node 1 the next ones, and so on.
    """
    nodes = (cluster,) if isinstance(cluster, int) else tuple(cluster)
    if not nodes or min(nodes) < 1:
        raise ValueError("a cluster needs at least one node, and at least 1 GPU per node")
    return nodes


class Job(BaseModel):
    """One rigid, non-preemptive job."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    job_id: NonNegativeInt
    submit_time: NonNegativeInt
    gpus: PositiveInt
    runtime: PositiveInt  # ground truth: only the engine, evaluator and oracle policies see it
    estimate: PositiveInt  # advisory runtime estimate, visible to every policy
    colocated: bool = Field(default=False, strict=True)  # needs as few nodes as possible


class Workload(BaseModel):
    """A set of jobs, always held in (submit_time, job_id) order."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    jobs: tuple[Job, ...]

    @field_validator("jobs")
    @classmethod
    def _sort_and_check_ids(cls, jobs: tuple[Job, ...]) -> tuple[Job, ...]:
        if len({job.job_id for job in jobs}) != len(jobs):
            raise ValueError("job_id values must be unique")
        return tuple(sorted(jobs, key=lambda job: (job.submit_time, job.job_id)))

    @property
    def sha256(self) -> str:
        """Content hash used to prove that two runs had identical inputs.

        Defaults are left out, so workloads that predate `colocated` keep their identity.
        """
        return hashlib.sha256(self.model_dump_json(exclude_defaults=True).encode()).hexdigest()

    @property
    def estimates_are_exact(self) -> bool:
        """True if estimates reveal every true runtime, which is privileged information."""
        return bool(self.jobs) and all(job.estimate == job.runtime for job in self.jobs)


def load_workload(path: Path) -> Workload:
    return Workload.model_validate_json(path.read_text(encoding="utf-8"))


class SyntheticSpec(BaseModel):
    """Poisson arrivals, log-normal runtimes, and a categorical GPU demand."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    jobs: NonNegativeInt
    mean_interarrival: float = Field(gt=0, allow_inf_nan=False)
    runtime_median: float = Field(gt=0, allow_inf_nan=False)
    runtime_sigma: float = Field(ge=0, allow_inf_nan=False)
    runtime_max: PositiveInt
    gpu_weights: dict[Annotated[int, Field(gt=0)], Annotated[float, Field(gt=0)]] = Field(
        min_length=1
    )
    # estimate = runtime * Uniform(low, high). (1, 1) leaks true runtimes and is labelled as such.
    estimate_factor: tuple[float, float]
    # Chance that a multi-GPU job must be colocated. Raising it only adds colocated jobs.
    colocated_fraction: float = Field(default=0.0, ge=0, le=1)

    @model_validator(mode="after")
    def _check_factor(self) -> Self:
        low, high = self.estimate_factor
        if not 0 < low <= high < float("inf"):
            raise ValueError("estimate_factor must satisfy 0 < low <= high < infinity")
        return self


def generate(spec: SyntheticSpec, seed: int) -> Workload:
    """Generate a workload that is a pure function of (spec, seed).

    Each attribute has its own random stream, so changing the estimate model, for
    example, leaves arrivals, runtimes and GPU demands unchanged.
    """
    arrivals, runtimes, demands, factors, colocations = (
        random.Random(f"{seed}:{name}")
        for name in ("arrival", "runtime", "gpus", "estimate", "colocated")
    )
    sizes = sorted(spec.gpu_weights)
    weights = [spec.gpu_weights[size] for size in sizes]
    clock = 0.0
    jobs = []
    for job_id in range(spec.jobs):
        clock += arrivals.expovariate(1 / spec.mean_interarrival)
        raw = spec.runtime_median * math.exp(runtimes.gauss(0, spec.runtime_sigma))
        runtime = min(max(1, round(raw)), spec.runtime_max)
        gpus = demands.choices(sizes, weights)[0]
        colocated = colocations.random() < spec.colocated_fraction
        jobs.append(
            Job(
                job_id=job_id,
                submit_time=round(clock),
                gpus=gpus,
                runtime=runtime,
                estimate=max(1, round(runtime * factors.uniform(*spec.estimate_factor))),
                colocated=colocated and gpus > 1,
            )
        )
    return Workload(jobs=tuple(jobs))
