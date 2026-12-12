import pytest

from builders import fact, packet
from tide_oracle.acl import Decision, PinnedPolicy, combine, fact_decision, pin_policy, required_resources
from tide_oracle.identity import Principal
from tide_oracle.schema import parse_packet

READER = Principal("t:alpha", "p:reader")


def policy(grants=(), denies=()):
    return PinnedPolicy(READER, 10, frozenset(grants), frozenset(denies))


def parsed_fact(**overrides):
    return parse_packet(packet(facts=[fact(**overrides)])).facts[0]


def test_default_deny():
    assert policy().decide(READER, "acl:f1") is Decision.DENY


def test_explicit_grant_allows():
    assert policy(grants=["acl:f1"]).decide(READER, "acl:f1") is Decision.ALLOW


def test_explicit_deny_overrides_grant():
    assert policy(grants=["acl:f1"], denies=["acl:f1"]).decide(READER, "acl:f1") is Decision.DENY


def test_policy_view_is_bound_to_its_principal():
    with pytest.raises(ValueError, match="different principal"):
        policy(grants=["r"]).decide(Principal("t:alpha", "p:other"), "r")


def test_required_resources_cover_fact_source_and_supporting_provenance():
    record = parsed_fact(additional_resources=["r:extra"],
                         additional_sources=[{"source_id": "s:2", "version": "1", "resource_id": "src-acl:s2"}])
    assert required_resources(record) == {"acl:f1", "src-acl:f1:1", "r:extra", "src-acl:s2"}


@pytest.mark.parametrize("missing", ["acl:f1", "src-acl:f1:1", "r:extra", "src-acl:s2"])
def test_a_fact_needs_every_required_resource(missing):
    record = parsed_fact(additional_resources=["r:extra"],
                         additional_sources=[{"source_id": "s:2", "version": "1", "resource_id": "src-acl:s2"}])
    everything = required_resources(record)
    assert fact_decision(policy(grants=everything), READER, record) is Decision.ALLOW
    assert fact_decision(policy(grants=everything - {missing}), READER, record) is Decision.DENY
    assert fact_decision(policy(grants=everything, denies=[missing]), READER, record) is Decision.DENY


def test_revoking_only_the_source_hides_the_fact():
    record = parsed_fact()
    assert fact_decision(policy(grants=["acl:f1", "src-acl:f1:1"], denies=["src-acl:f1:1"]), READER, record) is Decision.DENY


@pytest.mark.parametrize("decisions,expected", [
    ([Decision.ALLOW, Decision.ALLOW], Decision.ALLOW),
    ([Decision.ALLOW, Decision.DENY], Decision.DENY),
    ([Decision.INDETERMINATE, Decision.ALLOW], Decision.INDETERMINATE),
    ([Decision.INDETERMINATE, Decision.DENY], Decision.DENY),
    ([Decision.DENY, Decision.INDETERMINATE], Decision.DENY),
    ([], Decision.DENY),
])
def test_combination_rule(decisions, expected):
    assert combine(decisions) is expected
    assert combine(list(reversed(decisions))) is expected


def test_pin_policy_null_means_unavailable_view():
    assert pin_policy(parse_packet(packet(policy=None))) is None
    pinned = pin_policy(parse_packet(packet(policy={"read_grants": ["a"], "read_denies": ["b"]})))
    assert pinned.principal == READER and pinned.policy_epoch == 10
    assert pinned.read_grants == {"a"} and pinned.read_denies == {"b"}
