import pytest

from builders import fact, packet
from tide_oracle.canonical import canonical_json, exact_context, fact_reference, mapping_digest, mapping_identity
from tide_oracle.judgment import Exact, Judgment, Status, insufficient, unavailable
from tide_oracle.schema import parse_packet

MAPPING = {"scope": "jira:demo:project:100", "revision": "synthetic:jira-demo@1",
           "status": {"1": "OPEN", "9": "CLOSED"}, "priority": {"100": "HIGH", "300": "LOW"}}


def test_fact_reference_without_additional_sources():
    record = parse_packet(packet(facts=[fact()])).facts[0]
    assert fact_reference(record) == ["t:alpha", "f1", "1", "src:f1", "1"]


def test_fact_reference_with_additional_sources():
    record = parse_packet(packet(facts=[fact(additional_sources=[
        {"source_id": "s:b", "version": "2", "resource_id": "r:b"},
        {"source_id": "s:a", "version": "1", "resource_id": "r:a"},
    ])])).facts[0]
    assert fact_reference(record) == ["t:alpha", "f1", "1", "src:f1", "1", [["s:a", "1"], ["s:b", "2"]]]


def test_mapping_digest_matches_the_published_at01_value():
    # Digest observed in the AT01 comparator context for the frozen jira-demo mapping (tenant synthetic:alpha).
    parsed = parse_packet(packet(tenant="synthetic:alpha", mapping=MAPPING))
    assert mapping_digest("synthetic:alpha", parsed.mapping) == \
        "d3e0d30647b12821967c034e52a9cd4468bfb10584b292312ec64b57794417e1"


def test_mapping_digest_ignores_table_order_but_not_content():
    reordered = {**MAPPING, "status": {"9": "CLOSED", "1": "OPEN"}}
    changed = {**MAPPING, "status": {"1": "OPEN", "9": "OPEN"}}
    digest = lambda m: mapping_digest("synthetic:alpha", parse_packet(packet(mapping=m)).mapping)
    assert digest(reordered) == digest(MAPPING) != digest(changed)
    assert mapping_digest("other", parse_packet(packet(mapping=MAPPING)).mapping) != digest(MAPPING)


def test_exact_context_shape():
    parsed = parse_packet(packet(valid_at="2026-01-10T00:00:00Z", mapping=MAPPING))
    assert exact_context(parsed, mapping_identity(parsed)) == {
        "tenant": "t:alpha", "principal_id": "p:reader", "valid_at": "2026-01-10T00:00:00+00:00",
        "known_epoch": 6, "policy_epoch": 10, "snapshot_label": "ledger@6",
        "mapping": {"revision": "synthetic:jira-demo@1", "digest": mapping_digest("t:alpha", parsed.mapping)},
    }
    assert mapping_identity(parse_packet(packet())) is None


def test_canonical_json_is_stable():
    assert canonical_json({"b": [1, True], "a": "é"}) == '{"a":"\\u00e9","b":[1,true]}'


def test_exact_empty_is_distinct_from_insufficient_data_and_unavailable():
    context = {"tenant": "t"}
    empty = Judgment("c", Exact({"rows": []}), context)
    assert empty.outcome.is_empty
    assert empty.wire() == {"result": {"status": "exact", "rows": []}, "context": context}
    assert Judgment("c", insufficient("coverage")).wire() == {"result": {"status": "insufficient_data"}, "context": None}
    assert Judgment("c", unavailable("policy")).wire() == {"result": {"status": "unavailable"}, "context": None}
    count_zero = Judgment("c", Exact({"visible_count": 0, "evidence": []}), context)
    assert count_zero.outcome.is_empty and count_zero.wire()["result"]["visible_count"] == 0


def test_judgment_invariants():
    with pytest.raises(ValueError, match="requires its read context"):
        Judgment("c", Exact({"rows": []}))
    with pytest.raises(ValueError, match="no context"):
        Judgment("c", insufficient("x"), {"tenant": "t"})
    with pytest.raises(ValueError):
        insufficient("x").__class__(Status.EXACT, "x")


def test_internal_reasons_never_reach_the_wire():
    wire = Judgment("c", insufficient("hidden-partition-p7")).wire()
    assert "hidden-partition-p7" not in canonical_json(wire)
