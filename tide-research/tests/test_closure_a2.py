"""Phase 2 closure, A2 side (Arnold): requirements B to E and G of the closure brief.

B  old/new event completeness: moves, deletes, rejections; no delivery silently disappears
C  missed project-move detection (write side; the read side is the move frontier, test_certification_vt)
D  historical correction and delayed reconciliation; restore reproduces historical answers
E  coverage loss: explicit unknown coverage, invalidation, recertification only after reconciliation
G  fenced permission refresh, concurrent installs, restore invalidates cached answers and releases

Everything runs on the real SQLite ledger and A2 maintenance with synthetic data and fake source
transports (no network, no Neo4j, no PostgreSQL). Guards come from the test stand-in for A1.
"""

import random
import threading
from dataclasses import replace
from datetime import timedelta

import pytest

from issue_examples import result_shape
from test_connectors import (
    P100, P200, T0 as JT0, FakeHttp, JiraSource, evaluate_at, hist, jira_adapter, jira_world,
)
from test_maintenance_a2 import AT, P, PRINCIPAL, Q, R, SCOPES, SRC, T, T0, World, draft, sound_guards
from tide.connectors.core import RetryPolicy, SyncRunner
from tide.dependencies import LogicalGuard
from tide.evaluator import evaluate
from tide.events import ChangeEvent, VersionDraft
from tide.issue_model import CountOpenHighPriorityQuery, OpenHighPriorityQuery
from tide.maintenance import EvidenceDraft, Maintenance
from tide.model import AuthorizationContext, Ownership, ServiceOwnersQuery, SnapshotPoint, SourceReference, TimeBasis
from tide.ops import backup, restore, verify
from tide.release import Authority, ReleaseStore
from tide.store import Ledger, LedgerIntegrityError, SqliteIssueSnapshotReader, SqliteSnapshotReader

DAY = timedelta(days=1)
MOVE = T0 + 5 * DAY


@pytest.fixture
def world(tmp_path):
    w = World(tmp_path / "ledger.db")
    yield w
    w.ledger.close()


def answer(ledger, query, valid_at, known_epoch=None):
    """Fresh B0 over any ledger file (all resources readable)."""
    point = SnapshotPoint(valid_at, ledger.head() if known_epoch is None else known_epoch)
    snapshot = SqliteIssueSnapshotReader(ledger)(tenant=T, query=query, point=point)
    result = evaluate(query, snapshot, AuthorizationContext(PRINCIPAL, 0), lambda c, r: True, requested_point=point,
                      requested_mapping=snapshot.mapping.identity if snapshot.mapping else None)
    return result_shape(result)


def count(ledger, project, valid_at, known_epoch=None):
    return answer(ledger, CountOpenHighPriorityQuery(project), valid_at, known_epoch)


def moved(n, version_p, version_q, *, at=MOVE, keep_history=True):
    """Issue n in P until ``at``, then in Q. ``keep_history=False`` is a partial image (Q part only)."""
    in_p = replace(draft(n, version_p, P), valid_to=at)
    in_q = replace(draft(n, version_q, Q), valid_from=at)
    return (in_p, in_q) if keep_history else (in_q,)


def event(world, fact_id, drafts, scope, *, event_id, seq=None, operation=None):
    world.events += 1
    if seq is None:
        world.seq[scope] += 1
        seq = world.seq[scope]
    return ChangeEvent(T, event_id, SRC, scope, seq, operation or ("upsert" if drafts else "delete"), fact_id,
                       "issue", T0 + timedelta(minutes=world.events), tuple(drafts))


def status(world, project):
    return world.m.scope_status(T, SRC, SCOPES[project])["status"]


# ---------------------------------------------------------------- B: old/new image completeness

def test_a_move_dirties_evidence_through_both_images_and_is_audited(world):
    world.upsert(draft(1, 1, P))
    for project in (P, Q):
        assert world.compile(f"k:{project}", CountOpenHighPriorityQuery(project))[0] == "installed"
    receipt = world.send("issue-1", moved(1, "1a", "2"), scope=SCOPES[Q])
    assert receipt.disposition == "applied" and receipt.dirty_count == 2
    assert world.state(f"k:{P}") == world.state(f"k:{Q}") == "DIRTY"   # old image (P) and new image (Q)
    audit = world.m.move_audit(T, "issue-1")
    assert [(a["kind"], a["from_partition"], a["to_partition"], a["decertified_scope"]) for a in audit] == [
        ("moved", P, Q, None)]
    assert status(world, P) == status(world, Q) == "complete"           # complete images: no decertification
    assert count(world.ledger, P, T0 + DAY)["visible_count"] == 1
    assert count(world.ledger, P, AT)["visible_count"] == 0
    assert count(world.ledger, Q, AT)["visible_count"] == 1


def test_a_delete_dirties_evidence_through_the_old_image(world):
    world.upsert(draft(1, 1, P))
    world.compile("k", OpenHighPriorityQuery(P))
    assert world.delete("issue-1").dirty_count == 1 and world.state("k") == "DIRTY"


def test_a_rejected_event_is_recorded_and_decertifies_its_scope(world):
    world.upsert(draft(1, 1, P))
    world.compile("k", CountOpenHighPriorityQuery(P))
    head = world.ledger.head()
    bad = event(world, "issue-1", [draft(1, 2, P)], SCOPES[Q], event_id="synthetic:event:outside")
    receipt = world.m.submit(bad)
    assert (receipt.status, receipt.disposition) == ("rejected", "rejected")
    assert world.ledger.head() == head + 1                                 # durable, in its own unit
    [row] = world.m.rejections(T)
    assert row["event_id"] == "synthetic:event:outside" and "outside scope" in row["reason"]
    assert status(world, Q) == "gap" and world.state("k") == "DIRTY"     # frontier evidence dirtied
    assert count(world.ledger, Q, AT) == {"status": "insufficient_data"}
    assert count(world.ledger, P, AT) == {"status": "insufficient_data"}   # Q is in P's frontier
    assert world.m.submit(bad).status == "rejected"
    assert world.m.rejections(T)[0]["attempts"] == 2                     # redelivery is attempted again
    world.reconcile(SCOPES[Q], "q")
    assert count(world.ledger, P, AT)["visible_count"] == 1


def test_a_reused_event_id_with_another_payload_is_rejected_not_raised(world):
    first = event(world, "issue-1", [draft(1, 1, P)], SCOPES[P], event_id="synthetic:event:same")
    assert world.m.submit(first).disposition == "applied"
    second = replace(first, drafts=(draft(1, 2, P),))
    receipt = world.m.submit(second)
    assert receipt.status == "rejected" and "IdempotencyConflict" in world.m.rejections(T)[0]["reason"]
    assert status(world, P) == "gap"
    assert world.m.submit(first).status == "duplicate"                    # the original receipt is kept


def test_an_event_for_an_unregistered_scope_is_recorded(world):
    receipt = world.m.submit(ChangeEvent(T, "synthetic:event:nowhere", SRC, "project-999", 1, "upsert", "issue-9",
                                         "issue", T0, (draft(9, 1, P),)))
    assert receipt.status == "rejected" and world.m.rejections(T)[0]["source_scope"] == "project-999"


def test_every_delivery_is_accounted_for(world):
    """Random deliveries (valid, out of scope, reused IDs, late, gaps, unknown, deletes): each event ID
    ends in change_events or event_rejections, and a scope that rejected an event is never complete
    until it reconciles."""
    rng = random.Random(11)
    submitted = set()
    for k in range(300):
        n, project = rng.randint(1, 5), rng.choice([P, Q, R, None])
        scope = SCOPES[project]
        roll = rng.random()
        eid = f"synthetic:event:{k}" if rng.random() > 0.05 else f"synthetic:event:{max(0, k - 3)}"
        if roll < 0.5:
            target = SCOPES[rng.choice([P, Q, R, None])] if rng.random() < 0.1 else scope
            item = event(world, f"issue-{n}", [draft(n, 1000 + k, project)], target, event_id=eid,
                         seq=(world.seq[target] + 2) if rng.random() < 0.05 else None)
        elif roll < 0.65:
            item = event(world, f"issue-{n}", [], scope, event_id=eid)
        elif roll < 0.75:
            item = event(world, f"issue-{n}", [], scope, event_id=eid, seq=1, operation="delete")
        elif roll < 0.82:
            item = event(world, f"issue-{n}", [], scope, event_id=eid, operation="unknown_change")
        else:
            world.m.reconcile(T, SRC, scope, through_sequence=world.seq[scope], snapshot={}, reconciliation_id=f"r{k}")
            continue
        receipt = world.m.submit(item)
        submitted.add(item.event_id)
        if receipt.status == "rejected" and item.source_scope in SCOPES.values():
            assert world.m.scope_status(T, SRC, item.source_scope)["status"] != "complete"
    conn = world.ledger._connect()
    try:
        recorded = {r[0] for r in conn.execute("SELECT event_id FROM change_events UNION "
                                               "SELECT event_id FROM event_rejections")}
    finally:
        conn.close()
    assert submitted <= recorded and len(submitted) > 200
    assert world.m.rejections(T)                                          # the stream did exercise rejections


# ---------------------------------------------------------------- C: missed project moves

def test_a_partial_move_image_decertifies_both_scopes_until_history_is_restored(world):
    world.upsert(draft(1, 1, P))
    receipt = world.send("issue-1", moved(1, "1a", "2", keep_history=False), scope=SCOPES[Q])
    assert receipt.disposition == "applied"
    assert status(world, P) == "gap" and status(world, Q) == "gap"
    [audit] = [a for a in world.m.move_audit(T, "issue-1") if a["kind"] == "withdrawn"]
    assert (audit["from_partition"], audit["decertified_scope"]) == (P, f"{SRC}/{SCOPES[P]}")
    assert (audit["valid_from"], audit["valid_to"]) == (int(T0.timestamp() * 10**6), int(MOVE.timestamp() * 10**6))
    # The lost interval is never served as a wrong exact answer:
    assert count(world.ledger, P, T0 + DAY) == {"status": "insufficient_data"}
    assert count(world.ledger, Q, AT) == {"status": "insufficient_data"}
    # Q's reconciliation brings the complete history back; P certifies again after its own.
    world.m.reconcile(T, SRC, SCOPES[Q], through_sequence=world.seq[SCOPES[Q]],
                      snapshot={"issue-1": moved(1, "1a", "2")}, reconciliation_id="q")
    world.m.reconcile(T, SRC, SCOPES[P], through_sequence=world.seq[SCOPES[P]], snapshot={}, reconciliation_id="p")
    assert count(world.ledger, P, T0 + DAY)["visible_count"] == 1
    assert count(world.ledger, P, AT)["visible_count"] == 0
    assert count(world.ledger, Q, AT)["visible_count"] == 1


def test_a_move_confirmed_during_reconciliation_decertifies_the_silent_destination(world):
    world.upsert(draft(1, 1, P))
    out = world.m.reconcile(T, SRC, SCOPES[P], through_sequence=world.seq[SCOPES[P]], snapshot={},
                            reconciliation_id="p", moved_out={"issue-1": moved(1, "1a", "2")})
    assert out["moved_out"] == 1 and out["deleted"] == 0 and out["decertified"] == [f"{SRC}/{SCOPES[Q]}"]
    assert status(world, P) == "complete" and status(world, Q) == "gap"
    assert count(world.ledger, Q, AT) == {"status": "insufficient_data"}   # never a wrong exact 0
    assert count(world.ledger, P, T0 + DAY) == {"status": "insufficient_data"}  # Q is in P's frontier
    world.m.reconcile(T, SRC, SCOPES[Q], through_sequence=world.seq[SCOPES[Q]],
                      snapshot={"issue-1": moved(1, "1a", "2")}, reconciliation_id="q")
    assert count(world.ledger, Q, AT)["visible_count"] == 1
    assert count(world.ledger, P, T0 + DAY)["visible_count"] == 1        # history in P kept
    assert count(world.ledger, P, AT)["visible_count"] == 0


def test_moved_out_facts_must_actually_have_left(world):
    world.upsert(draft(1, 1, P))
    with pytest.raises(LedgerIntegrityError):
        world.m.reconcile(T, SRC, SCOPES[P], through_sequence=1, snapshot={}, reconciliation_id="x",
                          moved_out={"issue-1": (draft(1, 2, P),)})


def jira_move(source, http, issue="7"):
    source.put(issue, "200", JT0, [hist("20", JT0 + 3 * DAY, ("project", "100", "200"))], "1", "100", JT0 + 3 * DAY)
    source.install(http)


def test_jira_reconciliation_detects_a_move_the_destination_feed_missed(tmp_path):
    ledger, m = jira_world(tmp_path)
    source, http = JiraSource(), FakeHttp()
    source.put("7", "100", JT0, [], "1", "100", JT0)
    source.install(http)
    r100, r200 = SyncRunner(m, jira_adapter(http, "100"), T), SyncRunner(m, jira_adapter(http, "200"), T)
    r100.sync_incremental()
    r100.reconcile("a"), r200.reconcile("a")
    jira_move(source, http)                                               # project 200's feed never ran
    before, after = JT0 + 2 * DAY, JT0 + 4 * DAY
    assert r100.reconcile("b").status == "applied"
    assert [a["kind"] for a in m.move_audit(T)] == ["moved_out"]
    assert m.scope_status(T, "jira:demo", "project-200")["status"] == "gap"
    assert evaluate_at(ledger, CountOpenHighPriorityQuery(P200), after) == {"status": "insufficient_data"}
    assert evaluate_at(ledger, CountOpenHighPriorityQuery(P100), before) == {"status": "insufficient_data"}
    assert r200.reconcile("b").status == "applied"
    assert evaluate_at(ledger, CountOpenHighPriorityQuery(P200), after)["visible_count"] == 1
    assert evaluate_at(ledger, CountOpenHighPriorityQuery(P100), before)["visible_count"] == 1
    assert evaluate_at(ledger, CountOpenHighPriorityQuery(P100), after)["visible_count"] == 0
    ledger.close()


def test_jira_reconciliation_does_not_certify_when_a_vanished_issue_cannot_be_classified(tmp_path):
    ledger, m = jira_world(tmp_path)
    source, http = JiraSource(), FakeHttp()
    source.put("7", "100", JT0, [], "1", "100", JT0)
    source.install(http)
    runner = SyncRunner(m, jira_adapter(http, "100"), T, retry=RetryPolicy(max_attempts=1, sleep=lambda s: None))
    runner.sync_incremental()
    runner.reconcile("a")
    jira_move(source, http)
    from tide.connectors.core import Response
    http.route("/rest/api/3/issue/7", lambda p: Response(503, {"message": "down"}))
    assert runner.reconcile("b").status == "not_certified"
    assert m.scope_status(T, "jira:demo", "project-100")["status"] == "gap"
    conn = ledger._connect()
    try:
        assert conn.execute("SELECT COUNT(*) FROM fact_versions WHERE tx_to IS NULL").fetchone()[0] == 1   # not deleted
    finally:
        conn.close()
    ledger.close()


def test_jira_reconciliation_does_not_delete_on_an_ambiguous_404(tmp_path):
    """Jira's OpenAPI text for GET issue: 404 = "not found or the user does not have permission to view
    it". Deleted and moved-out-of-reach look the same, so the scope is not certified until an operator
    resolves the record (or a signed jira:issue_deleted webhook confirmed the deletion)."""
    ledger, m = jira_world(tmp_path)
    source, http = JiraSource(), FakeHttp()
    source.put("7", "100", JT0, [], "1", "100", JT0)
    source.install(http)
    runner = SyncRunner(m, jira_adapter(http, "100"), T)
    runner.sync_incremental()
    runner.reconcile("a")
    del source.issues["7"]
    assert runner.reconcile("b").status == "not_certified" and m.move_audit(T) == []
    assert evaluate_at(ledger, CountOpenHighPriorityQuery(P100), JT0 + DAY) == {"status": "insufficient_data"}
    runner.resolve_vanished("jira:demo:issue:7", "deleted")
    assert runner.reconcile("c").status == "applied"
    assert evaluate_at(ledger, CountOpenHighPriorityQuery(P100), JT0 + DAY)["visible_count"] == 0
    ledger.close()


# ---------------------------------------------------------------- D: corrections, late events, restore

def corrected(n=1):
    """Backdated correction: priority was LOW during [T0+5d, T0+10d). New version ids (L1)."""
    return (replace(draft(n, "c1", P), valid_to=T0 + 5 * DAY),
            replace(draft(n, "c2", P, priority="300"), valid_from=T0 + 5 * DAY, valid_to=T0 + 10 * DAY),
            replace(draft(n, "c3", P), valid_from=T0 + 10 * DAY))


def test_a_backdated_correction_keeps_what_was_known_before(world):
    world.upsert(draft(1, 1, P))
    known = world.ledger.head()
    world.compile("k", CountOpenHighPriorityQuery(P))
    world.send("issue-1", corrected(), scope=SCOPES[P])
    mid = T0 + 7 * DAY
    assert count(world.ledger, P, mid, known)["visible_count"] == 1        # what was believed then
    assert count(world.ledger, P, mid)["visible_count"] == 0               # corrected valid-time history
    assert count(world.ledger, P, T0 + DAY)["visible_count"] == 1
    assert count(world.ledger, P, T0 + 12 * DAY)["visible_count"] == 1
    assert world.state("k") == "DIRTY"
    conn = world.ledger._connect()
    try:
        old = conn.execute("SELECT valid_to, tx_to FROM fact_versions WHERE fact_id = 'issue-1' AND version = '1'").fetchone()
    finally:
        conn.close()
    assert old["valid_to"] is None and old["tx_to"] is not None           # closed in TT, never rewritten


def test_rewriting_a_stored_version_is_rejected_not_overwritten(world):
    world.upsert(draft(1, 1, P))
    rewrite = event(world, "issue-1", [draft(1, 1, P, status="9")], SCOPES[P], event_id="synthetic:event:rewrite")
    assert world.m.submit(rewrite).status == "rejected"
    conn = world.ledger._connect()
    try:
        rows = conn.execute("SELECT version, fields, tx_to FROM fact_versions WHERE fact_id = 'issue-1'").fetchall()
    finally:
        conn.close()
    assert len(rows) == 1 and rows[0]["tx_to"] is None and '"9"' not in rows[0]["fields"]
    assert status(world, P) == "gap"


def test_a_late_correction_waits_for_reconciliation(world):
    world.upsert(draft(1, 1, P))
    world.upsert(draft(1, 2, P, status="9"))
    known = world.ledger.head()
    late = world.send("issue-1", corrected(), scope=SCOPES[P], seq=1)
    assert late.disposition == "late_not_applied"
    assert count(world.ledger, P, AT) == {"status": "insufficient_data"}
    assert count(world.ledger, P, AT, known)["visible_count"] == 0
    world.m.reconcile(T, SRC, SCOPES[P], through_sequence=world.seq[SCOPES[P]],
                      snapshot={"issue-1": corrected()}, reconciliation_id="late")
    assert count(world.ledger, P, T0 + 7 * DAY)["visible_count"] == 0
    assert count(world.ledger, P, T0 + 12 * DAY)["visible_count"] == 1
    assert count(world.ledger, P, AT, known)["visible_count"] == 0         # history at the old epoch unchanged


def test_restore_and_delayed_reconciliation_reproduce_historical_answers(world, tmp_path):
    world.upsert(draft(1, 1, P))
    world.upsert(draft(2, 2, P))
    world.send("issue-2", moved(2, "2a", "3"), scope=SCOPES[Q])
    world.send("issue-1", corrected(), scope=SCOPES[P])
    epochs = list(range(2, world.ledger.head() + 1))
    instants = [T0 + DAY, T0 + 7 * DAY, AT]
    queries = [CountOpenHighPriorityQuery(P), CountOpenHighPriorityQuery(Q), OpenHighPriorityQuery(P)]

    def grid(ledger):
        return {(q.template, q.project_id, t, e): answer(ledger, q, t, e) for q in queries for t in instants for e in epochs}

    world.compile("k", CountOpenHighPriorityQuery(P))
    before = grid(world.ledger)
    assert any(v["status"] == "exact" for v in before.values())
    assert backup(world.ledger, tmp_path / "b.db").ok
    lineage, report = restore(tmp_path / "b.db", tmp_path / "restored.db")
    assert report.ok
    with Ledger(tmp_path / "restored.db") as restored:
        assert grid(restored) == before                                    # identical historical answers
        m = Maintenance(restored)
        assert m.lookup(T, "k").state == "DIRTY" and m.reusable(T, "k") is None
        # A delayed reconciliation arrives after the restore: issue-1 was in fact closed all along.
        m.reconcile(T, SRC, SCOPES[P], through_sequence=world.seq[SCOPES[P]],
                    snapshot={"issue-1": (draft(1, "9", P, status="9"),)}, reconciliation_id="delayed")
        after = grid(restored)
        assert after == before                                             # earlier epochs never change
        assert count(restored, P, T0 + 12 * DAY)["visible_count"] == 0     # the new epoch reflects it


# ---------------------------------------------------------------- E: coverage loss

def test_coverage_loss_is_unknown_never_empty_and_dirties_evidence(world):
    for key, query in (("count", CountOpenHighPriorityQuery(P)), ("list", OpenHighPriorityQuery(P))):
        shape = world.compile(key, query)[1]
        assert shape["status"] == "exact"                                  # certified and empty
    world.m.coverage_lost(T, SRC, SCOPES[P], "source unreachable")
    assert world.state("count") == world.state("list") == "DIRTY"
    reasons = {i["reason"] for i in world.m.invalidations(T)}
    assert "coverage" in reasons
    assert count(world.ledger, P, AT) == {"status": "insufficient_data"}
    assert answer(world.ledger, OpenHighPriorityQuery(P), AT) == {"status": "insufficient_data"}
    world.reconcile(SCOPES[P], "back")                                     # evidence re-established
    assert world.m.reusable(T, "count") is None                            # still needs a fresh compile
    assert world.compile("count", CountOpenHighPriorityQuery(P))[0] == "installed"
    assert world.m.reusable(T, "count").result["visible_count"] == 0


def test_coverage_loss_in_the_frontier_dirties_membership_evidence(world):
    world.upsert(draft(1, 1, P))
    world.compile("k", CountOpenHighPriorityQuery(P))
    world.m.coverage_lost(T, SRC, SCOPES[R], "listing failed")
    assert world.state("k") == "DIRTY" and count(world.ledger, P, AT) == {"status": "insufficient_data"}


def test_declared_coverage_dependencies_are_dirtied(world):
    world.upsert(draft(1, 1, P))
    fence = world.m.fence(T)
    draft_ = EvidenceDraft(T, "resolver-like", {"rows": []}, (), (), (LogicalGuard("resolves", "issue_id", "x"),),
                           fence.data_epoch, coverage=(("issue", P),))
    assert world.m.install(fence, draft_) == "installed"
    world.m.coverage_lost(T, SRC, SCOPES[P], "lost")
    assert world.state("resolver-like") == "DIRTY"


def test_a_scope_never_reconciled_proves_nothing(world):
    world.m.register_scope(T, SRC, "project-400", [("issue", "jira:demo:project:400")])
    assert count(world.ledger, "jira:demo:project:400", AT) == {"status": "insufficient_data"}


def test_service_owners_coverage_loss(tmp_path):
    with Ledger(tmp_path / "o.db") as ledger:
        m = Maintenance(ledger)
        m.register_scope(T, "sql:owners", "services", [("ownership", "registry:payments")])
        owner = VersionDraft("1", Ownership("registry:payments", "team:a"), T0, None, "synthetic:res:o1",
                             SourceReference("synthetic:source:o1", "1", "synthetic:res:o1"), TimeBasis.EFFECTIVE)
        m.reconcile(T, "sql:owners", "services", through_sequence=0, snapshot={"o1": (owner,)}, reconciliation_id="a")
        reader = SqliteSnapshotReader(ledger)
        query = ServiceOwnersQuery("registry:payments")
        assert reader(tenant=T, query=query, point=SnapshotPoint(AT, ledger.head())).complete
        m.coverage_lost(T, "sql:owners", "services", "database unreachable")
        assert not reader(tenant=T, query=query, point=SnapshotPoint(AT, ledger.head())).complete


# ---------------------------------------------------------------- G: fencing and invalidation

class AclOnly:
    source_instance, scope_id, partitions = "acl:demo", "tenant-acl", ()


def test_permissions_are_fetched_after_the_fence_and_a_racing_publisher_wins(world):
    runner = SyncRunner(world.m, AclOnly(), T)
    calls = []

    def fetch():
        calls.append(world.m.fence(T).policy_epoch)
        if len(calls) == 1:   # another worker publishes while this one is still fetching
            world.m.publish_permission_snapshot(T, "acl:demo", "tenant-acl", ["synthetic:res:a"])
        return ["synthetic:res:b"]

    result = runner.refresh_permissions(fetch)
    assert calls == [0, 1] and result["policy_epoch"] == 2                 # refused once, refetched under a new fence
    with pytest.raises(LedgerIntegrityError):
        calls.clear()
        runner.refresh_permissions(lambda: (world.m.publish_permission_snapshot(
            T, "acl:demo", "tenant-acl", ["synthetic:res:c"]), ["synthetic:res:d"])[1], attempts=1)
    assert world.m.fence(T).policy_epoch == 3                               # the racing publisher's epoch stands


def test_concurrent_workers_install_only_under_the_current_fence(world):
    world.upsert(draft(1, 1, P))
    query = CountOpenHighPriorityQuery(P)
    ready, written = threading.Barrier(5), threading.Event()
    outcomes = {}

    def worker(i, wait_for_write):
        shape, snapshot, fence = world.evaluate(query)
        evidence = EvidenceDraft(T, f"w{i}", shape, (), (), sound_guards(query, snapshot), fence.data_epoch)
        if wait_for_write:
            ready.wait(timeout=10)
            written.wait(timeout=10)
        outcomes[i] = world.m.install(fence, evidence)

    threads = [threading.Thread(target=worker, args=(i, True)) for i in range(4)]
    for t in threads:
        t.start()
    ready.wait(timeout=10)
    world.upsert(draft(2, 2, P))                                            # a writer commits between read and install
    written.set()
    for t in threads:
        t.join()
    assert set(outcomes.values()) == {"stale"}
    outcomes.clear()
    threads = [threading.Thread(target=worker, args=(i, False)) for i in range(4, 8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert set(outcomes.values()) == {"installed"}


def test_restore_invalidates_cached_answers_and_releases_before_reads(world, tmp_path):
    world.upsert(draft(1, 1, P))
    shape, snapshot, fence = world.evaluate(CountOpenHighPriorityQuery(P))
    world.compile("k", CountOpenHighPriorityQuery(P))
    store = ReleaseStore(world.ledger)
    authority = Authority(T, PRINCIPAL.principal_id, fence.policy_epoch, 1)
    release = store.seal(fence, authority, "request", b"{}", ttl_seconds=60, authority_check=lambda: True)
    assert backup(world.ledger, tmp_path / "b.db").ok
    lineage, report = restore(tmp_path / "b.db", tmp_path / "r.db")
    assert report.ok and verify(tmp_path / "r.db").ok
    with Ledger(tmp_path / "r.db") as restored:
        m = Maintenance(restored)
        assert m.lookup(T, "k").state == "DIRTY" and m.reusable(T, "k") is None
        assert any(i["reason"] == "restore" for i in m.invalidations(T))
        old = EvidenceDraft(T, "k2", shape, (), (), sound_guards(CountOpenHighPriorityQuery(P), snapshot),
                            fence.data_epoch)
        assert m.install(fence, old) == "stale"                              # a pre-restore fence never installs
        assert ReleaseStore(restored).get(release.release_id).void_reason == "lineage"
