"""Placement: which nodes a job's GPUs come from.

This is separate from scheduling order. A policy decides which job starts next; a placement
rule decides where it goes. Any policy can be combined with any rule.

Every rule keeps a job on one node if some node can hold it, and the rules differ in which node
they try first. Otherwise the job is spread over several nodes, up to its own limit: a colocated
job may use only as many as an empty cluster would need for it, any other job may use all of them.
On a one-node cluster all rules are identical.
"""

import heapq
from collections.abc import Callable, Sequence

Allocation = dict[int, int]  # node -> number of GPUs taken from it

# Sort keys over (node, free GPUs on it). Ties go to the lowest-numbered node.
PLACEMENTS: dict[str, Callable[[int, int], tuple[int, int]]] = {
    "first_fit": lambda node, free: (0, node),
    "best_fit": lambda node, free: (free, node),  # fill the fullest node, keep others whole
    "worst_fit": lambda node, free: (-free, node),  # spread load over the emptiest nodes
}


def node_limit(gpus: int, colocated: bool, nodes: Sequence[int]) -> int:
    """The most nodes a job may use. For a colocated job, the fewest that could hold it if empty.

    On 8-GPU nodes a colocated 4-GPU job must be on one node, and a 16-GPU job on two, so the
    16-GPU job needs two completely free nodes.
    """
    if colocated:
        held = 0
        for count, size in enumerate(sorted(nodes, reverse=True), 1):
            held += size
            if held >= gpus:
                return count
    return len(nodes)


def fits(gpus: int, max_nodes: int, free: Sequence[int]) -> bool:
    """Whether a job could be placed on at most `max_nodes` nodes, given the free GPUs on each."""
    if max_nodes == 1:
        return gpus <= max(free)
    if max_nodes >= len(free):
        return gpus <= sum(free)
    return gpus <= sum(heapq.nlargest(max_nodes, free))


def place(gpus: int, max_nodes: int, free: Sequence[int], rule: str) -> Allocation | None:
    """Choose GPUs for a job, or return None if it does not fit."""
    if not fits(gpus, max_nodes, free):
        return None
    order = sorted(
        (node for node, count in enumerate(free) if count),
        key=lambda node: PLACEMENTS[rule](node, free[node]),
    )
    for node in order:
        if free[node] >= gpus:
            return {node: gpus}
    if max_nodes < len(free):
        # Only the nodes with the most free GPUs can be enough. The rule places the remainder.
        freest = heapq.nsmallest(max_nodes - 1, order, key=lambda node: (-free[node], node))
        rest = gpus - sum(free[node] for node in freest)
        order = freest + [node for node in order if node not in freest and free[node] >= rest]
    allocation = {}
    for node in order:
        allocation[node] = min(gpus, free[node])
        gpus -= allocation[node]
        if gpus == 0:
            break
    return allocation
