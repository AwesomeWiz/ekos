"""In-process fixture port. No authority is obtained from a question or record."""
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass, field
from hashlib import sha256
from typing import Callable, Protocol

from intelligence.entity_conversation import normalized
from intelligence.knowledge import Item, State
from intelligence.knowledge_execution import resolve
from tide.model import AuthorizationContext, Principal, SourceReference


@dataclass(frozen=True)
class Observation:
    context: AuthorizationContext
    publication: str
    generation: str
    expires_us: int
    complete: bool
    resources: frozenset[SourceReference]
    # Trusted, complete provenance. An explicit empty group means a native root.
    lineage: tuple[tuple[SourceReference, tuple[SourceReference, ...]], ...]
    inventory: frozenset[str]
    projection: str
    geometry_digests: frozenset[str] = frozenset()
    item_digests: frozenset[tuple[str,str]] = frozenset()


def manifest(items):
    return frozenset((i.locator,sha256(i.serialize().encode()).hexdigest()) for i in items)


class Authority(Protocol):
    def __call__(self, principal: Principal) -> Observation: ...


@dataclass(frozen=True)
class BoundSnapshot:
    observation: Observation
    items: tuple[Item, ...] = field(repr=False)
    current: Callable[[], bool] = field(compare=False, repr=False)

    def check(self):
        if self.current() is not True:
            raise PermissionError("snapshot unavailable")


def require_chain(obs, roots):
    edges = dict(obs.lineage)
    if len(edges) != len(obs.lineage):
        raise PermissionError
    seen = set()
    def visit(key, path):
        if key in path or len(path) > 12 or key not in obs.resources or key not in edges:
            raise PermissionError
        if key in seen:
            return
        if len(seen) >= 4096 or len(edges[key]) > 256:
            raise PermissionError
        for parent in edges[key]:
            visit(parent, path | {key})
        seen.add(key)
    for root in roots:
        visit(root, set())
    if len(seen) > 4096:
        raise PermissionError
    return frozenset(seen)


class FixtureProvider:
    """Trusted fixture issuer binds immutable data and a separate current observation."""
    def __init__(self, issued, items, authority: Authority, clock, revision_current, geometry=()):
        self.issued = issued
        self.items = tuple(items)
        self.authority = authority
        self.clock = clock
        self.revision_current = revision_current
        self.geometry = tuple(geometry)

    def acquire(self, principal):
        obs, items = self.issued, self.items
        def current():
            return (self.issued is obs and self.items is items and obs.context.principal == principal and obs.complete is True
                    and self.authority(principal) == obs and self.revision_current() is True
                    and self.clock() < obs.expires_us)
        if (not current() or len(items)>4096 or len(obs.inventory)!=len(items)
                or sum(len(i.payload) for i in items)>4_000_000 or manifest(items)!=obs.item_digests):
            raise PermissionError
        if obs.inventory != frozenset(x.locator for x in items):
            raise PermissionError
        for item in items:
            if (item.authority != obs.context or item.state != State.EXACT or item.publication != obs.publication
                    or item.generation != obs.generation or item.projection != obs.projection):
                raise PermissionError
        require_chain(obs, (i.source for i in items))
        by_locator = {i.locator:i.source for i in items}
        parents = dict(obs.lineage)
        for item in items:
            if any(k not in by_locator or by_locator[k] not in parents[item.source] for k in item.contributors):
                raise PermissionError
        bound = BoundSnapshot(obs,items,current)
        bound.check()
        return bound

    def __call__(self, principal):
        snap = self.acquire(principal)
        return snap.observation.context, snap.items


class EligibleIndex:
    """Request-local exact postings over an already filtered, complete partition."""
    def __init__(self, rows, current, expected_count):
        if current() is not True or len(rows) != expected_count or len(rows)>100_000:
            raise PermissionError
        self.current = current
        self.postings = defaultdict(list)
        self.groups = defaultdict(list)
        self.rows = {}
        for record in rows:
            if record.document_id in self.rows:
                raise ValueError("duplicate locator")
            # Copy mutable metadata so subsequent upstream changes cannot alter the index.
            r = deepcopy(record)
            self.rows[r.document_id] = r
            resource = (r.source_instance,r.projection,r.resource)
            self.groups[resource].append(r.document_id)
            aliases = r.metadata.get("aliases",[])
            if not isinstance(aliases,list) or len(aliases)>32:
                raise ValueError("aliases")
            for alias in r.aliases() | {normalized(a) for a in aliases}:
                self.postings[r.kind,alias].append(r.document_id)
        if current() is not True:
            raise PermissionError

    def lookup(self, target, budget=256):
        if self.current() is not True or not 1 <= budget <= 256:
            raise PermissionError
        name, sep, repo = target.name.rpartition(" in ")
        hits = self.postings.get((target.kind,normalized(name if sep else target.name)),())
        if len(hits)>budget:
            raise OverflowError("incomplete posting")
        selected = {}
        for locator in hits:
            row = self.rows[locator]
            if sep and repo.casefold()!=row.repository.casefold():
                continue
            group = self.groups[row.source_instance,row.projection,row.resource]
            if len(group)>budget:
                raise OverflowError("incomplete observations")
            selected.update((k,self.rows[k]) for k in group)
            if len(selected)>budget:
                raise OverflowError("incomplete observations")
        result = resolve(target,deepcopy(tuple(selected.values())))
        if self.current() is not True:
            raise PermissionError
        return result, max(len(selected),len(hits))
