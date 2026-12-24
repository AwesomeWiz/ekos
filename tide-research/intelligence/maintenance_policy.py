"""Cost heuristic for a bounded MaintenanceTurn. Each partition keeps its proof limits."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Demand:
    queries: int = 1
    arrivals: int = 1
    step_us: float = 10
    index_us: float = 0
    link_budget: int = 4096


def maintain(turn, leaves, eligible, current, demand=Demand(), *, changed_operators=()):
    if current() is not True:
        raise PermissionError
    strategy, selective, full = "rebuild", None, None
    if turn.previous:
        graph, allowed = turn.previous
        if graph.leaves.keys()==leaves.keys() and graph.steps==turn.steps:
            changes = {k for k,v in leaves.items()
                       if graph.leaves[k]!=v or (eligible(v) is True)!=(k in allowed)}
            dirty = graph.impacted(changes | set(changed_operators)) & graph.steps.keys()
            links = sum(map(len,graph.reverse.values()))
            weight = lambda k: len(turn.steps[k].alternatives)*demand.step_us
            full = sum(map(weight,turn.steps)) + len(leaves)
            selective = (sum(map(weight,dirty)) + len(leaves)*1.25 + links*.1
                         + demand.index_us*max(1,demand.arrivals)/max(1,demand.queries))
            strategy = "full" if selective>=full or links>demand.link_budget else (
                "revalidate" if any(len(turn.steps[k].alternatives)>1 for k in dirty) else "selective")
    result = turn.refresh(leaves,eligible,current,changed_operators=changed_operators,
                          full=strategy in {"rebuild","full"})
    return result, dict(strategy=strategy,selective_us=selective,full_us=full)
