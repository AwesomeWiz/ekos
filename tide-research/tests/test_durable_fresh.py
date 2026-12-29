"""R8 + real SQLite temporal ledger, certified ACL and recipient-bound C-17."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from threading import Barrier

import pytest

from at01_harness import checkpoints, _point
from at01_store_adapter import load_ledger
from intelligence.durable_fresh import (
    ControlledCatalog, FreshRequest, FreshStatus, acknowledge, claim_fresh, run_fresh,
)
from test_guarded_release import SCOPES, apply, certificate
from test_policy_replay_v2 import SEEDS, corpus
from test_release import Clock
from tide.certified_acl import EffectiveACL
from tide.evaluator import evaluate
from tide.maintenance import Maintenance
from tide.model import Principal, SourceReference
from tide.policy import ReadRule, TenantPolicy
from tide.release import ReleaseStore
from tide.security import seal
from tide.store import Ledger, SqliteIssueSnapshotReader, SqliteSnapshotReader
from tide.templates import bind_query


def admitted(_principal):
    return True


def setup(tmp_path, template="service_owners", scenario="direct", *, incomplete=False):
    packet = next(c.input() for c in checkpoints() if c.id.startswith(SEEDS) and c.id.endswith("/" + template))
    if incomplete:
        packet = dict(packet, complete=False)
    user = Principal(packet["tenant"], packet["principal_id"])
    query, point = bind_query(packet["query"]), _point(packet)
    ledger = load_ledger(packet, tmp_path)
    store = ReleaseStore(ledger, clock=Clock())
    reader = SqliteSnapshotReader if template == "service_owners" else SqliteIssueSnapshotReader
    snapshot = reader(ledger)(tenant=user.tenant, query=query, point=point)
    mapping = snapshot.mapping.identity if getattr(snapshot, "mapping", None) else None
    case = corpus(packet, scenario, 1, ledger.lineage_id)
    policy = TenantPolicy(user.tenant, frozenset((r["principal_id"], r["role_id"]) for r in case["memberships"]),
                          frozenset(ReadRule(r["resource_id"], r["subject_id"], r["subject_kind"] == "role",
                                             r["effect"] == "allow") for r in case["rules"]))
    from tide.store_codec import canonical
    cert = certificate(store, user, tuple(case["scopes"][0]["resource_ids"]), (canonical(query.to_payload()),))
    sources = frozenset(s for f in snapshot.facts for s in (f.source, *f.additional_sources))
    cert = replace(cert, versions=tuple(sorted((s.source_id, s.version, s.resource_id) for s in sources)))
    acl = EffectiveACL("fixture-publisher", "fixture-origin", policy, (cert,))
    apply(store, acl, "initial")
    catalog = ControlledCatalog(user.tenant, SCOPES, frozenset((source, SCOPES[0]) for source in sources),
                                store._now() + 50_000_000)
    request = FreshRequest("fresh-1", query, point, mapping)
    return store, user, request, catalog, acl, snapshot


@pytest.mark.parametrize("template", ["service_owners", "open_high_priority", "count_open_high_priority", "issue_resolvers"])
def test_all_templates_historical_native_exact_and_claim(tmp_path, template):
    store, user, request, catalog, acl, _ = setup(tmp_path, template)
    try:
        from tide.certified_acl import acquire
        reader = SqliteSnapshotReader if template == "service_owners" else SqliteIssueSnapshotReader
        snapshot = reader(store.ledger)(tenant=user.tenant, query=request.query, point=request.point)
        with store.ledger.read_view(user.tenant) as view:
            pin = acquire(view, user, SCOPES, store._now())
        expected = evaluate(request.query, snapshot, pin.context, acl.policy.allows,
                            requested_point=request.point, requested_snapshot_id=snapshot.snapshot_id,
                            requested_mapping=request.mapping)
        pending = run_fresh(store, user, request, catalog, admitted=admitted)
        assert pending.status in (FreshStatus.EXACT, FreshStatus.EMPTY)
        assert "rows" not in repr(pending)
        delivery = claim_fresh(store, user, pending.release_id, admitted=admitted)
        assert delivery.payload == seal(expected)
        assert claim_fresh(store, user, pending.release_id, admitted=admitted) is None
        acknowledge(store, user, delivery)
        assert store.get(pending.release_id).state == "dispatched"
        assert claim_fresh(store, user, pending.release_id, admitted=admitted) is None
    finally:
        store.ledger.close()


@pytest.mark.parametrize("case", ["empty", "missing_coverage", "missing_authority", "foreign", "mapping", "future", "source", "source_scope"])
def test_withholding_and_exact_empty(tmp_path, case):
    store, user, request, catalog, acl, _ = setup(
        tmp_path, "open_high_priority", "no-grants" if case == "empty" else "direct", incomplete=case == "missing_coverage")
    try:
        if case == "missing_authority":
            apply(store, replace(acl, certificates=()), "withdraw")
        if case == "foreign":
            user = Principal("foreign", user.principal_id)
        if case == "mapping":
            request = replace(request, mapping=replace(request.mapping, digest="wrong"))
        if case == "future":
            request = replace(request, point=replace(request.point, known_epoch=store.ledger.head()+1))
        if case == "source":
            catalog = replace(catalog, source_bindings=frozenset({(SourceReference("foreign", "old", "foreign"), SCOPES[0])}))
        if case == "source_scope":
            other = replace(acl.certificates[0], source="other-instance", resources=(), versions=())
            apply(store, replace(acl, certificates=(*acl.certificates, other)), "other-scope")
            catalog = replace(catalog, scopes=(*catalog.scopes, other.key),
                              source_bindings=frozenset((source, other.key) for source in catalog.source_versions))
        pending = run_fresh(store, user, request, catalog, admitted=admitted)
        if case == "empty":
            assert pending.status is FreshStatus.EMPTY
            delivery = claim_fresh(store, user, pending.release_id, admitted=admitted)
            assert delivery.payload == b'{"rows":[],"status":"exact"}'
            acknowledge(store, user, delivery)
        else:
            assert pending.status is (FreshStatus.INSUFFICIENT if case == "missing_coverage" else FreshStatus.UNAVAILABLE)
            assert pending.release_id is None
            assert store.pending() == []
    finally:
        store.ledger.close()


def test_revocation_during_evaluation_and_dispatch(tmp_path, monkeypatch):
    from intelligence import durable_fresh
    store, user, request, catalog, acl, _ = setup(tmp_path)
    try:
        pending = run_fresh(store, user, request, catalog, admitted=admitted)
        assert pending.release_id
        apply(store, replace(acl, certificates=()), "withdraw-before-claim")
        assert claim_fresh(store, user, pending.release_id, admitted=admitted) is None
        apply(store, acl, "restore")
        real = durable_fresh._seal_fresh

        def revoke(*args):
            apply(store, replace(acl, certificates=()), "withdraw-before-seal")
            return real(*args)

        monkeypatch.setattr(durable_fresh, "_seal_fresh", revoke)
        pending = run_fresh(store, user, replace(request, request_id="fresh-2"), catalog, admitted=admitted)
        assert pending.status is FreshStatus.UNAVAILABLE and pending.release_id is None
    finally:
        store.ledger.close()


def test_revocation_after_b0_prevents_sealing(tmp_path, monkeypatch):
    from intelligence import durable_fresh
    store, user, request, catalog, acl, _ = setup(tmp_path)
    try:
        real = durable_fresh._evaluate_fresh

        def revoke(read):
            native = real(read)
            apply(store, replace(acl, certificates=()), "withdraw-during-r8")
            return native

        monkeypatch.setattr(durable_fresh, "_evaluate_fresh", revoke)
        pending = run_fresh(store, user, request, catalog, admitted=admitted)
        assert pending.status is FreshStatus.UNAVAILABLE
        assert pending.release_id is None and store.pending() == []
    finally:
        store.ledger.close()


def test_data_coverage_change_after_snapshot_prevents_sealing(tmp_path, monkeypatch):
    from intelligence import durable_fresh
    from tide.store import CoverageClaim
    store, user, request, catalog, acl, _ = setup(tmp_path)
    try:
        original = durable_fresh._evaluate_fresh

        def change(read):
            result = original(read)
            store.ledger.commit(user.tenant, store.ledger.head()+1,
                                coverage=[CoverageClaim("ownership", request.query.service_id, False, "gap")],
                                unit_id="coverage-gap")
            return result

        monkeypatch.setattr(durable_fresh, "_evaluate_fresh", change)
        pending = run_fresh(store, user, request, catalog, admitted=admitted)
        assert pending.status is FreshStatus.UNAVAILABLE
        assert pending.release_id is None and store.pending() == []
    finally:
        store.ledger.close()


def test_denied_alternative_witness_is_absent_from_claim(tmp_path):
    store, user, request, catalog, acl, _ = setup(tmp_path, "issue_resolvers", "deny-source")
    try:
        from tide.certified_acl import acquire
        snapshot = SqliteIssueSnapshotReader(store.ledger)(tenant=user.tenant, query=request.query, point=request.point)
        with store.ledger.read_view(user.tenant) as view:
            pin = acquire(view, user, SCOPES, store._now())
        native = evaluate(request.query, snapshot, pin.context, acl.policy.allows,
                          requested_point=request.point, requested_mapping=request.mapping)
        pending = run_fresh(store, user, request, catalog, admitted=admitted)
        delivery = claim_fresh(store, user, pending.release_id, admitted=admitted)
        assert delivery.payload == seal(native)
        assert b"link-a" not in delivery.payload
        acknowledge(store, user, delivery)
    finally:
        store.ledger.close()


def test_concurrent_claim_foreign_recipient_expiry_and_restart(tmp_path):
    store, user, request, catalog, acl, _ = setup(tmp_path)
    try:
        pending = run_fresh(store, user, request, catalog, admitted=admitted)
        assert claim_fresh(store, Principal(user.tenant, "other"), pending.release_id, admitted=admitted) is None
        assert claim_fresh(store, Principal("foreign", user.principal_id), pending.release_id, admitted=admitted) is None
        gate = Barrier(2)

        def worker():
            with Ledger(store.ledger.path) as ledger:
                restarted = ReleaseStore(ledger, clock=store.clock)
                gate.wait(timeout=5)
                return claim_fresh(restarted, user, pending.release_id, admitted=admitted)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = [pool.submit(worker) for _ in range(2)]
            deliveries = [job.result(timeout=10) for job in results]
        assert sum(delivery is not None for delivery in deliveries) == 1
        # No acknowledgement: refuse replay, including after opening a new ledger.
        with Ledger(store.ledger.path) as ledger:
            restarted = ReleaseStore(ledger, clock=store.clock)
            assert claim_fresh(restarted, user, pending.release_id, admitted=admitted) is None
            assert restarted.recover(lambda *_: pytest.fail("Ambiguous bytes must not be replayed"),
                                     authority_check_for=lambda _: True)[pending.release_id] == "voided:ambiguous_after_crash"
        pending = run_fresh(store, user, replace(request, request_id="expiry"), catalog, admitted=admitted)
        store.clock.now += timedelta(seconds=31)
        assert claim_fresh(store, user, pending.release_id, admitted=admitted) is None
    finally:
        store.ledger.close()


def test_additive_upgrade_from_baseline_ledger(tmp_path):
    import shutil
    import sqlite3
    from pathlib import Path
    from datetime import datetime, timezone
    from tide.model import FactReference, FactVersion, Ownership, SnapshotPoint, TimeBasis
    from tide.store import MIGRATIONS, apply_migrations
    from tide.store_codec import encode_version

    old = tmp_path / "baseline-schema"
    old.mkdir()
    for path in sorted(MIGRATIONS.glob("*.sql")):
        if path.name[:4] in {"0001", "0002", "0003", "0004"}:
            shutil.copyfile(path, old / path.name)
    db = tmp_path / "baseline.db"
    instant = datetime(2026, 6, 1, tzinfo=timezone.utc)
    fact = FactVersion(FactReference("tenant", "owner", "1"), Ownership("service", "owner"),
                       instant, None, 1, None, "resource", SourceReference("source", "1", "resource"), TimeBasis.EFFECTIVE)
    with sqlite3.connect(db, isolation_level=None) as conn:
        assert len(apply_migrations(conn, Path(old))) == 4
        conn.execute("INSERT INTO ledger_meta VALUES (1, 'baseline-lineage', 1)")
        conn.execute("INSERT INTO commits VALUES (1,'tenant','restore','base','digest')")
        conn.execute("INSERT INTO tenant_heads VALUES ('tenant',1,0,1,0)")
        conn.execute("INSERT INTO coverage VALUES ('tenant','ownership','service',1,'fixture',1,NULL)")
        encoded = encode_version(fact)
        conn.execute(f"INSERT INTO fact_versions ({','.join(encoded)}) VALUES ({','.join('?' for _ in encoded)})",
                     tuple(encoded.values()))
    from tide.model import ServiceOwnersQuery
    with Ledger(db) as ledger:
        query = ServiceOwnersQuery("service")
        read = SqliteSnapshotReader(ledger)(tenant="tenant", query=query, point=SnapshotPoint(instant, 1))
        assert read.complete and read.facts == (fact,)
        assert ledger.lineage_id == "baseline-lineage"
        assert ledger.policy_lineage_id.startswith("policy:")
        with ledger.read_view("tenant") as view:
            versions = {row[0] for row in view.conn.execute("SELECT version FROM schema_migrations")}
            assert len(versions) == 11
            assert {"0006_release_binding", "0006_vt_certificates_and_event_completeness",
                    "0008_source_observation_and_freshness", "0009_source_qualified_partitions",
                    "0010_fact_assertions"} <= versions


def test_old_receipt_withheld_after_policy_rotation_and_backup_restore(tmp_path):
    from tide.ops import backup, restore
    store, user, request, catalog, acl, _ = setup(tmp_path)
    try:
        old = run_fresh(store, user, request, catalog, admitted=admitted)
        assert old.release_id
        old_lineage = store.ledger.policy_lineage_id
        Maintenance(store.ledger).rotate_policy_lineage("controlled authority replacement")
        assert store.ledger.policy_lineage_id != old_lineage
        assert claim_fresh(store, user, old.release_id, admitted=admitted) is None
        assert run_fresh(store, user, request, catalog, admitted=admitted).status is FreshStatus.UNAVAILABLE
        apply(store, acl, "republish-after-rotation")
        pending = run_fresh(store, user, replace(request, request_id="before-restore"), catalog, admitted=admitted)
        assert pending.release_id
        image = tmp_path / "backup.db"
        restored_path = tmp_path / "restored.db"
        assert backup(store.ledger, image).ok
        lineage, verification = restore(image, restored_path)
        assert verification.ok and lineage != store.ledger.lineage_id
        with Ledger(restored_path) as restored:
            after = ReleaseStore(restored, clock=store.clock)
            assert claim_fresh(after, user, pending.release_id, admitted=admitted) is None
            assert run_fresh(after, user, request, catalog, admitted=admitted).status is FreshStatus.UNAVAILABLE
    finally:
        store.ledger.close()
