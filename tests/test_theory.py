"""Check long simulations against closed-form queueing theory."""

import math
import random
import statistics

from orgsim.engine import simulate
from orgsim.evaluation import audit, compute_metrics
from orgsim.policies import Fifo
from orgsim.workload import Job, SyntheticSpec, Workload, generate

SEEDS = range(8)


def assert_consistent(samples: list[float], expected: float) -> None:
    """Compare with theory using the measured sampling error, not a guessed tolerance.

    Waits are strongly autocorrelated, so even 180,000 jobs left a 3% standard error. The
    first check stops a noisy experiment from passing just because its interval is wide.
    """
    error = statistics.stdev(samples) / math.sqrt(len(samples))
    assert error < 0.03 * expected
    assert abs(statistics.fmean(samples) - expected) < 4 * error


def mean_wait(jobs: Workload, gpus: int) -> float:
    wait = compute_metrics(audit(jobs, gpus, simulate(jobs, gpus, Fifo()))).mean_wait
    assert wait is not None
    return wait


def test_mmc_mean_wait_matches_erlang_c():
    servers, service, load, n = 4, 10_000, 0.7, 60_000
    waits = []
    for seed in SEEDS:
        rng, clock, jobs = random.Random(seed), 0.0, []
        for i in range(n):
            clock += rng.expovariate(servers * load / service)
            runtime = max(1, round(rng.expovariate(1 / service)))
            jobs.append(
                Job(job_id=i, submit_time=round(clock), gpus=1, runtime=runtime, estimate=1)
            )
        waits.append(mean_wait(Workload(jobs=tuple(jobs)), servers))
    offered = servers * load
    tail = offered**servers / math.factorial(servers) / (1 - load)
    p_wait = tail / (sum(offered**k / math.factorial(k) for k in range(servers)) + tail)
    expected = p_wait * service / (servers * (1 - load))
    assert_consistent(waits, expected)


def test_mg1_mean_wait_matches_pollaczek_khinchine():
    """Also checks that the synthetic generator produces the distributions it claims."""
    median, sigma, load = 10_000, 0.5, 0.6
    mean = median * math.exp(sigma**2 / 2)
    second_moment = median**2 * math.exp(2 * sigma**2)
    spec = SyntheticSpec(
        jobs=30_000,
        mean_interarrival=mean / load,
        runtime_median=median,
        runtime_sigma=sigma,
        runtime_max=10**9,
        gpu_weights={1: 1.0},
        estimate_factor=(1.0, 1.0),
    )
    expected = second_moment / (mean / load) / (2 * (1 - load))
    assert_consistent([mean_wait(generate(spec, seed), 1) for seed in SEEDS], expected)
