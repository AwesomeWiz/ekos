"""FI-1 corrective regressions: Q-C1 source-qualified coverage and C-02 cross-instance identity (migration 0009).

Each test pins one rule of ``tide.store.required_partitions`` / ``proven`` on the real SQLite ledger:

* identical native ids in two instances are distinct partitions and certify independently;
* a wildcard ('*') expands only inside its own instance and scope;
* every publisher is required for an unqualified key; a source-qualified key names its own instance;
* one stale, withdrawn or missing required partition withholds absence;
* reconciliation of one instance never closes another instance's facts (C-02 data loss);
* the graph applies exactly the reader's rule on mixed-source states;
* the 0009 rebuild is lossless on a pre-0009 ledger.

These are not team approvals of Q-C1, C-02 or K-1.
"""

from datetime import datetime, timedelta, timezone
import random
import sqlite3

import pytest

from tide.events import ChangeEvent, VersionDraft
from tide.evaluator import ExactResult, evaluate
from tide.maintenance import Maintenance
from tide.model import AuthorizationContext, Ownership, Principal, ServiceOwnersQuery, SnapshotPoint, SourceReference, TimeBasis
from tide.store import (Ledger, LedgerIntegrityError, MIGRATIONS, ScopePartition, SqliteSnapshotReader,
                        apply_migrations, required_partitions)

T = "synthetic:qc1"
T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
AT = T0 + timedelta(days=10)
WHOLE = "*"


def owner_draft(service, owner, version="1", instance="a"):
    resource = f"{instance}:res:{service}"
    return VersionDraft(version, Ownership(service, owner), T0, None, resource,
                        SourceReference(f"{instance}:src:{service}", version, f"{resource}:{version}"),
                        TimeBasis.EFFECTIVE)


class Ledgers:
    def __init__(self, path):
        self.ledger = Ledger(path)
        self.m = Maintenance(self.ledger)
        self.seq: dict[tuple[str, str], int] = {}
        self.n = 0

    def scope(self, instance, scope, partitions, *, certify=True, snapshot=None):
        self.m.register_scope(T, instance, scope, partitions)
        if certify:
            self.reconcile(instance, scope, snapshot or {})

    def reconcile(self, instance, scope, snapshot):
        self.n += 1
        self.m.reconcile(T, instance, scope, through_sequence=self.seq.get((instance, scope), 0),
                         snapshot=snapshot, reconciliation_id=f"r{self.n}")

    def send(self, instance, scope, fact_id, drafts):
        self.n += 1
        seq = self.seq[(instance, scope)] = self.seq.get((instance, scope), 0) + 1
        return self.m.apply(ChangeEvent(T, f"{instance}:evt:{self.n}", instance, scope, seq,
                                        "upsert" if drafts else "delete", fact_id, "ownership",
                                        T0 + timedelta(minutes=self.n), tuple(drafts)))

    def owners(self, service, sources=None):
        query = ServiceOwnersQuery(service)
        point = SnapshotPoint(AT, self.ledger.head())
        snapshot = SqliteSnapshotReader(self.ledger)(tenant=T, query=query, point=point)
        result = evaluate(query, snapshot, AuthorizationContext(Principal(T, "u"), 0), lambda c, r: True,
                          requested_point=point)
        return snapshot, result

    def certify(self, service, sources=None):
        with self.ledger.read_view(T) as view:
            return view.certify("ownership", service, SnapshotPoint(AT, view.head), sources=sources)


@pytest.fixture
def L(tmp_path):
    ledgers = Ledgers(tmp_path / "qc1.db")
    yield ledgers
    ledgers.ledger.close()


# ---------------------------------------------------------------- identity of partitions

def test_identical_native_keys_of_two_instances_register_and_certify_independently(L):
    L.scope("reg:a", "s", [("ownership", "svc-1")])
    L.scope("reg:b", "s", [("ownership", "svc-1")], certify=False)      # was: PK collision, unregistrable
    assert not L.certify("svc-1")                                        # A alone withholds a negative on B's key
    assert L.owners("svc-1")[1].status == "insufficient_data"
    assert L.certify("svc-1", sources=["reg:a"]) is False                # B also holds the key: still required
    L.reconcile("reg:b", "s", {})
    assert L.certify("svc-1")
    result = L.owners("svc-1")[1]
    assert isinstance(result, ExactResult) and result.rows == ()


def test_two_scopes_of_one_instance_both_own_the_whole_relation(L):
    L.scope("gh:acme", "repo-1", [("ownership", WHOLE)])
    L.scope("gh:acme", "repo-2", [("ownership", WHOLE)], certify=False)  # was: PK collision on ('ownership','*')
    with L.ledger.read_view(T) as view:
        required = view.required("ownership", "svc-9", view.head)
    assert {(r.scope_id, r.role) for r in required} == {("repo-1", "covering"), ("repo-2", "covering")}
    assert not L.certify("svc-9")
    L.reconcile("gh:acme", "repo-2", {})
    assert L.certify("svc-9")


def test_a_wildcard_expands_only_inside_its_own_instance(L):
    L.scope("reg:a", "all", [("ownership", WHOLE)])
    L.scope("reg:b", "some", [("ownership", "svc-2")])
    # reg:a's '*' certifies svc-1 within reg:a, but reg:b publishes ownership and cannot vouch for svc-1.
    assert not L.certify("svc-1")
    assert L.certify("svc-1", sources=["reg:a"])
    with L.ledger.read_view(T) as view:
        unproven = view.certification("ownership", "svc-1", SnapshotPoint(AT, view.head)).unproven
    assert [(r.source_instance, r.role) for r in unproven] == [("reg:b", "unregistered")]
    assert L.certify("svc-2")                                            # both hold svc-2, both certified


def test_a_source_qualified_key_names_its_own_instance(L):
    L.scope("jira:one", "p", [("ownership", "jira:one:project:7")])
    L.scope("jira:two", "p", [("ownership", "jira:two:project:7")], certify=False)
    assert L.certify("jira:one:project:7")                               # independent of jira:two's gap
    assert not L.certify("jira:two:project:7")
    assert not L.certify("jira:three:project:7")                         # no publisher can hold it: unknown


def test_no_publisher_and_no_direct_claim_is_unknown_never_empty(L):
    assert not L.certify("svc-1")
    assert L.owners("svc-1")[1].status == "insufficient_data"


# ---------------------------------------------------------------- stale, withdrawal, positive answers

def test_one_stale_required_partition_withholds_and_recovery_restores(L):
    L.scope("reg:a", "s", [("ownership", "svc-1")], snapshot={"a:f1": (owner_draft("svc-1", "alice"),)})
    L.scope("reg:b", "s", [("ownership", WHOLE)])
    snapshot, result = L.owners("svc-1")
    assert snapshot.complete and [row.owner_id for row in result.rows] == ["alice"]
    L.m.mark_gap(T, "reg:b", "s", "feed interrupted")
    assert not L.owners("svc-1")[0].complete                             # positive answer is not exact either
    L.reconcile("reg:b", "s", {})
    assert L.owners("svc-1")[0].complete


def test_withdrawing_a_scope_partition_certificate_is_never_absence(L):
    L.scope("reg:a", "s", [("ownership", "svc-1")])
    assert L.certify("svc-1")
    L.m.mark_gap(T, "reg:a", "s", "withdrawn by operator")
    assert not L.certify("svc-1") and not L.certify("svc-1", sources=["reg:a"])


# ---------------------------------------------------------------- C-02 cross-instance identity

def test_reconciliation_never_closes_another_instances_facts(L):
    L.scope("reg:a", "s", [("ownership", WHOLE)], snapshot={"a:f1": (owner_draft("svc-1", "alice"),)})
    L.scope("reg:b", "s", [("ownership", WHOLE)], snapshot={"b:f1": (owner_draft("svc-1", "bob", instance="b"),)})
    L.reconcile("reg:b", "s", {})                       # B's authoritative snapshot is now empty
    rows = L.owners("svc-1")[1].rows
    assert [row.owner_id for row in rows] == ["alice"]  # before 0009 B's '*' reconciliation closed A's fact too
    with L.ledger.read_view(T) as view:
        open_facts = {r[0] for r in view.conn.execute(
            "SELECT fact_id FROM fact_versions WHERE tenant = ? AND tx_to IS NULL", (T,))}
    assert open_facts == {"a:f1"}


def test_a_second_instance_reusing_a_fact_id_is_refused_and_repeat_ingestion_is_idempotent(L):
    L.scope("reg:a", "s", [("ownership", WHOLE)])
    L.scope("reg:b", "s", [("ownership", WHOLE)])
    first = L.send("reg:a", "s", "shared-id", [owner_draft("svc-1", "alice")])
    assert first.disposition == "applied"
    with pytest.raises(LedgerIntegrityError, match="belongs to source instance reg:a"):
        L.send("reg:b", "s", "shared-id", [owner_draft("svc-1", "alice")])   # identical bytes: still refused
    head = L.ledger.head()
    L.reconcile("reg:a", "s", {"shared-id": (owner_draft("svc-1", "alice"),)})
    L.reconcile("reg:a", "s", {"shared-id": (owner_draft("svc-1", "alice"),)})
    with L.ledger.read_view(T) as view:
        versions = view.conn.execute("SELECT COUNT(*) FROM fact_versions WHERE tenant = ? AND fact_id = 'shared-id'",
                                     (T,)).fetchone()[0]
    assert versions == 1 and L.ledger.head() > head


# ---------------------------------------------------------------- pure rule and graph parity

def test_required_partitions_rule_table():
    P = lambda i, s, k, e=0: ScopePartition(i, s, k, e)  # noqa: E731
    parts = [P("a", "s", "k1"), P("a", "s", "k2"), P("b", "s", WHOLE), P("c", "s", "k9", 5)]
    roles = lambda req: [(r.source_instance, r.partition_key, r.role) for r in req]  # noqa: E731
    assert roles(required_partitions("rel", "k1", 4, parts, False)) == [
        ("a", "k1", "covering"), ("a", "k2", "frontier"), ("b", WHOLE, "covering")]
    assert ("c", "k1", "unregistered") in roles(required_partitions("rel", "k1", 5, parts, False))
    assert roles(required_partitions("rel", "k1", 4, parts, False, sources=["b"])) == [
        ("a", "k1", "covering"), ("a", "k2", "frontier"), ("b", WHOLE, "covering")]
    assert roles(required_partitions("rel", "x", 4, [], False)) == [(None, "x", "direct")]
    assert (None, "k1", "direct") in roles(required_partitions("rel", "k1", 4, parts, True))


def test_graph_and_reader_agree_on_random_mixed_source_states(tmp_path):
    from tide.graph import TemporalGraph
    rng = random.Random(14)
    for trial in range(6):
        L = Ledgers(tmp_path / f"g{trial}.db")
        try:
            for i, instance in enumerate(("reg:a", "reg:b", "reg:c")):
                keys = rng.sample(["svc-1", "svc-2", "svc-3", WHOLE], rng.randint(1, 2))
                L.scope(instance, f"s{i}", [("ownership", k) for k in keys], certify=rng.random() < 0.7)
            for instance, scope in (("reg:a", "s0"), ("reg:b", "s1"), ("reg:c", "s2")):
                if rng.random() < 0.3:
                    L.m.mark_gap(T, instance, scope, "random gap")
            point = SnapshotPoint(AT, L.ledger.head())
            graph = TemporalGraph.build(L.ledger, T, point, AuthorizationContext(Principal(T, "u"), 0),
                                        lambda c, r: True, relations=("ownership",))
            with L.ledger.read_view(T) as view:
                for key in ("svc-1", "svc-2", "svc-3", "svc-4", WHOLE):
                    assert graph.certified("ownership", key) == view.certify("ownership", key, point), (trial, key)
        finally:
            L.ledger.close()


# ---------------------------------------------------------------- migration

def test_0009_rebuild_is_lossless_on_a_pre_0009_ledger(tmp_path):
    import shutil
    old = tmp_path / "pre0009"
    old.mkdir()
    for path in sorted(MIGRATIONS.glob("*.sql")):
        if path.stem < "0009":
            shutil.copy(path, old / path.name)
    db = tmp_path / "upgrade.db"
    with sqlite3.connect(db, isolation_level=None) as conn:
        assert "0009_source_qualified_partitions" not in apply_migrations(conn, old)
        conn.execute("INSERT INTO scope_partitions (tenant, source_instance, scope_id, relation, partition_key, "
                     "registered_epoch) VALUES ('t', 'jira:x', 's', 'issue', 'p1', 3), ('t', 'jira:x', 's', 'issue', "
                     "'<unscoped>', NULL)")
        before = sorted(conn.execute("SELECT * FROM scope_partitions").fetchall())
        assert apply_migrations(conn) == ["0009_source_qualified_partitions", "0010_fact_assertions"]
        after = sorted(conn.execute("SELECT * FROM scope_partitions").fetchall())
        assert after == before
        conn.execute("INSERT INTO scope_partitions VALUES ('t', 'jira:y', 's', 'issue', 'p1', 4)")   # now allowed
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO scope_partitions VALUES ('t', 'jira:y', 's', 'issue', 'p1', 5)")


# ---------------------------------------------------------------- 0010: sibling scopes sharing '*'

def _open(L):
    with L.ledger.read_view(T) as view:
        return {r[0] for r in view.conn.execute("SELECT fact_id FROM fact_versions WHERE tenant = ? AND tx_to IS NULL",
                                                (T,))}


def test_sibling_scope_reconciliation_never_closes_the_other_scopes_facts(L):
    """Two repositories of one instance both own ownership/*. Before 0010 the second repository's empty
    reconciliation closed the first repository's facts (they matched its '*' partition)."""
    L.scope("gh:acme", "repo-1", [("ownership", WHOLE)], snapshot={"gh:r1:f": (owner_draft("svc-1", "alice"),)})
    L.scope("gh:acme", "repo-2", [("ownership", WHOLE)], snapshot={"gh:r2:f": (owner_draft("svc-2", "bob"),)})
    assert _open(L) == {"gh:r1:f", "gh:r2:f"}
    L.reconcile("gh:acme", "repo-2", {})
    assert _open(L) == {"gh:r1:f"}


def test_a_fact_shared_by_sibling_scopes_closes_only_when_no_scope_asserts_it(L):
    shared = {"gh:account:7": (owner_draft("svc-7", "carol"),)}
    L.scope("gh:acme", "repo-1", [("ownership", WHOLE)], snapshot=dict(shared))
    L.scope("gh:acme", "repo-2", [("ownership", WHOLE)], snapshot=dict(shared))
    L.reconcile("gh:acme", "repo-1", {})                  # repo-1 no longer asserts it; repo-2 still does
    assert _open(L) == {"gh:account:7"}
    L.reconcile("gh:acme", "repo-2", {})
    assert _open(L) == set()
