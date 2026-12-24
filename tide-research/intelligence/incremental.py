"""Single-turn computation. Callers supply all new source versions and policy."""
from dataclasses import dataclass
from intelligence.knowledge import Dependencies


@dataclass(frozen=True)
class Finding:
    value: object
    sources: tuple[str, ...]


class MaintenanceTurn:
    def __init__(self, auth, steps, evaluate):
        self.auth = auth
        self.steps = dict(steps)
        self.evaluate = evaluate
        self.previous = None
        self.live = {}

    def refresh(self, leaves, eligible, current, *, changed_operators=(), full=False):
        if current() is not True:
            raise PermissionError
        graph = Dependencies(self.auth, leaves, self.steps)
        allowed = {k:v for k,v in leaves.items() if eligible(v) is True}
        if full or self.previous is None:
            dirty = set(self.steps)
        else:
            old_graph, old_allowed = self.previous
            if old_graph.leaves.keys() != leaves.keys():
                raise ValueError("rebuild changed topology")
            changed = old_graph.affected(leaves) | (old_allowed ^ allowed.keys()) | set(changed_operators)
            changed.update(k for k in graph.steps if graph.steps[k] != old_graph.steps.get(k))
            dirty = graph.impacted(changed) & graph.steps.keys()
        live = {k:Finding(v,(k,)) for k,v in allowed.items()}
        for name, proof in graph.steps.items():
            if name not in dirty:
                if name in self.live:
                    live[name] = self.live[name]
                continue
            options = []
            for group in proof.alternatives:
                if all(k in live for k in group):
                    sources = tuple(dict.fromkeys(s for k in group for s in live[k].sources))
                    if not all(eligible(leaves[s]) is True for s in sources):
                        raise PermissionError
                    result = self.evaluate(proof.operator, tuple(live[k].value for k in group))
                    if result is not None:
                        options.append(Finding(result,sources))
            if options and all(v.value == options[0].value for v in options):
                live[name] = options[0]
        if (any((eligible(v) is True) != (k in allowed) for k,v in leaves.items())
                or current() is not True):
            raise PermissionError
        self.previous = graph, set(allowed)
        self.live = {k:v for k,v in live.items() if k in graph.steps}
        return dict(self.live), dirty
