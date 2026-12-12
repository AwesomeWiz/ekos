import itertools
import random

from builders import fact, grants_for, packet
from tide_oracle.acl import Decision, PinnedPolicy, pin_policy
from tide_oracle.schema import parse_packet
from tide_oracle.visibility import Visible, VisibilityUnavailable, visible_facts


def evaluate(records, *, grants=None, denies=(), valid_at="2026-01-10T00:00:00Z", known_epoch=6, head=6):
    grants = grants_for(*records) if grants is None else grants
    parsed = parse_packet(packet(facts=records, valid_at=valid_at, known_epoch=known_epoch, committed_epoch=head,
                                 policy={"read_grants": list(grants), "read_denies": list(denies)}))
    return visible_facts(parsed.facts, parsed.point, parsed.committed_epoch, parsed.principal, pin_policy(parsed))


def ids(outcome):
    assert isinstance(outcome, Visible), outcome
    return [f"{record.fact_id}/{record.version}" for record in outcome.facts]


def test_tenant_equality_excludes_other_tenants_even_when_granted():
    outcome = evaluate([fact("mine"), fact("theirs", tenant="t:beta")])
    assert ids(outcome) == ["mine/1"]
    assert [hidden.reason for hidden in outcome.hidden] == ["other_tenant"]


def test_transaction_time_selects_versions_known_at_k():
    v1 = fact("f", "1", tx_from=2, tx_to=5)
    v2 = fact("f", "2", tx_from=5)
    assert ids(evaluate([v1, v2], known_epoch=4)) == ["f/1"]
    assert ids(evaluate([v1, v2], known_epoch=5)) == ["f/2"]
    assert ids(evaluate([v1, v2], known_epoch=1)) == []


def test_valid_time_is_half_open_for_effective_facts():
    record = fact(valid_from="2026-01-01T00:00:00Z", valid_to="2026-01-10T00:00:00Z")
    assert ids(evaluate([record], valid_at="2026-01-09T23:59:59Z")) == ["f1/1"]
    assert ids(evaluate([record], valid_at="2026-01-10T00:00:00Z")) == []
    assert ids(evaluate([record], valid_at="2026-01-01T00:00:00Z")) == ["f1/1"]


def test_observed_facts_are_not_filtered_on_valid_time():
    record = fact(time_basis="observed", valid_from="2026-02-01T00:00:00Z")
    assert ids(evaluate([record], valid_at="2026-01-10T00:00:00Z")) == ["f1/1"]


def test_denied_versions_are_hidden_not_failed():
    record = fact()
    outcome = evaluate([record], denies=[record["source"]["resource_id"]])
    assert ids(outcome) == [] and [hidden.reason for hidden in outcome.hidden] == ["denied"]


def test_readable_uncommitted_version_makes_the_read_unavailable():
    assert evaluate([fact(tx_from=7)], head=6) == VisibilityUnavailable("uncommitted_version")
    assert evaluate([fact(tx_from=2, tx_to=7)], head=6) == VisibilityUnavailable("uncommitted_version")


def test_denied_uncommitted_version_does_not_leak_through_a_failure():
    record = fact(tx_from=7)
    assert ids(evaluate([record], grants=[], head=6)) == []


def test_uncommitted_version_counts_even_outside_the_read_window():
    # A version that may still change cannot be ruled out of the answer.
    assert evaluate([fact(tx_from=2, tx_to=8, valid_from="2026-03-01T00:00:00Z")], head=6) == \
        VisibilityUnavailable("uncommitted_version")


def test_identical_duplicate_delivery_collapses():
    record = fact()
    assert ids(evaluate([record, dict(record)])) == ["f1/1"]


def test_conflicting_copies_of_one_version_are_unavailable():
    a = fact(fields={"service_id": "svc:payments", "owner_id": "user:alice"})
    b = fact(fields={"service_id": "svc:payments", "owner_id": "user:bob"})
    assert evaluate([a, b]) == VisibilityUnavailable("conflicting_version_copies")


def test_conflicting_copy_hidden_by_acl_does_not_cause_failure():
    a = fact(resource_id="acl:a")
    b = fact(resource_id="acl:b", fields={"service_id": "svc:payments", "owner_id": "user:bob"})
    assert ids(evaluate([a, b], grants=grants_for(a))) == ["f1/1"]


def test_two_visible_effective_versions_of_one_fact_are_unavailable():
    records = [fact("f", "1", tx_from=1), fact("f", "2", tx_from=1)]
    assert evaluate(records) == VisibilityUnavailable("overlapping_effective_versions")


def test_two_observed_versions_of_one_fact_are_allowed():
    records = [fact("f", "1", time_basis="observed"), fact("f", "2", time_basis="observed")]
    assert ids(evaluate(records)) == ["f/1", "f/2"]


def test_same_fact_id_in_two_tenants_is_not_an_overlap():
    records = [fact("f", "1"), fact("f", "2", tenant="t:beta")]
    assert ids(evaluate(records)) == ["f/1"]


def test_indeterminate_policy_decision_makes_read_unavailable():
    parsed = parse_packet(packet(facts=[fact()]))

    class Outage(PinnedPolicy):
        __slots__ = ()

        def decide(self, principal, resource):
            return Decision.INDETERMINATE

    base = pin_policy(parsed)
    outage = Outage(base.principal, base.policy_epoch, base.read_grants, base.read_denies)
    assert visible_facts(parsed.facts, parsed.point, 6, parsed.principal, outage) == \
        VisibilityUnavailable("acl_indeterminate")


def _scenario():
    return [
        fact("a", "1", tx_from=1, tx_to=4),
        fact("a", "2", tx_from=4),
        fact("b", "1", valid_to="2026-01-05T00:00:00Z"),
        fact("c", "1", time_basis="observed"),
        fact("d", "1", tenant="t:beta"),
        fact("e", "1", resource_id="acl:secret"),
        fact("a", "2", tx_from=4),  # duplicate delivery
    ]


def test_input_order_never_changes_visibility():
    records = _scenario()
    grants = [g for g in grants_for(*records) if g != "acl:secret"]
    reference = evaluate(records, grants=grants)
    assert ids(reference) == ["a/2", "c/1"]
    for permutation in itertools.islice(itertools.permutations(records), 0, 5040, 7):
        assert evaluate(list(permutation), grants=grants) == reference


def test_input_order_never_changes_failure_outcomes():
    records = _scenario() + [fact("z", "1", tx_from=9)]
    grants = grants_for(*records)
    rng = random.Random(20261212)
    for _ in range(200):
        shuffled = records[:]
        rng.shuffle(shuffled)
        assert evaluate(shuffled, grants=grants, head=6) == VisibilityUnavailable("uncommitted_version")
