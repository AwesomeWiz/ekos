"""`service_owners` v1: the set of owners asserted for one service at the read point.

Semantics (TIDE §6.2; M1 query contract; M1.3-08):

* Candidates are `ownership` assertions whose `service_id` equals the parameter
  exactly. No other relation participates.
* Each visible assertion is one witness. Assertions naming the same owner
  collapse into one row with all their witnesses. Assertions naming different
  owners all survive as separate rows (an exact set, not a conflict verdict).
* An observed-time assertion carries no effective-time claim, so it cannot show
  who owned the service at `t`. If one is visible, the answer is
  `insufficient_data`.
* Certified coverage is required (`complete`). A certified scope with no visible
  assertion is an exact empty set.

Rows are ordered by owner id; witnesses by fact version identity (P-03).
"""

from collections import defaultdict

from ..acl import PinnedPolicy
from ..canonical import fact_reference
from ..judgment import Exact, Outcome, RowSupport, insufficient, unavailable
from ..schema import FactRecord, OwnershipFields, Packet
from ..visibility import VisibilityUnavailable, visible_facts


def evaluate(packet: Packet, facts: tuple[FactRecord, ...], policy: PinnedPolicy) -> tuple[Outcome, tuple]:
    service_id = packet.query.value
    candidates = [fact for fact in facts
                  if isinstance(fact.fields, OwnershipFields) and fact.fields.service_id == service_id]
    seen = visible_facts(candidates, packet.point, packet.committed_epoch, packet.principal, policy)
    if isinstance(seen, VisibilityUnavailable):
        return unavailable(seen.reason), ()
    trace = (("hidden_candidates", len(seen.hidden)),)
    if not packet.complete:
        return insufficient("coverage_not_certified"), trace
    if any(not fact.effective for fact in seen.facts):
        return insufficient("observed_assertion_without_effective_time"), trace

    by_owner: dict[str, list[FactRecord]] = defaultdict(list)
    for fact in seen.facts:
        by_owner[fact.fields.owner_id].append(fact)
    support = tuple(
        RowSupport((owner,), tuple((f,) for f in sorted(group, key=lambda f: f.version_key)))
        for owner, group in sorted(by_owner.items())
    )
    rows = [{"owner_id": item.row[0], "witnesses": [fact_reference(f) for (f,) in item.witnesses]} for item in support]
    return Exact({"rows": rows}, support), trace
