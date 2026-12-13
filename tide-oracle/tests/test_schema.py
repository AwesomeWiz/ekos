import hashlib
import json
import os
from collections import Counter
from pathlib import Path

import pytest

from builders import fact, issue_fields, packet
from tide_oracle.errors import OracleInputError, QueryBindingError
from tide_oracle.schema import parse_packet, parse_packets


def test_minimal_packet_parses_into_typed_records():
    parsed = parse_packet(packet(facts=[fact()]))
    assert parsed.principal.tenant == "t:alpha" and parsed.principal.principal_id == "p:reader"
    assert parsed.query.template == "service_owners" and parsed.query.value == "svc:payments"
    assert parsed.point.known_epoch == 6 and parsed.point.valid_at.utcoffset().total_seconds() == 0
    assert parsed.facts[0].version_key == ("t:alpha", "f1", "1")
    assert parsed.policy.read_grants == frozenset() and parsed.complete is True


@pytest.mark.parametrize("key", ["id", "tenant", "query", "policy", "facts", "events", "mapping", "complete"])
def test_missing_packet_key_is_rejected(key):
    data = packet()
    del data[key]
    with pytest.raises(OracleInputError, match="missing required key"):
        parse_packet(data)


def test_unknown_packet_key_is_rejected():
    with pytest.raises(OracleInputError, match="unknown key"):
        parse_packet(packet(expected={"status": "exact"}))


@pytest.mark.parametrize("version", [2, 0, True, "1"])
def test_only_schema_version_1_is_accepted(version):
    with pytest.raises(OracleInputError, match="schema_version"):
        parse_packet(packet(schema_version=version))


@pytest.mark.parametrize("field,value", [
    ("known_epoch", True), ("known_epoch", -1), ("known_epoch", 1.0),
    ("committed_epoch", "6"), ("policy_epoch", False),
])
def test_epochs_must_be_non_negative_integers_not_booleans(field, value):
    with pytest.raises(OracleInputError, match=field):
        parse_packet(packet(**{field: value}))


@pytest.mark.parametrize("value", [1, "true", None])
def test_complete_must_be_a_boolean(value):
    with pytest.raises(OracleInputError, match="complete"):
        parse_packet(packet(complete=value))


def test_valid_at_requires_an_explicit_offset():
    with pytest.raises(OracleInputError, match="offset"):
        parse_packet(packet(valid_at="2026-01-10T00:00:00"))


def test_null_policy_is_distinct_from_an_empty_policy():
    assert parse_packet(packet(policy=None)).policy is None
    empty = parse_packet(packet()).policy
    assert empty is not None and not empty.read_grants and not empty.read_denies


@pytest.mark.parametrize("query,code", [
    ({"template": "service_owners", "template_version": 1, "params": {}}, "invalid_query"),
    ({"template": "service_owners", "template_version": 1, "params": {"service_id": "s", "x": 1}}, "invalid_query"),
    ({"template": "service_owners", "template_version": 2, "params": {"service_id": "s"}}, "unsupported"),
    ({"template": "nope", "template_version": 1, "params": {"service_id": "s"}}, "unsupported"),
    ({"template": "service_owners", "template_version": True, "params": {"service_id": "s"}}, "invalid_query"),
    ({"template": "service_owners", "params": {"service_id": "s"}}, "invalid_query"),
    ({"template": "open_high_priority", "template_version": 1, "params": {"project_id": "jira:demo:issue:1"}}, "invalid_query"),
    ({"template": "issue_resolvers", "template_version": 1, "params": {"issue_id": "jira:demo:project:1"}}, "invalid_query"),
    ({"template": "issue_resolvers", "template_version": 1, "params": {"issue_id": "not-a-token"}}, "invalid_query"),
])
def test_query_binding_uses_c01_error_codes(query, code):
    with pytest.raises(QueryBindingError) as caught:
        parse_packet(packet(query=query))
    assert caught.value.code == code


def test_all_four_templates_bind():
    for template, params in [
        ("service_owners", {"service_id": "svc:x"}),
        ("open_high_priority", {"project_id": "jira:demo:project:100"}),
        ("count_open_high_priority", {"project_id": "github:demo:repository:41"}),
        ("issue_resolvers", {"issue_id": "github:demo:issue:7"}),
    ]:
        query = parse_packet(packet(query={"template": template, "template_version": 1, "params": params})).query
        assert query.template == template and query.value == next(iter(params.values()))


def test_fact_rejects_unknown_relation_and_unknown_field_keys():
    with pytest.raises(OracleInputError, match="relation"):
        parse_packet(packet(facts=[fact(relation="contributor")]))
    with pytest.raises(OracleInputError, match="unknown key"):
        parse_packet(packet(facts=[fact(fields={"service_id": "s", "owner_id": "o", "team": "x"})]))
    with pytest.raises(OracleInputError, match="unknown key"):
        parse_packet(packet(facts=[fact(confidence=0.9)]))


def test_fact_requires_tenant_even_in_extra_facts():
    record = fact()
    del record["tenant"]
    with pytest.raises(OracleInputError, match=r"extra_facts\[0\].*tenant"):
        parse_packet(packet(extra_facts=[record]))


@pytest.mark.parametrize("overrides,match", [
    ({"tx_from": 3, "tx_to": 3}, "positive width"),
    ({"tx_from": 4, "tx_to": 3}, "positive width"),
    ({"valid_from": "2026-01-02T00:00:00Z", "valid_to": "2026-01-02T00:00:00Z"}, "positive width"),
    ({"time_basis": "asserted"}, "time_basis"),
    ({"valid_from": "2026-01-02"}, "offset"),
])
def test_fact_interval_and_basis_validation(overrides, match):
    with pytest.raises(OracleInputError, match=match):
        parse_packet(packet(facts=[fact(**overrides)]))


def test_issue_value_states_are_strict():
    ok = issue_fields()
    parsed = parse_packet(packet(facts=[fact(relation="issue", fields=ok)])).facts[0].fields
    assert parsed.status.state == "known" and parsed.status.value == "OPEN" and parsed.priority.raw == "100"
    missing = dict(ok)
    del missing["priority"]
    assert parse_packet(packet(facts=[fact(relation="issue", fields=missing)])).facts[0].fields.priority.state == "missing"
    for bad in ({"state": "known", "raw": "1"}, {"state": "unknown", "raw": "1", "value": "OPEN"}, {"state": "guess"}):
        with pytest.raises(OracleInputError):
            parse_packet(packet(facts=[fact(relation="issue", fields={**ok, "status": bad})]))


def test_issue_record_kind_must_match_entity_kind():
    fields = issue_fields(issue="github:demo:pull_request:9", project="github:demo:repository:41")
    with pytest.raises(OracleInputError, match="kind"):
        parse_packet(packet(facts=[fact(relation="issue", fields=fields)]))
    fields["record_kind"] = "PULL_REQUEST"
    assert parse_packet(packet(facts=[fact(relation="issue", fields=fields)])).facts[0].fields.record_kind == "PULL_REQUEST"


def test_canonical_values_are_not_restricted_to_a_hardcoded_enum():
    fields = issue_fields(status=("s7", "TRIAGED"))
    assert parse_packet(packet(facts=[fact(relation="issue", fields=fields)])).facts[0].fields.status.value == "TRIAGED"


def test_join_relations_parse_with_typed_identities():
    records = [
        fact("l1", relation="resolves", fields={"issue_id": "jira:demo:issue:1", "commit_id": "github:demo:commit:41:aaaa"}),
        fact("c1", relation="commit_with_author", fields={"commit_id": "github:demo:commit:41:aaaa", "author_id": None}),
        fact("a1", relation="author", fields={"author_id": "github:demo:account:601"}),
    ]
    parsed = parse_packet(packet(facts=records)).facts
    assert parsed[0].fields.commit.repository == "41" and parsed[1].fields.author is None
    with pytest.raises(OracleInputError, match="kind"):
        parse_packet(packet(facts=[fact("a2", relation="author", fields={"author_id": "github:demo:issue:1"})]))


def test_additional_sources_are_normalized_and_exclude_the_primary():
    primary = {"source_id": "src:f1", "version": "1", "resource_id": "src-acl:f1:1"}
    extra = {"source_id": "src:z", "version": "2", "resource_id": "src-acl:z"}
    other = {"source_id": "src:a", "version": "1", "resource_id": "src-acl:a"}
    record = fact(source=primary, additional_sources=[extra, primary, other, extra],
                  additional_resources=["r:b", "r:a", "r:b"])
    parsed = parse_packet(packet(facts=[record])).facts[0]
    assert [source.source_id for source in parsed.additional_sources] == ["src:a", "src:z"]
    assert parsed.additional_resources == ("r:a", "r:b")


def test_events_must_be_ascending_and_not_after_the_head():
    image = fact(tx_from=2)
    with pytest.raises(OracleInputError, match="ascending"):
        parse_packet(packet(events=[{"epoch": 3, "kind": "insert", "version_images": [image]},
                                    {"epoch": 3, "kind": "insert", "version_images": [image]}]))
    with pytest.raises(OracleInputError, match="after the committed head"):
        parse_packet(packet(events=[{"epoch": 7, "kind": "insert", "version_images": [image]}]))


def test_mapping_requires_scope_token_and_string_tables():
    mapping = {"scope": "jira:demo:project:100", "revision": "rev@1", "status": {"1": "OPEN"}, "priority": {"100": "HIGH"}}
    parsed = parse_packet(packet(mapping=mapping)).mapping
    assert parsed.scope.token == "jira:demo:project:100" and parsed.status_map() == {"1": "OPEN"}
    with pytest.raises(OracleInputError, match="kind"):
        parse_packet(packet(mapping={**mapping, "scope": "jira:demo:issue:1"}))
    with pytest.raises(OracleInputError):
        parse_packet(packet(mapping={**mapping, "priority": ["HIGH"]}))


def test_packet_list_requires_unique_ids():
    with pytest.raises(OracleInputError, match="duplicate checkpoint id"):
        parse_packets([packet(), packet()])
    assert len(parse_packets([packet(id="a"), packet(id="b")])) == 2


def test_error_messages_do_not_echo_fact_payloads():
    secret = "confidential-owner-name"
    with pytest.raises(OracleInputError) as caught:
        parse_packet(packet(facts=[fact(fields={"service_id": "s", "owner_id": secret, "x": 1})]))
    assert secret not in str(caught.value)


# --------------------------------------------------------------------------- opt-in frozen data checks

FROZEN_FIXTURE_SHA256 = {
    # From tide-research/benchmarks/integration/results/r8-frozen-inputs.json at origin/abhishikth-phase-2 bedaa51.
    "at01-replay-v1.json": "e97b67086bb1bc19f4b05c70af1bbd6dbf56aba2ac15ebea224db6b3551b37bb",
    "issues-list-count-proposed-v1.json": "a3c3bf6afac3499dd0f16c412e14a64b85b6131715908fe56a9d344d04a570f8",
    "issues-resolvers-proposed-v1.json": "cef1360da68e7168c8a50bd031dc1fca69da655260750f0aff12a1a8856bd812",
    "ownership-v1.json": "60637045c7c34f78ce5c33eed07513fbbfca985d16ef259aed6740fd9df09a51",
}


@pytest.mark.skipif(not os.environ.get("TIDE_RESEARCH_FIXTURES"), reason="set TIDE_RESEARCH_FIXTURES to the fixtures directory")
def test_frozen_at01_fixture_files_are_unmodified():
    directory = Path(os.environ["TIDE_RESEARCH_FIXTURES"])
    for name, expected in FROZEN_FIXTURE_SHA256.items():
        assert hashlib.sha256((directory / name).read_bytes()).hexdigest() == expected, name


@pytest.mark.skipif(not os.environ.get("TIDE_AT01_PACKETS"), reason="set TIDE_AT01_PACKETS to an exported AT01 stdin document")
def test_all_94_at01_packets_parse():
    document = json.loads(Path(os.environ["TIDE_AT01_PACKETS"]).read_text(encoding="utf-8"))
    packets = parse_packets(document)
    assert len(packets) == 94
    assert Counter(p.query.template for p in packets) == {
        "service_owners": 11, "open_high_priority": 33, "count_open_high_priority": 33, "issue_resolvers": 17}
