"""Ledger invariants L1-L7 and certified-reader contracts (proposal r1, C-02 to C-05)."""

import sqlite3
import threading
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from at01_harness import checkpoints
from at01_store_adapter import _parse
from tide.issue_model import EntityId, IssuePriority, IssueStatus
from tide.issue_snapshot import WorkflowMapping
from tide.model import FactReference, FactVersion, Ownership, ServiceOwnersQuery, SnapshotPoint, SourceReference, TimeBasis
from tide.store import (
    WHOLE_RELATION, CoverageClaim, IdempotencyConflict, Ledger, LedgerError, LedgerIntegrityError, LedgerUnavailable,
    SqliteIssueSnapshotReader, SqliteSnapshotReader, apply_migrations,
)
from tide.store_codec import decode_version, encode_version
from tide.templates import bind_query

T = "synthetic:tenant"
OTHER = "synthetic:other"
DAY = timedelta(days=1)
T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
QUERY = ServiceOwnersQuery("registry:payments")


def ownership(fact_id="a1", version="1", owner="team:a", *, tenant=T, service="registry:payments",
              valid_from=T0, valid_to=None, tx_from=1, tx_to=None, basis=TimeBasis.EFFECTIVE):
    return FactVersion(FactReference(tenant, fact_id, version), Ownership(service, owner), valid_from, valid_to,
                       tx_from, tx_to, f"acl:{fact_id}", SourceReference(f"source:{fact_id}", version, f"acl:{fact_id}"),
                       basis)


def certified(complete=True, key=QUERY.service_id):
    return [CoverageClaim("ownership", key, complete)]


@pytest.fixture
def ledger(tmp_path):
    return Ledger(tmp_path / "ledger.db")


def read(ledger, known_epoch, valid_at=T0 + DAY, tenant=T):
    return SqliteSnapshotReader(ledger)(tenant=tenant, query=QUERY, point=SnapshotPoint(valid_at, known_epoch))


# ---------------------------------------------------------------- codec and migrations

def test_codec_round_trips_every_fixture_fact():
    seen = set()
    for case in checkpoints():
        for record in case.packet["facts"] + case.packet["extra_facts"]:
            fact = _parse(record)
            assert decode_version(encode_version(fact)) == fact
            seen.add(encode_version(fact)["relation"])
    assert seen == {"ownership", "issue", "resolves", "commit_with_author", "author"}


def test_content_hash_ignores_only_the_closure():
    fact = ownership()
    assert encode_version(fact)["content_hash"] == encode_version(replace(fact, tx_to=5))["content_hash"]
    assert encode_version(fact)["content_hash"] != encode_version(replace(fact, resource_id="acl:x"))["content_hash"]


def test_migrations_are_checksummed(tmp_path):
    folder = tmp_path / "m"
    folder.mkdir()
    (folder / "0001_a.sql").write_text("-- note\nCREATE TABLE a (x INTEGER);\n", encoding="utf-8")
    conn = sqlite3.connect(":memory:", isolation_level=None)
    assert apply_migrations(conn, folder) == ["0001_a"] and apply_migrations(conn, folder) == []
    (folder / "0001_a.sql").write_text("CREATE TABLE a (y INTEGER);\n", encoding="utf-8")
    with pytest.raises(LedgerError):
        apply_migrations(conn, folder)


# ---------------------------------------------------------------- L1 append-only, L3 atomicity, L4 epochs

def test_history_is_append_only_and_redelivery_is_idempotent(ledger):
    ledger.restore(T, [ownership()], head_epoch=1, coverage=certified(), unit_id="r")
    ledger.commit(T, 2, close=[FactReference(T, "a1", "1")], insert=[ownership(version="2", owner="team:b", tx_from=2)],
                  unit_id="u2")
    assert ledger.apply_version_images(T, 3, [ownership(tx_to=2)], unit_id="u3").status == "applied"  # duplicate image
    with pytest.raises(LedgerIntegrityError):  # rewriting a closure
        ledger.apply_version_images(T, 4, [ownership(tx_to=4)], unit_id="u4")
    with pytest.raises(LedgerIntegrityError):  # changing stored content
        ledger.apply_version_images(T, 4, [ownership(owner="team:z", tx_to=2)], unit_id="u5")
    with pytest.raises(LedgerIntegrityError):  # closing twice
        ledger.commit(T, 4, close=[FactReference(T, "a1", "1")], unit_id="u6")
    assert [f.fields.owner_id for f in read(ledger, 1).facts] == ["team:a"]  # history at epoch 1 unchanged
    assert [f.fields.owner_id for f in read(ledger, 3).facts] == ["team:b"]


def test_failed_unit_writes_nothing(ledger):
    ledger.restore(T, [ownership()], head_epoch=1, coverage=certified(), unit_id="r")
    before = (ledger.head(), ledger.heads(T))
    with pytest.raises(LedgerIntegrityError):
        ledger.commit(T, 2, insert=[ownership("b1", tx_from=2)], close=[FactReference(T, "missing", "1")],
                      coverage=certified(False), unit_id="bad")
    assert (ledger.head(), ledger.heads(T)) == before
    assert [f.key.fact_id for f in read(ledger, 1).facts] == ["a1"] and read(ledger, 1).complete


def test_epochs_increase_and_units_are_idempotent(ledger):
    ledger.restore(T, [ownership()], head_epoch=1, unit_id="r")
    first = ledger.commit(T, 2, insert=[ownership("b1", tx_from=2)], unit_id="u")
    assert ledger.commit(T, 2, insert=[ownership("b1", tx_from=2)], unit_id="u") == replace(first, status="duplicate")
    with pytest.raises(IdempotencyConflict):
        ledger.commit(T, 3, insert=[ownership("c1", tx_from=3)], unit_id="u")
    with pytest.raises(LedgerIntegrityError):
        ledger.commit(T, 2, insert=[ownership("c1", tx_from=2)], unit_id="late")
    with pytest.raises(LedgerIntegrityError):  # a new version must start at the commit epoch
        ledger.commit(T, 3, insert=[ownership("c1", tx_from=1)], unit_id="backdated")


# ---------------------------------------------------------------- L2 one effective version per fact

def test_overlapping_effective_versions_are_rejected(ledger):
    with pytest.raises(LedgerIntegrityError):
        ledger.restore(T, [ownership(), ownership(version="2", owner="team:b")], head_epoch=1, unit_id="r")
    assert ledger.head() == 0
    ledger.restore(T, [ownership(valid_to=T0 + DAY), ownership(version="2", owner="team:b", valid_from=T0 + DAY)],
                   head_epoch=1, unit_id="r2")  # disjoint correction slices are fine
    with pytest.raises(LedgerIntegrityError):  # new open version without closing the old one
        ledger.commit(T, 2, insert=[ownership(version="3", owner="team:c", valid_from=T0 + DAY, tx_from=2)], unit_id="u")
    ledger.commit(T, 2, close=[FactReference(T, "a1", "2")],
                  insert=[ownership(version="3", owner="team:c", valid_from=T0 + DAY, tx_from=2)], unit_id="u2")


def test_observed_versions_are_stored_and_returned_regardless_of_valid_time(ledger):
    ledger.restore(T, [ownership(basis=TimeBasis.OBSERVED, valid_from=T0 + 10 * DAY)], head_epoch=1,
                   coverage=certified(), unit_id="r")
    assert [f.time_basis for f in read(ledger, 1, valid_at=T0).facts] == [TimeBasis.OBSERVED]


# ---------------------------------------------------------------- L5 snapshot reads

def test_read_view_is_stable_while_a_writer_commits(ledger):
    ledger.restore(T, [ownership()], head_epoch=1, coverage=certified(), unit_id="r")
    point = SnapshotPoint(T0 + DAY, 1)
    with ledger.read_view(T) as view:
        before = view.versions(("ownership",), point)
        ledger.commit(T, 2, close=[FactReference(T, "a1", "1")], insert=[ownership(version="2", tx_from=2)],
                      coverage=certified(False), unit_id="u")
        assert view.head == 1 and view.versions(("ownership",), point) == before
        assert view.certified("ownership", QUERY.service_id, 1)
    assert read(ledger, 2).committed_epoch == 2 and not read(ledger, 2).complete


def test_concurrent_snapshots_never_see_uncommitted_metadata(ledger):
    ledger.restore(T, [ownership()], head_epoch=1, coverage=certified(), unit_id="r")
    errors, stop = [], threading.Event()

    def writer():
        try:
            for epoch in range(2, 60):
                ledger.commit(T, epoch, close=[FactReference(T, "a1", str(epoch - 1))],
                              insert=[ownership(version=str(epoch), owner=f"team:{epoch}", tx_from=epoch)],
                              unit_id=f"w{epoch}")
        except Exception as error:  # surfaced below
            errors.append(error)
        finally:
            stop.set()

    def reader():
        while not stop.is_set():
            snap = read(ledger, ledger.head())
            for fact in snap.facts:
                if fact.tx_from > snap.committed_epoch or (fact.tx_to is not None and fact.tx_to > snap.committed_epoch):
                    errors.append(AssertionError("uncommitted metadata in a snapshot"))
            if len(snap.facts) != 1:
                errors.append(AssertionError(f"expected one current owner, saw {len(snap.facts)}"))

    threads = [threading.Thread(target=writer)] + [threading.Thread(target=reader) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []


def test_reader_refuses_a_future_epoch_and_isolates_tenants(ledger):
    ledger.restore(T, [ownership(), ownership("x1", owner="team:x", tenant=OTHER)], head_epoch=1,
                   coverage=certified(), unit_id="r")
    with pytest.raises(LedgerUnavailable):
        read(ledger, 2)
    assert {f.key.tenant for f in read(ledger, 1).facts} == {T}
    assert read(ledger, 1, tenant=OTHER).complete is False  # no certificate for the other tenant


# ---------------------------------------------------------------- L6 coverage

def test_coverage_is_explicit_versioned_and_incomplete_wins(ledger):
    ledger.restore(T, [], head_epoch=1, unit_id="r")
    assert not read(ledger, 1).complete  # no certificate: never inferred
    ledger.commit(T, 2, coverage=certified(), unit_id="c2")
    assert read(ledger, 2).complete and read(ledger, 2).facts == ()  # certified exact-empty is possible
    ledger.commit(T, 3, coverage=[CoverageClaim("ownership", WHOLE_RELATION, False, "gap")], unit_id="c3")
    assert not read(ledger, 3).complete  # relation-wide gap beats a key certificate
    assert read(ledger, 2).complete  # the epoch-2 view still certifies epoch 2
    assert ledger.heads(T).coverage_generation == 2


# ---------------------------------------------------------------- mapping pins

def _mapping(revision="m@1", **kwargs):
    scope = EntityId.parse(T, "jira:demo:project:100")
    return WorkflowMapping(scope, revision, {"open": IssueStatus.OPEN}, {"p1": IssuePriority.HIGH}, **kwargs)


def _issue_read(ledger):
    query = bind_query({"template": "open_high_priority", "template_version": 1,
                        "params": {"project_id": "jira:demo:project:100"}})
    return SqliteIssueSnapshotReader(ledger)(tenant=T, query=query, point=SnapshotPoint(T0 + DAY, 1))


def test_mapping_pin_round_trips_with_its_digest(ledger):
    mapping = _mapping()
    ledger.restore(T, [], head_epoch=1, mappings=[mapping], unit_id="r")
    assert _issue_read(ledger).mapping.identity == mapping.identity


def test_ambiguous_or_tampered_mapping_is_unavailable(tmp_path):
    ambiguous = Ledger(tmp_path / "a.db")
    ambiguous.restore(T, [], head_epoch=1, mappings=[_mapping("m@1"), _mapping("m@2")], unit_id="r")
    with pytest.raises(LedgerUnavailable):
        _issue_read(ambiguous)
    tampered = Ledger(tmp_path / "t.db")
    tampered.restore(T, [], head_epoch=1, mappings=[_mapping()], unit_id="r")
    conn = sqlite3.connect(tampered.path)
    conn.execute("UPDATE workflow_mappings SET payload = '{\"priority\":{},\"status\":{\"open\":\"OPEN\"}}'")
    conn.commit()
    conn.close()
    with pytest.raises(LedgerUnavailable):
        _issue_read(tampered)


# ---------------------------------------------------------------- L7 lineage and persistence

def test_restore_needs_an_empty_ledger_and_starts_a_new_lineage(tmp_path):
    first = Ledger(tmp_path / "one.db")
    first.restore(T, [ownership()], head_epoch=1, coverage=certified(), unit_id="r")
    with pytest.raises(LedgerIntegrityError):
        first.restore(T, [], head_epoch=5, unit_id="again")
    second = Ledger(tmp_path / "two.db")
    second.restore(T, [ownership()], head_epoch=1, coverage=certified(), unit_id="r")
    assert read(first, 1).snapshot_id != read(second, 1).snapshot_id  # same epoch, different lineage


def test_ledger_survives_reopen(tmp_path):
    ledger = Ledger(tmp_path / "ledger.db")
    ledger.restore(T, [ownership()], head_epoch=1, coverage=certified(), unit_id="r")
    snapshot = read(ledger, 1)
    reopened = Ledger(tmp_path / "ledger.db")
    assert read(reopened, 1) == snapshot
    with pytest.raises(IdempotencyConflict):  # the restore's unit id stays reserved after reopening
        reopened.commit(T, 2, unit_id="r")


def test_restored_versions_cannot_be_newer_than_the_head(ledger):
    with pytest.raises(LedgerIntegrityError):
        ledger.restore(T, [ownership(tx_from=3)], head_epoch=2, unit_id="r")
    assert ledger.head() == 0
