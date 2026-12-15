"""Evaluate one packet into a Judgment.

Failure precedence (P-17, provisional, applied uniformly to every template):

1. ``unavailable`` dominates. The read itself cannot support an exact answer:
   no pinned policy view, a read point after the committed head, a mismatched
   mapping pin, an indeterminate ACL decision, or an integrity failure among
   *relevant* visible facts.
2. Then ``insufficient_data``: uncertified coverage, a missing mapping, or an
   undecidable or contradictory visible candidate.
3. Otherwise ``exact``, which may be empty.

Rationale: if the read is unsound, any finer judgement drawn from it is unsound
too. B0 instead checks in code order; on the 94 frozen checkpoints no packet
triggers both classes, so the two orders cannot be told apart there.
"""

from .acl import pin_policy
from .canonical import exact_context, mapping_identity
from .judgment import Exact, Judgment, unavailable
from .materialize import materialize
from .schema import Packet
from .templates import MEMBERSHIP_TEMPLATES
from .templates import membership, resolvers, service_owners

_EVALUATORS = {
    "service_owners": service_owners.evaluate,
    "open_high_priority": membership.evaluate_list,
    "count_open_high_priority": membership.evaluate_count,
    "issue_resolvers": resolvers.evaluate,
}


def evaluate_packet(packet: Packet) -> Judgment:
    policy = pin_policy(packet)
    if policy is None:
        return Judgment(packet.id, unavailable("policy_view_unavailable"))
    if not packet.point.within_head(packet.committed_epoch):
        return Judgment(packet.id, unavailable("read_point_after_committed_head"))

    outcome, trace = _EVALUATORS[packet.query.template](packet, materialize(packet), policy)
    if not isinstance(outcome, Exact):
        return Judgment(packet.id, outcome, None, trace)
    # P-18: only membership templates pin a workflow mapping into their context.
    mapping = mapping_identity(packet) if packet.query.template in MEMBERSHIP_TEMPLATES else None
    return Judgment(packet.id, outcome, exact_context(packet, mapping), trace)


def evaluate_packets(packets: tuple[Packet, ...]) -> dict[str, Judgment]:
    return {packet.id: evaluate_packet(packet) for packet in packets}
