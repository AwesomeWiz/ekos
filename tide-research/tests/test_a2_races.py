"""A2 atomic installation and invalidation under races, interruption and restart (M4, contract-independent).

Each case runs a real ledger: a read and evaluation, a competing transition, then the install. Nothing here
depends on the unapproved A1 compiler contract; drafts are built by the test from B0's own result.
"""

import sqlite3
import threading

import pytest

from test_maintenance_a2 import (AT, P, Q, R, REV, SCOPES, STATUS, PRIORITY, SRC, T, World, draft, project_guards,
                                 sound_guards, witnessed)
from tide.issue_model import CountOpenHighPriorityQuery, EntityId, IssuePriority, IssueStatus
from tide.issue_snapshot import WorkflowMapping
from tide.maintenance import EvidenceDraft
from tide.model import SnapshotPoint
from tide.release import ReleaseStore
from tide.store import Ledger, LedgerIntegrityError

QUERY = CountOpenHighPriorityQuery(P)


@pytest.fixture
def world(tmp_path):
    w = World(tmp_path / "ledger.db")
    w.upsert(draft(1, 1, P))
    yield w
    w.ledger.close()


def prepared(world, *, coverage=()):
    shape, snapshot, fence = world.evaluate(QUERY)
    return EvidenceDraft(T, "k", shape, (), witnessed(shape), sound_guards(QUERY, snapshot),
                         snapshot.point.known_epoch, coverage=coverage), fence


TRANSITIONS = {
    "data change during compilation": lambda w: w.upsert(draft(2, 2, P)),
    "unrelated data change": lambda w: w.upsert(draft(3, 3, R)),
    "coverage lost during compilation": lambda w: w.m.coverage_lost(T, SRC, SCOPES[Q], "feed down"),
    "coverage regained during compilation": lambda w: (w.m.coverage_lost(T, SRC, SCOPES[R], "x"),
                                                       w.reconcile(SCOPES[R], "synthetic:rec:r")),
    "mapping change before installation": lambda w: w.m.publish_mapping(
        T, WorkflowMapping(EntityId.parse(T, P), "synthetic:jira-demo@2", STATUS, PRIORITY),
        change_id="synthetic:mapping:race"),
    "authorization change before installation": lambda w: w.set_denied({"synthetic:res:issue-1"}),
    "policy lineage rotation before installation": lambda w: w.m.rotate_policy_lineage("authority re-bootstrapped"),
}


@pytest.mark.parametrize("transition", sorted(TRANSITIONS))
def test_a_transition_between_read_and_install_makes_the_candidate_stale(world, transition):
    if transition == "coverage regained during compilation":
        world.m.coverage_lost(T, SRC, SCOPES[R], "x")
        world.reconcile(SCOPES[R], "synthetic:rec:pre")
    candidate, fence = prepared(world)
    TRANSITIONS[transition](world)
    assert world.m.install(fence, candidate) == "stale"
    assert world.m.lookup(T, "k") is None


def test_declared_but_uncertified_coverage_is_refused(world):
    world.m.register_scope(T, SRC, "project-400", [("issue", "jira:demo:project:400")])   # never reconciled
    candidate, fence = prepared(world, coverage=(("issue", P), ("issue", "jira:demo:project:400")))
    with pytest.raises(LedgerIntegrityError):
        world.m.install(fence, candidate)
    assert world.m.lookup(T, "k") is None
    certified, fence = prepared(world, coverage=(("issue", P),))
    assert world.m.install(fence, certified) == "installed"


def test_coverage_never_registered_cannot_be_declared(world):
    candidate, fence = prepared(world, coverage=(("issue", "jira:demo:project:999"),))
    with pytest.raises(LedgerIntegrityError):
        world.m.install(fence, candidate)


def test_concurrent_installs_of_one_key_leave_one_complete_entry(world):
    candidates = [prepared(world, coverage=(("issue", P),)) for _ in range(6)]
    start, outcomes = threading.Barrier(len(candidates)), []

    def install(candidate, fence):
        start.wait(timeout=10)
        outcomes.append(world.m.install(fence, candidate))

    threads = [threading.Thread(target=install, args=c) for c in candidates]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert outcomes == ["installed"] * len(candidates)          # same fence: idempotent replacement
    with world.ledger.read_view(T) as view:
        counts = [view.conn.execute(f"SELECT COUNT(*) FROM {t} WHERE tenant = ?", (T,)).fetchone()[0]
                  for t in ("evidence", "predicate_guards", "coverage_dependencies")]
    assert counts == [1, len(set(candidates[0][0].guards)), 1]


def test_concurrent_invalidation_and_install_never_leave_ready_stale_evidence(world):
    for round_ in range(5):
        candidate, fence = prepared(world)
        go = threading.Barrier(2)
        results = {}

        def install():
            go.wait(timeout=10)
            results["install"] = world.m.install(fence, candidate)

        def write():
            go.wait(timeout=10)
            world.upsert(draft(10 + round_, 10 + round_, P))

        threads = [threading.Thread(target=install), threading.Thread(target=write)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        # Whichever committed first, the entry is never READY-and-reusable for the old data.
        record = world.m.reusable(T, "k")
        if results["install"] == "installed":
            assert record is None and world.state("k") == "DIRTY"   # write came after: dependency fired
        else:
            assert results["install"] == "stale"


def test_interrupted_install_rolls_back_completely_and_survives_restart(world, tmp_path):
    first, fence = prepared(world, coverage=(("issue", P),))
    assert world.m.install(fence, first) == "installed"
    before = world.m.lookup(T, "k")
    conn = sqlite3.connect(tmp_path / "ledger.db")
    conn.execute("CREATE TRIGGER interrupt BEFORE INSERT ON coverage_dependencies "
                 "BEGIN SELECT RAISE(ABORT, 'simulated crash'); END")
    conn.commit()
    second, fence = prepared(world, coverage=(("issue", P),))
    with pytest.raises(sqlite3.DatabaseError):
        world.m.install(fence, second)              # fails after the old postings were deleted in-transaction
    assert world.m.lookup(T, "k") == before         # nothing partial: the old complete entry is intact
    conn.execute("DROP TRIGGER interrupt")
    conn.commit()
    conn.close()
    world.ledger.close()
    reopened = World.__new__(World)
    reopened.ledger = Ledger(tmp_path / "ledger.db", synchronous="NORMAL")
    from tide.maintenance import Maintenance
    m = Maintenance(reopened.ledger)
    assert m.lookup(T, "k") == before and m.reusable(T, "k") is not None
    with reopened.ledger.read_view(T) as view:
        assert view.conn.execute("SELECT COUNT(*) FROM coverage_dependencies WHERE tenant = ?",
                                 (T,)).fetchone()[0] == 1
    reopened.ledger.close()
    world.ledger = Ledger(tmp_path / "ledger.db", synchronous="NORMAL")   # fixture teardown closes it


def test_release_store_exposes_its_clock_publicly(tmp_path):
    from datetime import datetime, timezone
    instant = datetime(2026, 12, 22, tzinfo=timezone.utc)
    with Ledger(tmp_path / "r.db") as ledger:
        store = ReleaseStore(ledger, clock=lambda: instant)
        assert store.now() == store._now() == int(instant.timestamp() * 1_000_000)
