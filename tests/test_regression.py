"""Results recorded before nodes existed. One-node clusters must keep reproducing them exactly."""

import hashlib
import json
from dataclasses import asdict
from pathlib import Path

import pytest

from orgsim.engine import simulate
from orgsim.experiment import load_config, load_workloads
from orgsim.policies import POLICIES

CONFIG = Path(__file__).parent.parent / "configs" / "example.yaml"
SEEDS = ("seed-1", "seed-2", "seed-3")
WORKLOADS = "38d9af53a64f31fe"
EVENT_LOGS = {
    "fifo": "8e8c894dcb70b63d",
    "easy_backfill": "c67213436d0ad776",
    "sjf_estimate": "ac9829a021fe7d2f",
    "sjf_skip": "676f5933b547def3",
    "sjf_oracle": "9a5a4dd51ffe2b34",
}


@pytest.fixture(scope="module")
def workloads():
    return load_workloads(load_config(CONFIG), CONFIG.parent)


def test_workload_identities_are_unchanged(workloads):
    digest = hashlib.sha256("".join(workloads[seed].sha256 for seed in SEEDS).encode())
    assert digest.hexdigest()[:16] == WORKLOADS


@pytest.mark.parametrize("policy", EVENT_LOGS)
def test_event_logs_are_byte_identical_to_milestone_0_1(workloads, policy):
    digest = hashlib.sha256()
    for seed in SEEDS:
        for event in simulate(workloads[seed], 16, POLICIES[policy]()):
            digest.update((json.dumps(asdict(event)) + "\n").encode())
    assert digest.hexdigest()[:16] == EVENT_LOGS[policy]
