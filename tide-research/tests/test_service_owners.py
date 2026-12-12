import json
from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timedelta, timezone
from itertools import permutations

import pytest

from tide.evaluator import EvaluationFailure, ExactResult, evaluate as evaluate_at_point
from tide.model import (
    AuthorizationContext,
    FactReference,
    FactVersion,
    Ownership,
    Principal,
    ServiceOwnersQuery,
    Snapshot,
    SnapshotPoint,
    SourceReference,
    TimeBasis,
)
from tide.templates import QueryBindingError, bind_query


START = datetime(2026, 12, 9, tzinfo=timezone.utc)
BOUNDARY = START + timedelta(days=1)
QUERY = ServiceOwnersQuery("registry:payments")
AUTH = AuthorizationContext(Principal("tenant-a", "reader"), policy_epoch=10)


def ownership(fact_id, owner="directory:alice"):
    return FactVersion(
        key=FactReference("tenant-a", fact_id, "1"),
        fields=Ownership(QUERY.service_id, owner),
        valid_from=START,
        valid_to=None,
        tx_from=1,
        tx_to=None,
        resource_id=f"row:{fact_id}",
        source=SourceReference(f"registry:{fact_id}", "source-v1", f"source:{fact_id}"),
        time_basis=TimeBasis.EFFECTIVE,
    )


def snapshot(*facts, valid_at=START, known_epoch=1, complete=True):
    return Snapshot("tenant-a", QUERY, SnapshotPoint(valid_at, known_epoch), complete, facts,
                    snapshot_id="fixture:ownership", committed_epoch=3)


def evaluate(query, store_snapshot, authorization, can_read):
    return evaluate_at_point(query, store_snapshot, authorization, can_read, requested_point=store_snapshot.point)


def policy(*facts, denied=()):
    grants = {resource for fact in facts for resource in (fact.resource_id, fact.source.resource_id)}

    def can_read(context, resource):
        assert context.principal == AUTH.principal
        return resource in grants and resource not in denied

    return can_read


def owner_ids(result):
    assert isinstance(result, ExactResult)
    return tuple(row.owner_id for row in result.rows)


def test_canonical_query_round_trip_preserves_exact_id():
    original = ServiceOwnersQuery("Registry:Payments")
    assert bind_query(json.loads(json.dumps(original.to_payload()))) == original
    assert original != QUERY
    assert hash(bind_query(original.to_payload())) == hash(original)
    with pytest.raises(FrozenInstanceError):
        original.service_id = "anything"


@pytest.mark.parametrize("overrides", [
    {"template": 1}, {"template_version": True}, {"params": {}}, {"params": []},
    {"params": {"service_id": 1}}, {"params": {"service_id": " registry:payments"}},
    {"params": {"service_id": ""}}, {"params": {"service_id": "registry:pay\nments"}},
    {"params": {"service_id": "registry:payments", "principal": "admin"}}, {"principal": "admin"},
])
def test_invalid_structured_queries(overrides):
    with pytest.raises(QueryBindingError) as error:
        bind_query({**QUERY.to_payload(), **overrides})
    assert error.value.code == "invalid_query"


@pytest.mark.parametrize("template,version", [
    ("open_high_priority", 2), ("count_open_high_priority", 2), ("issue_resolvers", 2),
    ("MATCH (n) RETURN n", 1), ("service_owners", 2),
])
def test_unsupported_templates_and_versions(template, version):
    with pytest.raises(QueryBindingError) as error:
        bind_query({**QUERY.to_payload(), "template": template, "template_version": version})
    assert error.value.code == "unsupported"
    assert template not in str(error.value)


def test_set_projection_preserves_alternative_and_conflicting_witnesses():
    first = ownership("fact:a")
    second = ownership("fact:b")
    other = ownership("fact:c", "directory:bob")
    unrelated = replace(ownership("fact:d"), fields=Ownership("registry:shipping", "directory:carol"))
    facts = (other, second, first, unrelated)
    expected = evaluate(QUERY, snapshot(*facts), AUTH, policy(*facts))
    assert owner_ids(expected) == ("directory:alice", "directory:bob")
    assert tuple(w.fact for w in expected.rows[0].witnesses) == (first.key, second.key)
    assert tuple(w.source for w in expected.rows[0].witnesses) == (first.source, second.source)
    for order in permutations(facts):
        assert evaluate(QUERY, snapshot(*order), AUTH, policy(*facts)) == expected
    assert evaluate(QUERY, snapshot(*facts, first), AUTH, policy(*facts)) == expected


@pytest.mark.parametrize("valid_at,known_epoch,expected", [
    (START - timedelta(seconds=1), 1, ()),
    (START, 0, ()),
    (START, 1, ("directory:alice",)),
    (BOUNDARY, 1, ("directory:alice",)),
    (BOUNDARY, 2, ()),
    (BOUNDARY - timedelta(microseconds=1), 2, ("directory:alice",)),
    (BOUNDARY - timedelta(microseconds=1), 3, ("directory:bob",)),
    (BOUNDARY, 3, ("directory:bob",)),
])
def test_temporal_closure_and_retroactive_correction(valid_at, known_epoch, expected):
    original = replace(ownership("fact:a"), tx_to=2)
    closed = replace(original, key=replace(original.key, version="2"), valid_to=BOUNDARY, tx_from=2, tx_to=3)
    corrected = replace(original, key=replace(original.key, version="3"), tx_from=3, tx_to=None,
                        fields=Ownership(QUERY.service_id, "directory:bob"))
    facts = (original, closed, corrected)
    result = evaluate(QUERY, snapshot(*facts, valid_at=valid_at, known_epoch=known_epoch), AUTH, policy(*facts))
    assert owner_ids(result) == expected


def test_current_acl_filters_history_and_both_fact_and_provenance_resources():
    allowed = ownership("fact:a")
    revoked = ownership("fact:b", "directory:bob")
    sealed_source = ownership("fact:c", "directory:carol")
    ungranted = ownership("fact:d", "directory:dana")
    historical = snapshot(allowed, revoked, sealed_source, ungranted, known_epoch=1)
    assert owner_ids(evaluate(QUERY, historical, AUTH, policy(allowed, revoked, sealed_source))) == (
        "directory:alice", "directory:bob", "directory:carol",
    )

    current = replace(AUTH, policy_epoch=11)
    authorize = policy(allowed, revoked, sealed_source, denied=(revoked.resource_id, sealed_source.source.resource_id))

    def current_policy(context, resource):
        assert context.policy_epoch == 11
        return authorize(context, resource)

    result = evaluate(QUERY, historical, current, current_policy)
    assert owner_ids(result) == ("directory:alice",)
    assert result.authorization == current
    assert tuple(w.source for w in result.rows[0].witnesses) == (allowed.source,)


def test_foreign_tenant_duplicate_never_reaches_policy():
    local = ownership("fact:a")
    foreign = replace(local, key=replace(local.key, tenant="tenant-b"),
                      fields=Ownership(QUERY.service_id, "directory:secret"), resource_id="foreign")

    def can_read(context, resource):
        assert resource != foreign.resource_id
        return True

    result = evaluate(QUERY, snapshot(local, foreign), AUTH, can_read)
    assert owner_ids(result) == ("directory:alice",)
    assert owner_ids(evaluate(QUERY, snapshot(foreign), AUTH, can_read)) == ()


def test_revoking_a_witness_preserves_an_independently_supported_owner():
    first, second = ownership("fact:a"), ownership("fact:b")
    result = evaluate(QUERY, snapshot(first, second), AUTH, policy(second))
    assert owner_ids(result) == ("directory:alice",)
    assert tuple(w.fact for w in result.rows[0].witnesses) == (second.key,)


def test_exact_empty_distinct_from_a_missing_or_unrelated_scope():
    empty = evaluate(QUERY, snapshot(), AUTH, policy())
    assert owner_ids(empty) == ()
    assert evaluate(QUERY, snapshot(ownership("fact:hidden")), AUTH, policy()) == empty

    def unexpected_lookup(*_):
        pytest.fail("Policy lookup attempted against an uncertified scope.")

    assert evaluate(QUERY, snapshot(ownership("fact:a"), complete=False), AUTH, unexpected_lookup) == EvaluationFailure(
        "insufficient_data"
    )
    assert evaluate(ServiceOwnersQuery("registry:other"), snapshot(), AUTH, unexpected_lookup) == EvaluationFailure(
        "insufficient_data"
    )
    assert evaluate(QUERY, replace(snapshot(), tenant="tenant-b"), AUTH, policy()) == EvaluationFailure(
        "insufficient_data"
    )


def test_observation_time_cannot_establish_effective_ownership():
    exact = ownership("fact:a")
    observed = replace(ownership("fact:b"), time_basis=TimeBasis.OBSERVED, valid_from=BOUNDARY)
    assert not observed.effective_at(BOUNDARY)
    assert evaluate(QUERY, snapshot(exact, observed), AUTH, policy(exact, observed)) == EvaluationFailure(
        "insufficient_data"
    )
    assert owner_ids(evaluate(QUERY, snapshot(exact, observed), AUTH, policy(exact))) == ("directory:alice",)


def test_policy_failure_discards_partial_evidence():
    first, second = ownership("fact:a"), ownership("fact:b")

    def fails_on_second(context, resource):
        if resource == second.source.resource_id:
            raise RuntimeError("private provider details")
        return True

    assert evaluate(QUERY, snapshot(first, second), AUTH, fails_on_second) == EvaluationFailure("unavailable")
    assert evaluate(QUERY, snapshot(first, second), AUTH, lambda *_: None) == EvaluationFailure("unavailable")


def test_utc_normalization_and_rejection_of_invalid_intervals_and_fact_identity():
    offset = timezone(timedelta(hours=5, minutes=30))
    assert SnapshotPoint(START.astimezone(offset), 1) == SnapshotPoint(START, 1)
    assert SnapshotPoint(START.astimezone(offset), 1).valid_at.tzinfo is timezone.utc
    fact = ownership("fact:a")
    with pytest.raises(ValueError):
        SnapshotPoint(START.replace(tzinfo=None), 1)
    with pytest.raises(ValueError):
        SnapshotPoint(START, False)
    with pytest.raises(ValueError):
        replace(fact, valid_to=START)
    with pytest.raises(ValueError):
        replace(fact, tx_to=fact.tx_from)
    with pytest.raises(ValueError):
        replace(fact, source=None)
    conflict = replace(fact, fields=Ownership(QUERY.service_id, "directory:other"))
    mixed = snapshot(fact, conflict)
    assert evaluate(QUERY, mixed, AUTH, policy(fact)) == EvaluationFailure("unavailable")
    assert owner_ids(evaluate(QUERY, mixed, AUTH, policy())) == ()
