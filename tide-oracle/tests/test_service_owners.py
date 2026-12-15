"""service_owners v1. Every expectation below is derived by hand from the template semantics."""

from builders import owner, ref, result, run, scenario


def test_certified_empty_scope_is_exact_and_empty():
    assert result(scenario("service_owners", [])) == {"status": "exact", "rows": []}


def test_other_services_do_not_contribute():
    records = [owner("o1", "user:alice", service="svc:search")]
    assert result(scenario("service_owners", records)) == {"status": "exact", "rows": []}


def test_single_owner_with_context():
    records = [owner("o1", "user:alice")]
    wire = run(scenario("service_owners", records))
    assert wire["result"] == {"status": "exact", "rows": [{"owner_id": "user:alice", "witnesses": [ref(records[0])]}]}
    assert wire["context"] == {"tenant": "t:alpha", "principal_id": "p:reader", "valid_at": "2026-01-10T00:00:00+00:00",
                               "known_epoch": 6, "policy_epoch": 10, "snapshot_label": "ledger@6", "mapping": None}


def test_same_owner_from_two_assertions_keeps_both_witnesses():
    a, b = owner("o2", "user:alice"), owner("o1", "user:alice")
    assert result(scenario("service_owners", [a, b]))["rows"] == [
        {"owner_id": "user:alice", "witnesses": [ref(b), ref(a)]}]  # ordered by fact version identity


def test_competing_owners_are_both_returned_not_suppressed():
    a, b = owner("o1", "user:bob"), owner("o2", "user:alice")
    rows = result(scenario("service_owners", [a, b]))["rows"]
    assert [row["owner_id"] for row in rows] == ["user:alice", "user:bob"]


def test_hidden_competing_owner_is_not_revealed():
    a, b = owner("o1", "user:alice"), owner("o2", "user:bob", resource_id="acl:restricted")
    rows = result(scenario("service_owners", [a, b], denies=["acl:restricted"]))["rows"]
    assert rows == [{"owner_id": "user:alice", "witnesses": [ref(a)]}]


def test_revoked_source_hides_only_that_witness():
    a, b = owner("o1", "user:alice"), owner("o2", "user:alice")
    rows = result(scenario("service_owners", [a, b], denies=[a["source"]["resource_id"]]))["rows"]
    assert rows == [{"owner_id": "user:alice", "witnesses": [ref(b)]}]


def test_all_witnesses_revoked_gives_exact_empty_not_insufficient():
    a = owner("o1", "user:alice")
    assert result(scenario("service_owners", [a], denies=[a["resource_id"]])) == {"status": "exact", "rows": []}


def test_bitemporal_selection():
    old = owner("o1", "user:alice", valid_to="2026-01-05T00:00:00Z")
    new = owner("o2", "user:bob", valid_from="2026-01-05T00:00:00Z")
    late = owner("o3", "user:carol", tx_from=5)
    packet = scenario("service_owners", [old, new, late], known_epoch=4)
    assert [row["owner_id"] for row in result(packet)["rows"]] == ["user:bob"]
    packet = scenario("service_owners", [old, new, late], known_epoch=5, valid_at="2026-01-04T00:00:00Z")
    assert [row["owner_id"] for row in result(packet)["rows"]] == ["user:alice", "user:carol"]


def test_observed_assertion_withholds_exactness():
    records = [owner("o1", "user:alice"), owner("o2", "user:bob", time_basis="observed")]
    assert result(scenario("service_owners", records)) == {"status": "insufficient_data"}


def test_hidden_observed_assertion_has_no_effect():
    seen, hidden = owner("o1", "user:alice"), owner("o2", "user:bob", time_basis="observed", resource_id="acl:x")
    assert result(scenario("service_owners", [seen, hidden], denies=["acl:x"]))["status"] == "exact"


def test_uncertified_coverage_is_insufficient_and_has_no_context():
    wire = run(scenario("service_owners", [owner("o1", "user:alice")], complete=False))
    assert wire == {"result": {"status": "insufficient_data"}, "context": None}


def test_missing_policy_view_and_future_read_point_are_unavailable():
    assert result(scenario("service_owners", [], policy=None)) == {"status": "unavailable"}
    assert result(scenario("service_owners", [], known_epoch=7, committed_epoch=6)) == {"status": "unavailable"}


def test_precedence_unavailable_dominates_insufficient():
    # P-17: an unsound read cannot support even an insufficient-data judgement.
    packet = scenario("service_owners", [owner("o1", "user:alice")], complete=False, known_epoch=7, committed_epoch=6)
    assert result(packet) == {"status": "unavailable"}
    packet = scenario("service_owners", [owner("o1", "user:alice", tx_from=7)], complete=False, committed_epoch=6)
    assert result(packet) == {"status": "unavailable"}
