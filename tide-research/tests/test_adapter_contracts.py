import json
from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timedelta
from pathlib import Path
from random import Random

import pytest

from tide.evaluator import EvaluationFailure, ExactResult, ReadPolicy, evaluate
from tide.model import (
    AuthorizationContext,
    FactReference,
    FactVersion,
    Ownership,
    Principal,
    Snapshot,
    SnapshotPoint,
    SnapshotReader,
    SourceReference,
    TimeBasis,
)
from tide.templates import bind_query


FIXTURE = json.loads((Path(__file__).parent / "fixtures/ownership-v1.json").read_text(encoding="utf-8"))
TENANT = FIXTURE["tenant"]
QUERY = bind_query(FIXTURE["query"])
PRINCIPAL = Principal(TENANT, FIXTURE["principal_id"])
POINT = SnapshotPoint(datetime.fromisoformat("2026-01-10T00:00:00Z"), 6)


def load_fact(record):
    return FactVersion(
        key=FactReference(TENANT, record["fact_id"], record["version"]),
        fields=Ownership(**record["fields"]),
        valid_from=datetime.fromisoformat(record["valid_from"]),
        valid_to=None if record["valid_to"] is None else datetime.fromisoformat(record["valid_to"]),
        tx_from=record["tx_from"],
        tx_to=record["tx_to"],
        resource_id=record["resource_id"],
        source=SourceReference(**record["source"]),
        time_basis=TimeBasis(record["time_basis"]),
    )


def load_snapshot(*, tenant, query, point, complete=True):
    assert tenant == TENANT and query == QUERY
    return Snapshot(tenant, query, point, complete, tuple(map(load_fact, FIXTURE["facts"])),
                    snapshot_id=FIXTURE["snapshot_id"], committed_epoch=FIXTURE["committed_epoch"])


def fixture_policy(context, resource):
    assert context.principal == PRINCIPAL
    rules = FIXTURE["policies"].get(str(context.policy_epoch))
    if rules is None:
        raise RuntimeError("Policy view unavailable")
    return resource in rules["read_grants"] and resource not in rules["read_denies"]


def expected_shape(result):
    if isinstance(result, EvaluationFailure):
        return {"status": result.status}
    return {
        "status": result.status,
        "rows": [{"owner_id": row.owner_id, "witnesses": [
            [w.fact.tenant, w.fact.fact_id, w.fact.version, w.source.source_id, w.source.version]
            for w in row.witnesses
        ]} for row in result.rows],
    }


@pytest.mark.parametrize("case", FIXTURE["cases"], ids=lambda case: case["id"])
def test_synthetic_adapter_contract(case):
    point = SnapshotPoint(datetime.fromisoformat(case["valid_at"]), case["known_epoch"])
    authorization = AuthorizationContext(PRINCIPAL, case["policy_epoch"])

    def read_snapshot(*, tenant, query, point):
        return load_snapshot(tenant=tenant, query=query, point=point, complete=case.get("complete", True))

    reader: SnapshotReader = read_snapshot
    policy: ReadPolicy = fixture_policy
    snapshot = reader(tenant=authorization.principal.tenant, query=QUERY, point=point)
    result = evaluate(QUERY, snapshot, authorization, policy, requested_point=point)
    assert expected_shape(result) == case["expected"]
    if isinstance(result, ExactResult):
        assert (result.snapshot_id, result.point, result.authorization) == (snapshot.snapshot_id, point, authorization)


@pytest.fixture
def certified_snapshot():
    return load_snapshot(tenant=TENANT, query=QUERY, point=POINT)


@pytest.mark.parametrize("wrong_point", [
    replace(POINT, known_epoch=POINT.known_epoch - 1),
    replace(POINT, valid_at=POINT.valid_at - timedelta(microseconds=1)),
])
def test_reject_wrong_store_point_before_policy_lookup(certified_snapshot, wrong_point):
    def unexpected_lookup(*_):
        pytest.fail("Policy lookup attempted for a mismatched point")

    result = evaluate(QUERY, replace(certified_snapshot, point=wrong_point), AuthorizationContext(PRINCIPAL, 10),
                      unexpected_lookup, requested_point=POINT)
    assert result == EvaluationFailure("unavailable")


@pytest.mark.parametrize("bounds", [{"tx_from": 7}, {"tx_to": 7}])
def test_reject_uncommitted_fact_metadata_even_if_it_could_be_filtered(certified_snapshot, bounds):
    future_fact = replace(certified_snapshot.facts[-1], **bounds)
    mixed = replace(certified_snapshot, facts=(*certified_snapshot.facts[:-1], future_fact))
    assert evaluate(QUERY, mixed, AuthorizationContext(PRINCIPAL, 10), fixture_policy,
                    requested_point=POINT) == EvaluationFailure("unavailable")


def test_reject_overlapping_effective_versions_of_one_assertion(certified_snapshot):
    version = certified_snapshot.facts[2]
    corrupt = replace(version, key=replace(version.key, version="4"),
                      fields=replace(version.fields, owner_id="synthetic:other"))
    mixed = replace(certified_snapshot, facts=(*certified_snapshot.facts, corrupt))
    assert evaluate(QUERY, mixed, AuthorizationContext(PRINCIPAL, 10), fixture_policy,
                    requested_point=POINT) == EvaluationFailure("unavailable")
    denied_context = AuthorizationContext(PRINCIPAL, 12)
    assert evaluate(QUERY, mixed, denied_context, fixture_policy, requested_point=POINT) == evaluate(
        QUERY, certified_snapshot, denied_context, fixture_policy, requested_point=POINT
    )


def test_snapshot_copies_collection_and_validates_commit_identity(certified_snapshot):
    facts = list(certified_snapshot.facts)
    copied = replace(certified_snapshot, facts=facts)
    facts.clear()
    assert copied.facts == certified_snapshot.facts
    with pytest.raises(FrozenInstanceError):
        copied.facts[0].fields.owner_id = "synthetic:other"
    with pytest.raises(ValueError):
        replace(certified_snapshot, snapshot_id="")
    with pytest.raises(ValueError):
        replace(certified_snapshot, committed_epoch=True)
    with pytest.raises(ValueError):
        replace(certified_snapshot, complete=1)


def test_seeded_witness_permutations_duplicates_and_revocations(certified_snapshot):
    rng = Random(91417)
    example = certified_snapshot.facts[-1]
    context = AuthorizationContext(PRINCIPAL, 10)
    for _ in range(20):
        facts = [
            replace(example, key=replace(example.key, fact_id=f"synthetic:assignment-{index}"),
                    fields=replace(example.fields, owner_id=f"synthetic:owner-{rng.randrange(8)}"),
                    resource_id=f"fact:{index}")
            for index in range(30)
        ]
        revoked = {fact.resource_id for fact in rng.sample(facts, 10)}
        all_visible = evaluate(QUERY, replace(certified_snapshot, facts=tuple(facts)), context,
                               lambda *_: True, requested_point=POINT)
        assert isinstance(all_visible, ExactResult)

        with_duplicates = facts + rng.sample(facts, 5)
        rng.shuffle(with_duplicates)
        shuffled = replace(certified_snapshot, facts=tuple(with_duplicates))
        assert evaluate(QUERY, shuffled, context, lambda *_: True, requested_point=POINT) == all_visible

        filtered = evaluate(QUERY, shuffled, context, lambda _, resource: resource not in revoked,
                            requested_point=POINT)
        pruned = replace(certified_snapshot, facts=tuple(fact for fact in facts if fact.resource_id not in revoked))
        assert filtered == evaluate(QUERY, pruned, context, lambda *_: True, requested_point=POINT)
        assert isinstance(filtered, ExactResult)
        assert sum(len(row.witnesses) for row in filtered.rows) == 20
