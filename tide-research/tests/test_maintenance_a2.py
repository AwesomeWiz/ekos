"""A2 maintenance over the certified ledger (proposal r1 §2.4-§2.9; C-09 to C-11, C-13, C-15, C-16).

Covers event application, sequence gaps, late and unknown changes, reconciliation with deletion
discovery, policy epochs, fenced install, eviction, the outbox, fault injection, the spec §10 worked
example, and a randomized differential check of I1/I4: every READY entry that ``reusable`` returns
must equal a fresh B0 evaluation over the same ledger.

Guards here come from a test-only stand-in for A1's C-09 generator (Alen owns the real one).
"""

import random
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from issue_examples import result_shape
from tide.dependencies import TIME_BASIS, UNSCOPED, WILDCARD, Image, LogicalGuard, match, matching_evidence
from tide.evaluator import evaluate
from tide.events import ChangeEvent, EventValidationError, VersionDraft
from tide.issue_model import (
    CountOpenHighPriorityQuery, EntityId, Issue, IssuePriority, IssueStatus, IssueValue, OpenHighPriorityQuery,
    RecordKind, ValueState,
)
from tide.issue_snapshot import WorkflowMapping
from tide.maintenance import EvidenceDraft, Maintenance, evidence_id
from tide.model import AuthorizationContext, FactReference, Principal, SnapshotPoint, SourceReference, TimeBasis
from tide.store import IdempotencyConflict, Ledger, LedgerIntegrityError, SqliteIssueSnapshotReader

T = "synthetic:tenant"
SRC = "jira:demo"
P, Q, R = "jira:demo:project:100", "jira:demo:project:200", "jira:demo:project:300"
REV = "synthetic:jira-demo@1"
STATUS = {"1": IssueStatus.OPEN, "9": IssueStatus.CLOSED}
PRIORITY = {"100": IssuePriority.HIGH, "300": IssuePriority.LOW}
T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
AT = T0 + timedelta(days=30)
SCOPES = {P: "project-100", Q: "project-200", R: "project-300", None: "unscoped"}
PRINCIPAL = Principal(T, "synthetic:user:analyst")


# ---------------------------------------------------------------- builders

def issue_fields(n, project, status="1", priority="100"):
    return Issue(EntityId.parse(T, f"jira:demo:issue:{n}"), None if project is None else EntityId.parse(T, project),
                 RecordKind.ISSUE, IssueValue(ValueState.KNOWN, status, STATUS[status]),
                 IssueValue(ValueState.KNOWN, priority, PRIORITY[priority]), REV)


def draft(n, version, project, status="1", priority="100", basis=TimeBasis.EFFECTIVE, fact=None):
    resource = f"synthetic:res:{fact or f'issue-{n}'}"
    return VersionDraft(str(version), issue_fields(n, project, status, priority), T0, None, resource,
                        SourceReference(f"synthetic:source:{fact or n}", str(version), f"{resource}:{version}"), basis)


def project_guards(query, _snapshot):
    """The C-09 membership rule as drafted: the scope key plus project-less rows."""
    return (LogicalGuard("issue", "project_id", query.project_id), LogicalGuard("issue", "project_id", UNSCOPED))


def sound_guards(query, snapshot):
    """Adds the metadata guard B0 needs: any visible OBSERVED issue row of the source poisons membership."""
    return project_guards(query, snapshot) + (LogicalGuard("issue", TIME_BASIS, "observed"),)


def witnessed(shape):
    rows = shape.get("rows", shape.get("evidence", []))
    return tuple(sorted({FactReference(ref[0], ref[1], ref[2])
                         for row in rows for path in row["witnesses"] for ref in path}))


class World:
    def __init__(self, path, guards=sound_guards):
        self.ledger = Ledger(path, synchronous="NORMAL")
        mappings = [WorkflowMapping(EntityId.parse(T, p), REV, STATUS, PRIORITY) for p in (P, Q, R)]
        self.ledger.restore(T, [], head_epoch=1, mappings=mappings, unit_id="bootstrap")
        self.m = Maintenance(self.ledger)
        self.reader = SqliteIssueSnapshotReader(self.ledger)
        self.guards = guards
        self.seq = {scope: 0 for scope in SCOPES.values()}
        self.facts: dict[str, VersionDraft] = {}  # model: open draft per fact id
        self.denied = [frozenset()]               # denied resources by policy epoch
        self.events = 0
        for project, scope in SCOPES.items():
            self.m.register_scope(T, SRC, scope, [("issue", UNSCOPED if project is None else project)])
            self.m.reconcile(T, SRC, scope, through_sequence=0, snapshot={}, reconciliation_id="initial")

    # -- events
    def send(self, fact_id, drafts, *, scope, operation=None, seq=None, event_id=None):
        self.events += 1
        if seq is None:
            self.seq[scope] += 1
            seq = self.seq[scope]
        else:
            self.seq[scope] = max(self.seq[scope], seq)
        operation = operation or ("upsert" if drafts else "delete")
        event = ChangeEvent(T, event_id or f"synthetic:event:{self.events}", SRC, scope, seq, operation, fact_id,
                            "issue", T0 + timedelta(minutes=self.events), tuple(drafts))
        receipt = self.m.apply(event)
        if receipt.status == "applied" and receipt.disposition in ("applied", "applied_after_gap"):
            if drafts:
                self.facts[fact_id] = drafts[0]
            else:
                self.facts.pop(fact_id, None)
        return receipt

    def upsert(self, d, fact_id=None, **kw):
        fact_id = fact_id or f"issue-{d.fields.issue_id.native_id}"
        project = None if d.fields.project_id is None else d.fields.project_id.token
        return self.send(fact_id, [d], scope=SCOPES[project], **kw)

    def delete(self, fact_id, **kw):
        current = self.facts[fact_id].fields.project_id
        return self.send(fact_id, [], scope=SCOPES[None if current is None else current.token], **kw)

    def scope_snapshot(self, scope):
        project = next(p for p, s in SCOPES.items() if s == scope)
        return {fid: (d,) for fid, d in self.facts.items()
                if (None if d.fields.project_id is None else d.fields.project_id.token) == project}

    def reconcile(self, scope, rid, snapshot=None):
        snapshot = self.scope_snapshot(scope) if snapshot is None else snapshot
        out = self.m.reconcile(T, SRC, scope, through_sequence=self.seq[scope], snapshot=snapshot,
                               reconciliation_id=rid)
        project = next(p for p, s in SCOPES.items() if s == scope)
        for fid in [f for f, d in self.facts.items()
                    if (None if d.fields.project_id is None else d.fields.project_id.token) == project]:
            del self.facts[fid]
        self.facts.update({fid: drafts[0] for fid, drafts in snapshot.items()})
        return out

    # -- policy
    def can_read(self, context, resource):
        return resource not in self.denied[context.policy_epoch]

    def set_denied(self, resources):
        self.denied.append(frozenset(resources))
        result = self.m.apply_policy_change(T, f"synthetic:policy:{len(self.denied)}", {"deny": sorted(resources)})
        assert result["policy_epoch"] == len(self.denied) - 1

    # -- A1 stand-in
    def evaluate(self, query):
        point = SnapshotPoint(AT, self.ledger.head())
        snapshot, fence = self.reader.snapshot_and_fence(tenant=T, query=query, point=point)
        result = evaluate(query, snapshot, AuthorizationContext(PRINCIPAL, fence.policy_epoch), self.can_read,
                          requested_point=point,
                          requested_mapping=snapshot.mapping.identity if snapshot.mapping else None)
        return result_shape(result), snapshot, fence

    def compile(self, key, query, *, guards=None):
        shape, snapshot, fence = self.evaluate(query)
        evidence = EvidenceDraft(T, key, shape, (), witnessed(shape), (guards or self.guards)(query, snapshot),
                                 snapshot.point.known_epoch)   # the epoch actually evaluated
        return self.m.install(fence, evidence), shape

    def state(self, key):
        record = self.m.lookup(T, key)
        return None if record is None else record.state


def count_of(shape):
    return shape.get("visible_count")


@pytest.fixture
def world(tmp_path):
    return World(tmp_path / "ledger.db")


# ---------------------------------------------------------------- event envelope

def test_event_envelope_validation():
    d = draft(1, 1, P)
    with pytest.raises(EventValidationError):
        ChangeEvent(T, "e", SRC, "s", 1, "upsert", "f", "issue", T0)
    with pytest.raises(EventValidationError):
        ChangeEvent(T, "e", SRC, "s", 1, "delete", "f", "issue", T0, (d,))
    with pytest.raises(EventValidationError):
        ChangeEvent(T, "e", SRC, "s", 0, "upsert", "f", "issue", T0, (d,))
    with pytest.raises(EventValidationError):
        ChangeEvent(T, "e", SRC, "s", 1, "upsert", "f", "ownership", T0, (d,))
    with pytest.raises(EventValidationError):
        ChangeEvent(T, "e", SRC, "s", 1, "upsert", "f", "issue", T0, (d, d))
    with pytest.raises(EventValidationError):
        ChangeEvent(T, "e", SRC, "s", 1, "move", "f", "issue", T0)
    a = ChangeEvent(T, "e", SRC, "s", 1, "upsert", "f", "issue", T0, (d,))
    b = ChangeEvent(T, "e", SRC, "s", 1, "upsert", "f", "issue", T0, (draft(1, 1, Q),))
    assert a.payload_hash() != b.payload_hash()


# ---------------------------------------------------------------- apply

def test_apply_is_idempotent_and_rejects_a_changed_payload(world):
    first = world.upsert(draft(1, 1, P), event_id="synthetic:event:x")
    head = world.ledger.head()
    again = world.m.apply(ChangeEvent(T, "synthetic:event:x", SRC, SCOPES[P], 1, "upsert", "issue-1", "issue",
                                      T0 + timedelta(minutes=1), (draft(1, 1, P),)))
    assert (again.status, again.committed_epoch) == ("duplicate", first.committed_epoch)
    assert world.ledger.head() == head
    with pytest.raises(IdempotencyConflict):
        world.m.apply(ChangeEvent(T, "synthetic:event:x", SRC, SCOPES[P], 1, "upsert", "issue-1", "issue",
                                  T0 + timedelta(minutes=1), (draft(1, 2, P),)))


def test_resending_identical_state_changes_nothing(world):
    world.upsert(draft(1, 1, P))
    data = world.ledger.heads(T).data_epoch
    receipt = world.upsert(draft(1, 1, P))
    assert receipt.disposition == "applied"
    assert world.ledger.heads(T).data_epoch == data


def test_reused_version_id_with_other_content_is_rejected_atomically(world):
    world.upsert(draft(1, 1, P))
    head = world.ledger.head()
    with pytest.raises(LedgerIntegrityError):
        world.upsert(draft(1, 1, P, status="9"))
    assert world.ledger.head() == head


def test_scope_membership_is_enforced(world):
    head = world.ledger.head()
    with pytest.raises(LedgerIntegrityError):
        world.send("issue-1", [draft(1, 1, P)], scope=SCOPES[Q])
    assert world.ledger.head() == head
    world.upsert(draft(1, 1, P))
    with pytest.raises(LedgerIntegrityError):  # a pure deletion must come from the scope holding the fact
        world.send("issue-1", [], scope=SCOPES[Q])


def test_sequence_gap_decertifies_until_reconciliation(world):
    query = CountOpenHighPriorityQuery(P)
    world.upsert(draft(1, 1, P))
    assert world.evaluate(query)[0]["visible_count"] == 1
    receipt = world.upsert(draft(2, 2, P), seq=world.seq[SCOPES[P]] + 2)
    assert receipt.disposition == "applied_after_gap"
    assert world.m.scope_status(T, SRC, SCOPES[P])["status"] == "gap"
    assert world.evaluate(query)[0] == {"status": "insufficient_data"}
    out = world.reconcile(SCOPES[P], "synthetic:rec:1")
    assert out["changed_facts"] == 0
    assert world.m.scope_status(T, SRC, SCOPES[P])["status"] == "complete"
    assert world.evaluate(query)[0]["visible_count"] == 2


def test_late_event_is_recorded_but_never_applied(world):
    world.upsert(draft(1, 1, P))
    world.upsert(draft(1, 2, P, status="9"))
    late = world.send("issue-1", [draft(1, 3, P)], scope=SCOPES[P], seq=1)
    assert late.disposition == "late_not_applied"
    assert world.m.scope_status(T, SRC, SCOPES[P])["status"] == "gap"
    world.reconcile(SCOPES[P], "synthetic:rec:late")
    assert world.evaluate(CountOpenHighPriorityQuery(P))[0]["visible_count"] == 0


def test_unknown_change_invalidates_broadly_and_blocks_reuse(world):
    world.upsert(draft(1, 1, P))
    assert world.compile("k:p", CountOpenHighPriorityQuery(P))[0] == "installed"
    assert world.compile("k:q", CountOpenHighPriorityQuery(Q))[0] == "installed"
    receipt = world.send("issue-7", [], scope=SCOPES[R], operation="unknown_change")
    assert receipt.disposition == "unknown_change" and receipt.dirty_count == 2
    assert world.m.reusable(T, "k:p") is None
    assert world.evaluate(CountOpenHighPriorityQuery(R))[0] == {"status": "insufficient_data"}
    world.reconcile(SCOPES[R], "synthetic:rec:unknown")
    assert world.evaluate(CountOpenHighPriorityQuery(R))[0]["visible_count"] == 0


def test_reconcile_discovers_deletions_and_is_idempotent(world):
    for n in (1, 2, 3):
        world.upsert(draft(n, n, P))
    snapshot = {"issue-1": (draft(1, 1, P),), "issue-3": (draft(3, 30, P, status="9"),)}
    out = world.reconcile(SCOPES[P], "synthetic:rec:2", snapshot)
    assert (out["changed_facts"], out["deleted"]) == (2, 1)
    assert world.evaluate(CountOpenHighPriorityQuery(P))[0]["visible_count"] == 1
    again = world.m.reconcile(T, SRC, SCOPES[P], through_sequence=world.seq[SCOPES[P]], snapshot=snapshot,
                              reconciliation_id="synthetic:rec:2")
    assert again["status"] == "duplicate"
    with pytest.raises(IdempotencyConflict):
        world.m.reconcile(T, SRC, SCOPES[P], through_sequence=world.seq[SCOPES[P]], snapshot={},
                          reconciliation_id="synthetic:rec:2")


def test_reconcile_rejects_facts_outside_its_scope(world):
    with pytest.raises(LedgerIntegrityError):
        world.m.reconcile(T, SRC, SCOPES[P], through_sequence=0, snapshot={"issue-1": (draft(1, 1, Q),)},
                          reconciliation_id="synthetic:rec:bad")


# ---------------------------------------------------------------- install, fence, reuse

def test_install_requires_guards_and_known_versions(world):
    _, snapshot, fence = world.evaluate(CountOpenHighPriorityQuery(P))
    with pytest.raises(LedgerIntegrityError):
        world.m.install(fence, EvidenceDraft(T, "k", {}, (), (), (), fence.data_epoch))
    ghost = FactReference(T, "issue-9", "1")
    with pytest.raises(LedgerIntegrityError):
        world.m.install(fence, EvidenceDraft(T, "k", {}, (), (ghost,), project_guards(CountOpenHighPriorityQuery(P), snapshot),
                                             fence.data_epoch))
    assert world.m.lookup(T, "k") is None


def test_install_is_stale_when_any_head_moved_after_the_read(world):
    query = CountOpenHighPriorityQuery(P)
    for move in (lambda: world.upsert(draft(5, 5, R)),          # unrelated data still moves data_epoch
                 lambda: world.set_denied({"synthetic:x"}),
                 lambda: world.upsert(draft(6, 6, R), seq=world.seq[SCOPES[R]] + 5)):
        shape, snapshot, fence = world.evaluate(query)
        move()
        evidence = EvidenceDraft(T, "k", shape, (), (), project_guards(query, snapshot), fence.data_epoch)
        assert world.m.install(fence, evidence) == "stale"
        assert world.m.lookup(T, "k") is None


def test_install_refuses_an_answer_evaluated_before_the_fence_data_epoch(world):
    """The race of a head read before the read view opens: the snapshot is at the old epoch, the fence
    (read inside the view) already carries the newer data epoch. The answer must not install as latest."""
    query = CountOpenHighPriorityQuery(P)
    world.upsert(draft(1, 1, P))
    old = world.ledger.head()
    world.upsert(draft(2, 2, P))                                 # lands between the head read and the view
    snapshot, fence = world.reader.snapshot_and_fence(tenant=T, query=query, point=SnapshotPoint(AT, old))
    assert snapshot.point.known_epoch < fence.data_epoch
    evidence = EvidenceDraft(T, "k", {"visible_count": 1}, (), (), sound_guards(query, snapshot),
                             snapshot.point.known_epoch)
    assert world.m.install(fence, evidence) == "stale" and world.m.lookup(T, "k") is None
    assert world.compile("k", query)[0] == "installed"           # evaluated at the head: accepted


def test_source_dependencies_are_verified_against_the_dependent_fact_versions(world):
    """S-1: sources are not indexed separately. A source reference is part of the immutable fact version
    that carries it, so a source change is a new version and the record dependency fires; install checks
    that every cited source is carried by a dependent version."""
    query = CountOpenHighPriorityQuery(P)
    world.upsert(draft(1, 1, P))
    shape, snapshot, fence = world.evaluate(query)
    refs = witnessed(shape)
    carried = draft(1, 1, P).source
    ok = EvidenceDraft(T, "k", shape, (), refs, sound_guards(query, snapshot), fence.data_epoch, sources=(carried,))
    assert world.m.install(fence, ok) == "installed"
    foreign = SourceReference(carried.source_id, "999", carried.resource_id)       # a version nobody carries
    bad = EvidenceDraft(T, "k2", shape, (), refs, sound_guards(query, snapshot), fence.data_epoch, sources=(foreign,))
    with pytest.raises(LedgerIntegrityError):
        world.m.install(fence, bad)
    assert world.m.lookup(T, "k2") is None
    receipt = world.upsert(draft(1, 2, P))            # the source moves to version 2: a new fact version
    assert receipt.dirty_count == 1 and world.state("k") == "DIRTY"
    assert any(i["reason"] == "record" for i in world.m.invalidations(T))


def test_install_bypasses_oversized_evidence(tmp_path):
    w = World(tmp_path / "l.db")
    w.m.max_evidence_bytes = 10
    assert w.compile("k", CountOpenHighPriorityQuery(P))[0] == "bypassed"
    assert w.m.lookup(T, "k") is None


def test_reinstall_atomically_replaces_postings(world):
    query = CountOpenHighPriorityQuery(P)
    world.compile("k", query, guards=lambda q, s: (LogicalGuard("issue", "project_id", R),))
    world.compile("k", query)  # replaces: the R guard must be gone
    world.upsert(draft(1, 1, R))
    assert world.state("k") == "READY"
    world.upsert(draft(2, 2, P))
    assert world.state("k") == "DIRTY"


def test_evict_removes_the_entry_and_every_posting(world):
    world.upsert(draft(1, 1, P))
    world.compile("k", OpenHighPriorityQuery(P))
    assert world.m.evict(T, "k") is True
    conn = sqlite3.connect(world.ledger.path)
    eid = evidence_id(T, "k")
    for table in ("evidence", "witnesses", "record_dependencies", "predicate_guards"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table} WHERE evidence_id = ?", (eid,)).fetchone()[0] == 0
    conn.close()
    assert world.m.evict(T, "k") is False


def test_policy_epoch_blocks_reuse_without_dirtying(world):
    world.upsert(draft(1, 1, P))
    world.compile("k", CountOpenHighPriorityQuery(P))
    assert world.m.reusable(T, "k") is not None
    world.set_denied({"synthetic:res:issue-1"})
    assert world.state("k") == "READY" and world.m.reusable(T, "k") is None
    assert world.m.apply_policy_change(T, "synthetic:policy:2", {"deny": ["synthetic:res:issue-1"]})["status"] == "duplicate"
    with pytest.raises(IdempotencyConflict):
        world.m.apply_policy_change(T, "synthetic:policy:2", {"deny": []})


# ---------------------------------------------------------------- §10 worked example

def test_spec_section_10_worked_example(world):
    count_p, count_q, count_r = (CountOpenHighPriorityQuery(x) for x in (P, Q, R))
    world.upsert(draft(1, 1, P))
    world.upsert(draft(2, 2, P))
    world.upsert(draft(4, 4, R))
    for key, query in (("p", count_p), ("q", count_q), ("r", count_r)):
        assert world.compile(key, query)[0] == "installed"
    assert world.m.reusable(T, "p").result["visible_count"] == 2
    assert world.m.reusable(T, "q").result["visible_count"] == 0       # empty result is still guarded

    world.upsert(draft(3, 3, P))                                         # insert I3 into P
    assert (world.state("p"), world.state("q"), world.state("r")) == ("DIRTY", "READY", "READY")
    assert world.compile("p", count_p)[1]["visible_count"] == 3

    world.upsert(draft(3, 31, Q))                                        # move I3 from P to Q
    assert (world.state("p"), world.state("q"), world.state("r")) == ("DIRTY", "DIRTY", "READY")
    assert world.compile("p", count_p)[1]["visible_count"] == 2
    assert world.compile("q", count_q)[1]["visible_count"] == 1          # empty -> first insert

    world.set_denied({"synthetic:res:issue-1"})                          # revoke: new policy epoch
    assert world.m.reusable(T, "p") is None
    assert world.compile("p", count_p)[1]["visible_count"] == 1
    world.set_denied(set())                                              # grant back
    assert world.compile("p", count_p)[1]["visible_count"] == 2

    reasons = {(i["reason"], i["detail"]) for i in world.m.invalidations(T)}
    assert ("guard", f"issue.project_id={P}") in reasons
    assert world.state("r") == "READY"                                   # unrelated project never dirtied ...
    assert world.m.reusable(T, "r") is None                              # ... but stamped with an old policy epoch
    assert all(i["evidence_id"] != evidence_id(T, "r") for i in world.m.invalidations(T))


# ---------------------------------------------------------------- outbox

def test_outbox_delivery_ack_retry_and_dead_letter(world):
    world.upsert(draft(1, 1, P))
    world.upsert(draft(2, 2, P))
    messages = world.m.outbox_fetch("graph")
    assert [m["topic"] for m in messages].count("ledger.change") == 2
    assert all(a["seq"] < b["seq"] for a, b in zip(messages, messages[1:]))
    first, second = messages[0], messages[1]
    assert world.m.outbox_ack("graph", first["seq"], first["epoch"]) == first["seq"]
    assert world.m.outbox_ack("graph", 0, 0) == first["seq"]             # never backwards
    assert world.m.outbox_fetch("graph")[0]["seq"] == second["seq"]
    assert world.m.outbox_fail("graph", second["seq"], "neo4j down", max_attempts=2) == "retry"
    assert world.m.outbox_fetch("graph")[0]["seq"] == second["seq"]      # a retrying message is redelivered
    assert world.m.outbox_fail("graph", second["seq"], "neo4j down", max_attempts=2) == "dead_lettered"
    assert second["seq"] not in {m["seq"] for m in world.m.outbox_fetch("graph")}
    assert world.m.dead_letters("graph")[0]["seq"] == second["seq"]
    assert world.m.outbox_fetch("search")[0]["seq"] == messages[0]["seq"]  # projections are independent


# ---------------------------------------------------------------- fault injection (I6)

@pytest.mark.parametrize("stage", ["_mark_dirty", "_outbox", "_set_scope_status"])
def test_a_failure_anywhere_in_the_unit_rolls_everything_back(world, monkeypatch, stage):
    world.upsert(draft(1, 1, P))
    world.compile("k", CountOpenHighPriorityQuery(P))
    before = (world.ledger.head(), world.ledger.heads(T), len(world.m.outbox_fetch("graph")))

    def boom(*args, **kwargs):
        raise RuntimeError("injected crash")

    monkeypatch.setattr(world.m, stage, boom)
    with pytest.raises(RuntimeError):
        world.m.apply(ChangeEvent(T, "synthetic:event:crash", SRC, SCOPES[P], 2, "upsert", "issue-2", "issue", T0,
                                  (draft(2, 2, P),)))
    monkeypatch.undo()
    assert (world.ledger.head(), world.ledger.heads(T), len(world.m.outbox_fetch("graph"))) == before
    assert world.state("k") == "READY"
    assert world.m.scope_status(T, SRC, SCOPES[P])["last_sequence"] == 1
    replay = world.m.apply(ChangeEvent(T, "synthetic:event:crash", SRC, SCOPES[P], 2, "upsert", "issue-2", "issue",
                                       T0, (draft(2, 2, P),)))
    assert replay.status == "applied" and world.state("k") == "DIRTY"


# ---------------------------------------------------------------- matching rule parity

def test_indexed_matching_agrees_with_the_reference_rule(tmp_path):
    rng = random.Random(7)
    ledger = Ledger(tmp_path / "l.db")
    kinds, values = ["project_id", "issue_id", "missing", TIME_BASIS], [P, Q, "jira:demo:issue:1", UNSCOPED,
                                                                         WILDCARD, "observed", "effective"]
    for trial in range(200):
        guards = {LogicalGuard("issue", rng.choice(kinds), rng.choice(values)) for _ in range(rng.randint(1, 4))}
        fields = {"project_id": rng.choice([P, Q, None]), "issue_id": rng.choice(["jira:demo:issue:1", "jira:demo:issue:2"]),
                  TIME_BASIS: rng.choice(["observed", "effective"])}
        image = Image(T, rng.choice(["issue", "resolves"]), fields)
        with ledger._write() as conn:
            conn.execute("DELETE FROM predicate_guards")
            conn.executemany("INSERT INTO predicate_guards VALUES (?, ?, ?, ?, ?)",
                             [(T, g.relation, g.key_kind, g.key_value, f"e{i}") for i, g in enumerate(sorted(guards))])
            hits = matching_evidence(conn, T, [image])
        expected = {f"e{i}" for i, g in enumerate(sorted(guards)) if match(T, g, image) != "none"}
        broad = any(match(T, g, image) == "broad" for g in guards)
        got = {h.evidence_id for h in hits}
        if broad:  # broad hits the whole relation, a superset of the reference matches
            assert expected <= got
        else:
            assert got == expected, (trial, guards, image)


# ---------------------------------------------------------------- randomized differential (I1 / I4)

KEYS = [(f"{name}:{p}", cls(p)) for p in (P, Q) for name, cls in (("list", OpenHighPriorityQuery),
                                                                   ("count", CountOpenHighPriorityQuery))]


def run_differential(tmp_path, seed, *, guards, observed_rate, steps=60):
    """Returns (reuse checks performed, first mismatch or None)."""
    rng = random.Random(seed)
    w = World(tmp_path / f"diff-{seed}.db", guards=guards)
    version = 100
    checks = 0
    for step in range(steps):
        roll = rng.random()
        version += 1
        n = rng.randint(1, 6)
        fact_id = f"issue-{n}" if rng.random() > 0.15 else f"issue-{n}-alt"
        try:
            if roll < 0.50:
                project = rng.choice([P, Q, None])
                basis = TimeBasis.OBSERVED if rng.random() < observed_rate else TimeBasis.EFFECTIVE
                d = draft(n, version, project, rng.choice("19"), rng.choice(["100", "300"]), basis, fact=fact_id)
                gap = rng.random() < 0.06
                w.upsert(d, fact_id=fact_id, seq=(w.seq[SCOPES[project]] + 2) if gap else None)
            elif roll < 0.62 and w.facts:
                w.delete(rng.choice(sorted(w.facts)))
            elif roll < 0.67:
                scope = rng.choice(list(SCOPES.values()))
                if w.seq[scope] >= 1:  # an unseen event older than what was applied
                    w.send(f"issue-{n}", [], scope=scope, operation="delete", seq=1)
            elif roll < 0.71:
                w.send(fact_id, [], scope=rng.choice(list(SCOPES.values())), operation="unknown_change")
            elif roll < 0.85:
                scope = rng.choice(list(SCOPES.values()))
                snapshot = w.scope_snapshot(scope)
                if snapshot and rng.random() < 0.3:  # the source lost a fact we never heard about
                    snapshot.pop(rng.choice(sorted(snapshot)))
                w.reconcile(scope, f"synthetic:rec:{step}", snapshot)
            else:
                pool = sorted({d.resource_id for d in w.facts.values()})
                w.set_denied(set(rng.sample(pool, k=min(len(pool), rng.randint(0, 2)))))
        except LedgerIntegrityError:
            continue  # e.g. a deletion from a scope that no longer holds the fact; nothing was written
        for key, query in KEYS:
            record = w.m.reusable(T, key)
            if record is None:
                assert w.compile(key, query)[0] == "installed"
                continue
            checks += 1
            fresh = w.evaluate(query)[0]
            if record.result != fresh:
                return checks, (seed, step, key, record.result, fresh)
    return checks, None


def test_differential_reused_evidence_always_equals_fresh_b0(tmp_path):
    total = 0
    for seed in range(30):
        checks, mismatch = run_differential(tmp_path, seed, guards=sound_guards, observed_rate=0.1)
        assert mismatch is None, mismatch
        total += checks
    assert total > 300  # non-vacuous: many READY entries were actually reused and checked


def test_project_only_guards_miss_an_observed_row_in_another_project(world):
    """Finding for Alen (C-09): B0 membership admits OBSERVED issue rows of the same source whatever their
    project, and they force insufficient_data. A guard on project_id=P alone never sees them."""
    world.guards = project_guards
    world.upsert(draft(1, 1, P))
    world.compile("k", CountOpenHighPriorityQuery(P))
    world.upsert(draft(9, 9, Q, basis=TimeBasis.OBSERVED))
    assert world.m.reusable(T, "k").result["visible_count"] == 1          # still READY ...
    assert world.evaluate(CountOpenHighPriorityQuery(P))[0] == {"status": "insufficient_data"}  # ... but wrong

    world.guards = sound_guards
    world.compile("k", CountOpenHighPriorityQuery(P))
    world.upsert(draft(8, 8, Q, basis=TimeBasis.OBSERVED))
    assert world.state("k") == "DIRTY"


def test_effective_counterclaim_for_another_project_does_not_change_membership(world):
    """The counterclaim case Alen raised: an EFFECTIVE fact placing an issue of P in Q is not a B0 candidate
    for P, so project-scoped guards are sufficient for it."""
    world.guards = project_guards
    world.upsert(draft(1, 1, P))
    world.compile("k", OpenHighPriorityQuery(P))
    world.upsert(draft(1, 2, Q, fact="issue-1-alt"), fact_id="issue-1-alt")
    assert world.m.reusable(T, "k").result == world.evaluate(OpenHighPriorityQuery(P))[0]
