"""Build the candidate fact multiset a packet describes.

Provisional decision P-05 (harness convention, not yet a written contract):

* Start from ``facts`` as a multiset (an identical duplicate delivery is kept;
  visibility later collapses identical copies and rejects conflicting ones).
* Apply ``events`` in ascending epoch order. When an event carries images for a
  version identity ``(tenant, fact_id, version)``, those images replace every
  earlier record with that identity ("last image wins").
* Append ``extra_facts`` unchanged.

The result is returned in canonical order so that downstream evaluation does not
depend on input order.
"""

from collections import defaultdict

from .schema import FactRecord, Packet


def _canonical_order(fact: FactRecord) -> tuple:
    return (fact.tenant, fact.fact_id, fact.version, fact.relation, repr(fact))


def materialize(packet: Packet) -> tuple[FactRecord, ...]:
    replaced: dict[tuple[str, str, str], list[FactRecord]] = {}
    for event in sorted(packet.events, key=lambda item: item.epoch):
        touched: dict[tuple[str, str, str], list[FactRecord]] = defaultdict(list)
        for image in event.version_images:
            touched[image.version_key].append(image)
        replaced.update(touched)
    base = [fact for fact in packet.facts if fact.version_key not in replaced]
    images = [image for group in replaced.values() for image in group]
    return tuple(sorted((*base, *images, *packet.extra_facts), key=_canonical_order))
