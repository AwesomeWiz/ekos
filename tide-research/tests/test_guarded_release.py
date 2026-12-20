"""Controlled C-08/C-17 replay, no test compiler and no asserted cache hits."""
from dataclasses import replace
from datetime import timedelta
from hashlib import sha256
import json
import multiprocessing

import pytest

from at01_harness import checkpoints, _point
from at01_store_adapter import load_ledger
from issue_examples import result_shape
from test_policy_replay_v2 import corpus, oracle, SEEDS, SCENARIOS
from test_release import Clock
from tide.certified_acl import Certificate, Decision, EffectiveACL, acquire, publish
from tide.document_access import Locator, document
from tide.guarded import Eligibility, assess_candidate, authorized_claim, fresh, identity
from tide.issue_snapshot import MappingIdentity
from tide.maintenance import Maintenance
from tide.model import (FactReference, FactVersion, Ownership, Principal, ServiceOwnersQuery,
                        SnapshotPoint, SourceReference, TimeBasis)
from tide.policy import ReadRule, TenantPolicy
from tide.release import ReleaseRefused, ReleaseStore
from tide.security import seal
from tide.store import (CoverageClaim, IdempotencyConflict, Ledger, LedgerIntegrityError,
                        SqliteIssueSnapshotReader, SqliteSnapshotReader)
from tide.store_codec import canonical
from tide.templates import bind_query
from tide.visibility import ReadUnavailable

SCOPES = (("fixture", "all"),)
USER = Principal("tenant", "user")


def certificate(store, principal=USER, resources=("parent", "image"), queries=()):
    now = store._now()
    return Certificate(principal.tenant, *SCOPES[0], "cert", resources,
                       ((principal.principal_id, "account"),), now, now + 60_000_000,
                       True, True, True, queries)


def pin(store, user=USER):
    with store.ledger.read_view(user.tenant) as view:
        return acquire(view, user, SCOPES, store._now())


def apply(store, acl, event):
    m = Maintenance(store.ledger)
    return publish(m, m.fence(acl.policy.tenant), event, acl)


@pytest.fixture
def world(tmp_path):
    store = ReleaseStore(Ledger(tmp_path / "db"), clock=Clock())
    policy = TenantPolicy("tenant", frozenset({("user", "reader")}), frozenset({
        ReadRule("parent", "user", False, True), ReadRule("image", "reader", True, True)}))
    acl = EffectiveACL("publisher", "origin", policy, (certificate(store),))
    apply(store, acl, "first")
    return store, acl


@pytest.mark.parametrize("template", ["service_owners", "open_high_priority",
                                      "count_open_high_priority", "issue_resolvers"])
def test_sealed_replay(tmp_path, template):
    packet = next(c.input() for c in checkpoints() if c.id.startswith(SEEDS) and c.id.endswith("/" + template))
    user = Principal(packet["tenant"], packet["principal_id"])
    query, point = bind_query(packet["query"]), _point(packet)
    with load_ledger(packet, tmp_path) as ledger:
        store = ReleaseStore(ledger, clock=Clock())
        reader = SqliteSnapshotReader if template == "service_owners" else SqliteIssueSnapshotReader
        view = reader(ledger)(tenant=user.tenant, query=query, point=point)
        mapping = view.mapping.identity if getattr(view, "mapping", None) else None
        cases = [corpus(packet, name, i, ledger.lineage_id) for i, name in enumerate(SCENARIOS, 1)]
        expected = oracle(cases)
        for i, case in enumerate(cases):
            scope = case["scopes"][0]
            policy = TenantPolicy(user.tenant, frozenset((r["principal_id"], r["role_id"])
                                  for r in case["memberships"]), frozenset(
                ReadRule(r["resource_id"], r["subject_id"], r["subject_kind"] == "role", r["effect"] == "allow")
                for r in case["rules"]))
            cert = certificate(store, user, tuple(scope["resource_ids"]), (canonical(query.to_payload()),))
            versions = {(s.source_id, s.version, s.resource_id) for f in view.facts
                        for s in (f.source, *f.additional_sources)}
            cert = replace(cert, versions=tuple(sorted(versions)), complete=scope["coverage"] == "complete", available=scope["available"])
            if case["expired"]:
                cert = replace(cert, observed_us=0, expires_us=store._now())
            apply(store, EffectiveACL("publisher", "origin", policy, (cert,)), str(i))
            args = store, user, SCOPES, query, point, mapping, Eligibility(store._now()+50_000_000), str(i)
            if expected[i]["status"] == "unavailable":
                with pytest.raises(ReadUnavailable):
                    fresh(*args)
                continue
            native, receipt = fresh(*args)
            assert result_shape(native) == expected[i]
            with ledger.read_view(user.tenant) as read:
                assert receipt.sealed_epoch == read.head
                record = json.loads(read.conn.execute("SELECT authorization_binding FROM releases "
                                                      "WHERE release_id=?", (receipt.release_id,)).fetchone()[0])
                assert record["proof"]["native"]["snapshot_id"] == native.snapshot_id
            key = record["proof"]["key"]
            assert assess_candidate(Maintenance(ledger), key, native) == "fresh_fallback"
            if template == "issue_resolvers" and i == 0:
                from tide.maintenance import evidence_id
                m = Maintenance(ledger)
                fence = m.fence(user.tenant)
                proof = record["proof"]
                assert len(proof["native"]["rows"][0]["witnesses"]) > 1
                proof["native"]["rows"][0]["witnesses"].pop()
                # A damaged legacy row, never passed off as a production A1 installation.
                with ledger._write() as conn:
                    conn.execute("INSERT INTO evidence VALUES (?, ?, ?, 'READY', ?, ?, ?, ?, ?, ?, ?, NULL)",
                                 (user.tenant, evidence_id(user.tenant, key), key, canonical(proof), read.head,
                                  fence.policy_epoch, fence.coverage_generation, fence.mapping_generation, 1, fence.lineage_id))
                assert assess_candidate(m, key, native) == "semantic_mismatch"
                with ledger._write() as conn:
                    conn.execute("UPDATE evidence SET result='{}'")
                assert assess_candidate(m, key, native) == "incomplete_evidence"
                with ledger._write() as conn:
                    conn.execute("UPDATE evidence SET policy_epoch=0")
                assert assess_candidate(m, key, native) == "invalidated_bundle"
                m.evict(user.tenant, key)
            claim = authorized_claim(store, receipt.release_id, user)
            assert claim.payload == seal(native)
            store.complete(claim)
        assert len(store.pending()) == 0


@pytest.mark.parametrize("change", [{}, {"complete": False}, {"available": False},
                                    {"inheritance_complete": False}, {"accounts": ()}])
def test_overlap_and_independence(world, change):
    store, acl = world
    first, = acl.certificates
    other = replace(first, scope="other", certificate_id="other", resources=("image",), **change)
    apply(store, replace(acl, certificates=(first, other)), "two")
    current = pin(store)
    assert current.decide("parent", store._now()) == Decision.ALLOW
    assert current.decide("image", store._now()) == Decision.INDETERMINATE
    assert current.decide("unknown", store._now()) == Decision.INDETERMINATE
    if change:
        apply(store, replace(acl, certificates=(replace(first, **change),)), "three")
        with pytest.raises(ReadUnavailable):
            pin(store)


def test_publication(world, monkeypatch):
    store, acl = world
    m = Maintenance(store.ledger)
    initial = pin(store)
    withdrawn = replace(acl, policy=replace(acl.policy, memberships=frozenset()))
    publish(m, initial.fence, "remove", withdrawn)
    assert pin(store).decide("image", store._now()) is Decision.DENY
    assert publish(m, initial.fence, "remove", withdrawn)["status"] == "duplicate"
    with pytest.raises(IdempotencyConflict):
        publish(m, initial.fence, "remove", acl)
    with pytest.raises(LedgerIntegrityError):
        publish(m, initial.fence, "stale", acl)
    apply(store, acl, "restore")
    assert initial.policy_digest == pin(store).policy_digest and initial.fence != pin(store).fence
    apply(store, withdrawn, "remove-again")
    assert pin(store).decide("image", store._now()) is Decision.DENY
    before = pin(store)
    monkeypatch.setattr(m, "_outbox", lambda *args: 1/0)
    with pytest.raises(ZeroDivisionError):
        publish(m, before.fence, "fail", acl)
    assert pin(store) == before
    with pytest.raises(ValueError):
        replace(acl, certificates=(replace(acl.certificates[0], tenant="other"),))


def test_partition_and_time(world):
    store, acl = world
    p = pin(store)
    q = ServiceOwnersQuery("Case")
    point = SnapshotPoint(store.clock(), 1)
    now = store._now()
    lease = Eligibility(now+100)
    def key(subject=p, query=q, at=point, mapping=None, eligibility=lease):
        return identity(subject, query, at, mapping, eligibility)
    assert len({key(), key(query=ServiceOwnersQuery("case")), key(at=replace(point, known_epoch=2)),
                key(replace(p, scopes=(("fixture", "other"),))),
                key(replace(p, acl=replace(acl, lineage="other"))),
                key(replace(p, fence=replace(p.fence, lineage_id="other"))),
                key(replace(p, context=replace(p.context, principal=Principal("other", "user")))),
                key(replace(p, context=replace(p.context, principal=Principal("tenant", "other")))),
                key(mapping=MappingIdentity("1", "a")), key(mapping=MappingIdentity("1", "b")),
                key(eligibility=replace(lease, latest=True)), key(eligibility=replace(lease, now_selector=True))}) == 12
    assert lease.deadline(point, 2, now) == now+100
    for invalid in (replace(lease, latest=True), replace(lease, now_selector=True)):
        with pytest.raises(ReadUnavailable):
            invalid.deadline(point, 2, now)
    for boundary in (now+1, now+50):
        dynamic = Eligibility(now+100, True, False, boundary)
        assert dynamic.deadline(point, 2, now) == boundary
        with pytest.raises(ReadUnavailable):
            dynamic.deadline(point, 2, boundary)


@pytest.fixture
def pilot(world):
    store, acl = world
    loc = Locator("tenant", "fixture", "v1", "extract-1", "parent", sha256(b"file").hexdigest(),
                  "image", sha256(b"preview").hexdigest(), "page", 1, "pixel-top-left",
                  (1, 2, 3, 4), (0, 2))
    acl = replace(acl, certificates=(replace(acl.certificates[0], queries=(loc.domain(),)),))
    apply(store, acl, "catalog")
    return store, acl, loc


def preview(store, loc, requested=None, content=b"preview", **kw):
    return document(store, USER, SCOPES, requested or loc, loc, (1, 10, 10, 10), content, "preview", **kw)


@pytest.mark.parametrize("change", [dict(tenant="other"), dict(source="other"), dict(parent="foreign"),
                                    dict(revision="v2"), dict(extraction="new"), dict(page=0),
                                    dict(region=(1, 0, 11, 2)), dict(offsets=(-1, 2)),
                                    dict(derivative_sha256="0"*64), dict(coordinates="other")])
def test_substitution(pilot, change):
    store, _, loc = pilot
    changed = replace(loc, **change)
    with pytest.raises(ReadUnavailable):
        preview(store, loc, changed)
    with pytest.raises(ReadUnavailable):
        preview(store, changed)


@pytest.mark.parametrize("resource", ["parent", "image"])
def test_withdrawal(pilot, resource):
    store, acl, loc = pilot
    rid = preview(store, loc).release_id
    with pytest.raises(ReleaseRefused):
        authorized_claim(store, rid, Principal("tenant", "other"))
    with pytest.raises(ReadUnavailable):
        preview(store, loc, content=b"previEX", byte_range=(0, 3))
    part = preview(store, loc, byte_range=(0, 3))
    assert authorized_claim(store, part.release_id, USER).payload == b"pre"
    file = preview(store, loc, content=b"file", original=True)
    assert authorized_claim(store, file.release_id, USER).payload == b"file"
    deny = ReadRule(resource, "user", False, False)
    apply(store, replace(acl, policy=replace(acl.policy, rules=acl.policy.rules | {deny})), "withdraw")
    with pytest.raises(ReadUnavailable):
        preview(store, loc)
    with pytest.raises(ReadUnavailable):
        preview(store, loc, content=b"file", original=True)
    apply(store, acl, "resync")
    for active in (part.release_id, file.release_id):
        with pytest.raises(ReleaseRefused, match="claimed"):
            authorized_claim(store, active, USER)
    for pending in (rid,):
        with pytest.raises(ReleaseRefused, match="policy_changed"):
            authorized_claim(store, pending, USER)


@pytest.mark.parametrize("change", ["coverage_generation", "mapping_generation", "data_epoch",
                                    "expired", "missing", "corrupt", "lineage", "payload"])
def test_recovery_refused(pilot, change):
    store, _, loc = pilot
    rid = preview(store, loc).release_id
    with store.ledger._write() as conn:
        if change == "expired":
            store.clock.now += timedelta(seconds=30)
        elif change in ("missing", "corrupt"):
            conn.execute("UPDATE releases SET authorization_binding=?", (None if change == "missing" else "{}",))
        elif change == "payload":
            conn.execute("UPDATE releases SET response=?", (b"other",))
        elif change == "lineage":
            conn.execute("UPDATE ledger_meta SET lineage_id='restored'")
        else:
            conn.execute(f"UPDATE tenant_heads SET {change}={change}+1")
    with pytest.raises(ReleaseRefused):
        authorized_claim(store, rid, USER)
    assert store.get(rid).state == "voided"
    assert not store.pending()


def _worker(path, rid, ready, go, out):
    store = ReleaseStore(Ledger(path), clock=Clock())
    ready.put(pin(store).fence.policy_epoch)
    assert go.wait(15)
    try:
        out.put(authorized_claim(store, rid, USER))
    except ReleaseRefused as error:
        out.put(error.reason)


@pytest.mark.parametrize("withdraw", [False, True])
def test_process_recovery(pilot, withdraw):
    store, acl, loc = pilot
    rid = preview(store, loc).release_id
    ctx = multiprocessing.get_context("spawn")
    ready, go, out = ctx.Queue(), ctx.Event(), ctx.Queue()
    workers = [ctx.Process(target=_worker, args=(store.ledger.path, rid, ready, go, out)) for _ in range(2)]
    for worker in workers:
        worker.start()
    try:
        assert [ready.get(timeout=15) for _ in workers] == [2, 2]
        if withdraw:
            apply(store, replace(acl, certificates=()), "disconnect")
        go.set()
        results = [out.get(timeout=15) for _ in workers]
        if withdraw:
            assert results == ["policy_changed"] * 2
        else:
            assert results.count("claimed") == 1
            claim = next(r for r in results if r != "claimed")
            assert claim.payload == b"preview"
    finally:
        go.set()
        for worker in workers:
            worker.join(15)
            assert worker.exitcode == 0
    if not withdraw:
        store.complete(claim)
        assert authorized_claim(store, rid, USER) is None


def test_clock_only_future_inclusion_and_exclusion(tmp_path, monkeypatch):
    store = ReleaseStore(Ledger(tmp_path / "future"), clock=Clock())
    start = store.clock()
    query = ServiceOwnersQuery("svc")
    fact = FactVersion(FactReference("tenant", "f", "v1"), Ownership("svc", "owner"),
                       start+timedelta(seconds=1), start+timedelta(seconds=2), 1, None, "parent",
                       SourceReference("repo", "sha", "image"), TimeBasis.EFFECTIVE)
    store.ledger.restore("tenant", [fact], head_epoch=1, unit_id="base",
                         coverage=[CoverageClaim("ownership", "svc", True)])
    cert = replace(certificate(store, queries=(canonical(query.to_payload()),)),
                   versions=(("repo", "sha", "image"),))
    grants = frozenset(ReadRule(r, "user", False, True) for r in cert.resources)
    acl = EffectiveACL("publisher", "origin", TenantPolicy("tenant", frozenset(), grants), (cert,))
    apply(store, acl, "acl")

    def run(i):
        now = store._now()
        return fresh(store, USER, SCOPES, query, SnapshotPoint(store.clock(), 1), None,
                     Eligibility(now+5_000_000, True, False, now+1_000_000), str(i))
    for i in range(3):
        native, receipt = run(i)
        assert len(native.rows) == int(i == 1)
        store.clock.now += timedelta(seconds=1)
        with pytest.raises(ReleaseRefused, match="expired"):
            authorized_claim(store, receipt.release_id, USER)
    store.clock.now = start+timedelta(seconds=1)
    apply(store, replace(acl, certificates=(replace(cert, versions=()),)), "missing")
    with pytest.raises(ReadUnavailable):
        run(4)
    apply(store, acl, "restore")

    def withdraw(result):
        apply(store, replace(acl, certificates=()), "during-serialization")
        return seal(result)
    monkeypatch.setattr("tide.guarded.seal", withdraw)
    with pytest.raises(ReleaseRefused, match="stale_fence"):
        run(5)
    assert not store.pending()


def test_recovery_requires_recipient(pilot):
    store, acl, loc = pilot
    rid = preview(store, loc).release_id
    assert store.recover(lambda *_: pytest.fail(), authority_check_for=lambda _: True) == {
        rid: "pending:recipient_required"}
    assert authorized_claim(store, rid, USER).payload == b"preview"
    assert store.recover(lambda *_: pytest.fail(), authority_check_for=lambda _: True) == {
        rid: "voided:ambiguous_after_crash"}
    again = preview(store, loc).release_id
    claim = authorized_claim(store, again, USER)
    assert again != rid and claim.payload == b"preview"
    store.complete(claim)
    rid = again
    assert authorized_claim(store, rid, USER) is None
    with store.ledger.read_view("tenant") as view:
        assert tuple(view.conn.execute("SELECT response, authorization_binding FROM releases").fetchone()) == (
            None, None)


def test_concurrent_publication(world):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    store, acl = world
    fence = pin(store).fence
    barrier = Barrier(2)
    def write(lineage):
        barrier.wait(timeout=5)
        try:
            return publish(Maintenance(store.ledger), fence, lineage, replace(acl, lineage=lineage))["status"]
        except LedgerIntegrityError:
            return "stale"
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(write, ["one", "two"])) == ["applied", "stale"]


def test_rotate_and_republish(pilot):
    store, acl, loc = pilot
    old = pin(store)
    release = preview(store, loc)
    assert release.authority.policy_lineage == old.lineage
    Maintenance(store.ledger).rotate_policy_lineage("restored provider")
    assert store.get(release.release_id).void_reason == "policy_lineage"
    with pytest.raises(ReadUnavailable):
        pin(store)
    apply(store, acl, "catalog")
    current = pin(store)
    assert old.lineage != current.lineage and old.fence.lineage_id == current.fence.lineage_id
    with pytest.raises(ReleaseRefused):
        authorized_claim(store, release.release_id, USER)
    claim = authorized_claim(store, preview(store, loc).release_id, USER)
    with pytest.raises(ReleaseRefused, match="not_claimed"):
        store.complete(replace(claim, token="wrong"))
    store.complete(claim)
