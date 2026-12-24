"""Single eligible partition, trusted issuer only. No persistent grants or aliases."""
from copy import copy
from dataclasses import dataclass
from threading import RLock
from uuid import uuid4

from intelligence.eligible_snapshot import EligibleIndex
from intelligence.entity_conversation import normalized
from intelligence.knowledge import Item
from tide.model import AuthorizationContext


@dataclass(frozen=True)
class View:
    context: AuthorizationContext
    source: str
    publication: str
    revision: str
    grant: str
    schema: str = "canonical-v3"
    extractor: str = "aliases-1"


class Partition:
    """Issuer supplies a complete immutable eligible tuple and a current-view predicate.

    Predicate must bind the exact tuple by identity and recheck expiry, lineage,
    eligibility and revision. Production has no such issuer today.
    """
    def __init__(self, current):
        self._current = current
        self._lock = RLock()
        self._entry = None

    def withdraw(self):
        with self._lock:
            self._entry = None

    def publish(self, view, items):
        with self._lock:
            old = self._entry
            def fresh():
                return self._current(view, items) is True
            if (type(items) is not tuple or len(items)>100000 or not fresh()
                    or not all(type(v) is str and v.strip() for v in
                               (view.source,view.publication,view.revision,view.grant))
                    or (view.schema,view.extractor)!=("canonical-v3","aliases-1")):
                raise PermissionError
            by_id = {}
            total = 0
            for i in items:
                total += len(i.payload)
                if (type(i) is not Item or i.locator in by_id or total>64_000_000
                        or i.authority!=view.context or i.source.source_id!=view.source
                        or i.publication!=view.publication or i.generation!=view.grant
                        or i.projection!=view.revision):
                    raise PermissionError
                by_id[i.locator] = i
            if old and old[1]==view:
                prior, index = old[2], copy(old[3])
                changed = {k for k in by_id if by_id[k]!=prior.get(k)}
                removed = (prior.keys()-by_id.keys()) | (changed & prior.keys())
                index.current = fresh
                index.rows = index.rows.copy()
                index.postings = index.postings.copy()
                index.groups = index.groups.copy()
                aliases, resources = set(), set()
                for k in removed:
                    row = index.rows.pop(k)
                    aliases.update((row.kind,a) for a in row.aliases() |
                                   {normalized(a) for a in row.metadata.get("aliases",[])})
                    resources.add((row.source_instance,row.projection,row.resource))
                delta = EligibleIndex([by_id[k].restore() for k in sorted(changed)],fresh,len(changed))
                for table, keys, extra in ((index.postings,aliases,delta.postings),
                                           (index.groups,resources,delta.groups)):
                    for key in keys | extra.keys():
                        kept = [k for k in table.get(key,()) if k not in removed]
                        values = kept + extra.get(key,[])
                        if values:
                            table[key] = values
                        else:
                            table.pop(key,None)
                index.rows.update(delta.rows)
            else:
                index = EligibleIndex([i.restore() for i in items],fresh,len(items))
            if not fresh() or self._entry is not old:
                raise PermissionError
            token = uuid4()
            self._entry = token,view,by_id,index
            return token

    def lookup(self, token, context, target, budget=256):
        with self._lock:
            entry = self._entry
            if not entry or entry[0]!=token or entry[1].context!=context:
                raise PermissionError
            answer = entry[3].lookup(target,budget)
            if self._entry is not entry or not entry[3].current():
                raise PermissionError
            return answer
