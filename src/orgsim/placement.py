"""Placement: which nodes a job's GPUs come from.

This is separate from scheduling order. A policy decides which job starts next; a placement
rule decides where it goes. Any policy can be combined with any rule.

Every rule keeps a job on one node if some node can hold it, and the rules differ in which node
they try first. If no node can hold it, a colocated job does not fit, and any other job takes
free GPUs from several nodes in the same order. On a one-node cluster all rules are identical.
"""

from collections.abc import Callable, Sequence

Allocation = dict[int, int]  # node -> number of GPUs taken from it

# Sort keys over (node, free GPUs on it). Ties go to the lowest-numbered node.
PLACEMENTS: dict[str, Callable[[int, int], tuple[int, int]]] = {
    "first_fit": lambda node, free: (0, node),
    "best_fit": lambda node, free: (free, node),  # fill the fullest node, keep others whole
    "worst_fit": lambda node, free: (-free, node),  # spread load over the emptiest nodes
}


def fits(gpus: int, colocated: bool, free: Sequence[int]) -> bool:
    """Whether a job could be placed, given the free GPUs on each node."""
    return gpus <= (max(free) if colocated else sum(free))


def place(gpus: int, colocated: bool, free: Sequence[int], rule: str) -> Allocation | None:
    """Choose GPUs for a job, or return None if it does not fit."""
    if not fits(gpus, colocated, free):
        return None
    order = sorted(
        (node for node, count in enumerate(free) if count),
        key=lambda node: PLACEMENTS[rule](node, free[node]),
    )
    for node in order:
        if free[node] >= gpus:
            return {node: gpus}
    allocation = {}
    for node in order:
        allocation[node] = min(gpus, free[node])
        gpus -= allocation[node]
        if gpus == 0:
            break
    return allocation
