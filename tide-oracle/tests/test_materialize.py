import random

from builders import fact, packet
from tide_oracle.materialize import materialize
from tide_oracle.schema import parse_packet


def keys(records):
    return sorted((record.fact_id, record.version, -1 if record.tx.end is None else record.tx.end) for record in records)


def test_without_events_facts_and_extra_facts_form_a_multiset():
    record = fact()
    parsed = parse_packet(packet(facts=[record, record], extra_facts=[fact("x")]))
    assert keys(materialize(parsed)) == [("f1", "1", -1), ("f1", "1", -1), ("x", "1", -1)]


def test_event_images_replace_earlier_records_with_the_same_identity():
    base = fact("i", "1", tx_from=1)
    closed = fact("i", "1", tx_from=1, tx_to=3)
    moved = fact("i", "2", tx_from=3)
    parsed = parse_packet(packet(facts=[base], events=[
        {"epoch": 3, "kind": "move", "version_images": [closed, moved]},
    ]))
    assert keys(materialize(parsed)) == [("i", "1", 3), ("i", "2", -1)]


def test_later_event_wins_for_the_same_identity():
    parsed = parse_packet(packet(facts=[fact("i", "1", tx_from=1)], events=[
        {"epoch": 2, "kind": "close", "version_images": [fact("i", "1", tx_from=1, tx_to=4)]},
        {"epoch": 4, "kind": "correct", "version_images": [fact("i", "1", tx_from=1, tx_to=5)]},
    ]))
    assert keys(materialize(parsed)) == [("i", "1", 5)]


def test_extra_facts_are_not_replaced_by_events():
    parsed = parse_packet(packet(extra_facts=[fact("i", "1", tx_from=1)], events=[
        {"epoch": 2, "kind": "close", "version_images": [fact("i", "1", tx_from=1, tx_to=2)]},
    ]))
    assert keys(materialize(parsed)) == [("i", "1", -1), ("i", "1", 2)]


def test_fact_order_does_not_change_the_materialized_set():
    records = [fact(str(n), tx_from=1 + n % 3) for n in range(8)] + [fact("3")]
    reference = materialize(parse_packet(packet(facts=records)))
    rng = random.Random(7)
    for _ in range(100):
        shuffled = records[:]
        rng.shuffle(shuffled)
        assert materialize(parse_packet(packet(facts=shuffled))) == reference
