import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event
from unittest.mock import patch

import pytest

from tide.model import Principal
from tide.policy import ReadRule, TenantPolicy
from tide.resolver import EvidenceResolver
from test_service_owners import AUTH, QUERY, START, BOUNDARY, ownership, snapshot


def setup():
    fact = replace(ownership("one"), additional_resources=("edge",), valid_to=BOUNDARY)
    view = snapshot(fact)
    principal = AUTH.principal
    resolver = EvidenceResolver(principal.tenant)
    resolver.replace_snapshots(0, (view,))
    rules = frozenset(ReadRule(resource, "reader-role", True, True)
                      for resource in (fact.resource_id, fact.source.resource_id, "edge"))
    policy = TenantPolicy(principal.tenant, frozenset({(principal.principal_id, "reader-role")}), rules)
    resolver.replace_policy(0, policy)
    return resolver, principal, view, policy


def test_reuse_revocation_grant_and_authority_loss():
    resolver, subject, view, policy = setup()
    def read():
        return json.loads(resolver.resolve(subject, QUERY, view.point))
    assert read()["rows"][0]["sources"] == [{"id": "registry:one", "version": "source-v1"}]
    with patch("tide.resolver.evaluate", side_effect=AssertionError("expected reuse")):
        assert read()["rows"][0]["owner_id"] == "directory:alice"
    deny = ReadRule("edge", subject.principal_id, False, False)
    resolver.replace_policy(1, replace(policy, rules=policy.rules | {deny}))
    assert read() == {"status": "exact", "rows": []}
    resolver.replace_policy(2, policy)
    assert read()["rows"]
    resolver.replace_policy(3, None)
    assert read() == {"status": "unavailable"}
    with pytest.raises(ValueError):
        resolver.replace_policy(2, policy)


def test_fixed_point_and_subject_isolation():
    resolver, subject, view, policy = setup()
    expired = replace(view, point=replace(view.point, valid_at=BOUNDARY))
    resolver.replace_snapshots(1, (view, expired))
    assert json.loads(resolver.resolve(subject, QUERY, expired.point))["rows"] == []
    assert json.loads(resolver.resolve(subject, QUERY, view.point))["rows"]
    assert json.loads(resolver.resolve(Principal(subject.tenant, "other"), QUERY, view.point))["rows"] == []
    assert json.loads(resolver.resolve(Principal("other", subject.principal_id), QUERY, view.point)) == {"status": "unavailable"}
    resolver.replace_snapshots(2, ())
    assert json.loads(resolver.resolve(subject, QUERY, view.point)) == {"status": "insufficient_data"}
    with pytest.raises(ValueError):
        resolver.replace_snapshots(1, (view,))


def test_read_after_concurrent_withdrawal_cannot_use_previous_bytes():
    resolver, subject, view, _ = setup()
    revoked = Event()

    def read_after_revoke():
        assert revoked.wait(3)
        return json.loads(resolver.resolve(subject, QUERY, view.point))

    assert json.loads(resolver.resolve(subject, QUERY, view.point))["rows"]
    with ThreadPoolExecutor() as pool:
        pending = pool.submit(read_after_revoke)
        resolver.replace_policy(1, None)
        revoked.set()
        assert pending.result(timeout=3) == {"status": "unavailable"}


def test_writer_serializes_with_an_inflight_release():
    from tide.security import seal

    resolver, subject, view, _ = setup()
    sealing, finish, writer_started = Event(), Event(), Event()

    def pause_release(result):
        sealing.set()
        assert finish.wait(3)
        return seal(result)

    def revoke():
        writer_started.set()
        resolver.replace_policy(1, None)

    with ThreadPoolExecutor(max_workers=2) as pool, patch("tide.resolver.seal", pause_release):
        read = pool.submit(resolver.resolve, subject, QUERY, view.point)
        assert sealing.wait(3)
        write = pool.submit(revoke)
        assert writer_started.wait(3)
        assert not write.done()
        finish.set()
        assert json.loads(read.result(timeout=3))["rows"]
        write.result(timeout=3)
    assert json.loads(resolver.resolve(subject, QUERY, view.point)) == {"status": "unavailable"}


def test_pin_authorizes_complete_fact_provenance_and_preserves_native_evidence():
    from tide.model import FactReference
    from tide.visibility import ReadUnavailable

    resolver, subject, view, policy = setup()
    pin = resolver.pin(subject)
    key = view.facts[0].key
    assert pin.authorize(pin.context, frozenset(), frozenset({key}))
    for unknown in (replace(key, tenant="other"), FactReference(subject.tenant, "unknown", "v1")):
        assert not pin.authorize(pin.context, frozenset(), frozenset({unknown}))
    native = pin.exact(QUERY, view.point, view.snapshot_id)
    assert native.authorization == pin.context
    assert native.rows[0].witnesses == (view.facts[0].witness(),)
    assert pin.exact(QUERY, view.point, "wrong").status == "unavailable"
    deny = ReadRule("edge", subject.principal_id, False, False)
    resolver.replace_policy(1, replace(policy, rules=policy.rules | {deny}))
    assert pin.epoch(pin.context) == 2
    with pytest.raises(ReadUnavailable):
        pin.authorize(pin.context, frozenset(), frozenset())
    current = resolver.pin(subject)
    assert not current.authorize(current.context, frozenset(), frozenset({key}))


@pytest.mark.parametrize("withdraw", ["policy", "coverage", "membership"])
def test_inflight_handoff_fences_a_concurrent_change(withdraw):
    from types import SimpleNamespace

    resolver, subject, view, policy = setup()
    pin = resolver.pin(subject)
    prepared, resume = Event(), Event()

    def handoff():
        result = pin.exact(QUERY, view.point, view.snapshot_id)
        assert result.rows
        prepared.set()
        assert resume.wait(3)
        return result if pin.fence(SimpleNamespace(authority=pin.context)) else None

    with ThreadPoolExecutor() as pool:
        pending = pool.submit(handoff)
        assert prepared.wait(3)
        if withdraw == "coverage":
            resolver.replace_snapshots(1, ())
        else:
            resolver.replace_policy(1, None if withdraw == "policy" else replace(policy, memberships=frozenset()))
        resume.set()
        assert pending.result(timeout=3) is None
    assert pin.exact(QUERY, view.point, view.snapshot_id).status == "unavailable"
