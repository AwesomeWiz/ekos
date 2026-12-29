"""Multi-source temporal correctness on the real ledger (M4): two independently scoped source instances in one
tenant (``jira:demo`` from the shared World fixture and ``jira:other``), exercising sequences, replay,
corrections, tombstones, withdrawal and transaction-time reproducibility.

One test is a CHARACTERIZATION of C-11 event identity (tenant-scoped ids fail closed). The former C-02
characterization (cross-instance supersession under a colliding fact id) is inverted by the FI-1 corrective
change (migration 0009, ``fact_owners``): it is now refused. Neither is a team approval of C-02 or C-11.
"""

from datetime import timedelta

import pytest

from test_maintenance_a2 import P, PRIORITY, REV, SCOPES, SRC, STATUS, T, T0, AT, World, draft
from tide.events import ChangeEvent, VersionDraft
from tide.issue_model import (CountOpenHighPriorityQuery, EntityId, Issue, IssueValue, RecordKind, ValueState)
from tide.issue_snapshot import WorkflowMapping
from tide.model import SnapshotPoint, SourceReference, TimeBasis
from tide.store import IdempotencyConflict, LedgerIntegrityError

SRC2, P2, SCOPE2 = "jira:other", "jira:other:project:100", "project-100"


def other(n, version, *, status="1", basis=TimeBasis.EFFECTIVE, valid_from=T0):
    fields = Issue(EntityId.parse(T, f"jira:other:issue:{n}"), EntityId.parse(T, P2), RecordKind.ISSUE,
                   IssueValue(ValueState.KNOWN, status, STATUS[status]),
                   IssueValue(ValueState.KNOWN, "100", PRIORITY["100"]), REV)
    resource = f"other:res:{n}"
    return VersionDraft(str(version), fields, valid_from, None, resource,
                        SourceReference(f"other:src:{n}", str(version), f"{resource}:{version}"), basis)


class Two(World):
    def __init__(self, path):
        super().__init__(path)
        self.m.publish_mapping(T, WorkflowMapping(EntityId.parse(T, P2), REV, STATUS, PRIORITY), change_id="m:p2")
        self.m.register_scope(T, SRC2, SCOPE2, [("issue", P2)])
        self.m.reconcile(T, SRC2, SCOPE2, through_sequence=0, snapshot={}, reconciliation_id="initial")
        self.seq2 = 0

    def send2(self, fact_id, drafts, *, seq=None, event_id=None, operation=None):
        self.events += 1
        if seq is None:
            self.seq2 += 1
            seq = self.seq2
        operation = operation or ("upsert" if drafts else "delete")
        return self.m.apply(ChangeEvent(T, event_id or f"other:event:{self.events}", SRC2, SCOPE2, seq, operation,
                                        fact_id, "issue", T0 + timedelta(minutes=self.events), tuple(drafts)))

    def count(self, project, known_epoch=None):
        return self.evaluate_at(CountOpenHighPriorityQuery(project), known_epoch)

    def evaluate_at(self, query, known_epoch):
        if known_epoch is None:
            return self.evaluate(query)[0]
        from issue_examples import result_shape
        from tide.evaluator import evaluate
        from tide.model import AuthorizationContext
        from test_maintenance_a2 import PRINCIPAL
        point = SnapshotPoint(AT, known_epoch)
        snapshot, fence = self.reader.snapshot_and_fence(tenant=T, query=query, point=point)
        return result_shape(evaluate(query, snapshot, AuthorizationContext(PRINCIPAL, fence.policy_epoch),
                                     self.can_read, requested_point=point,
                                     requested_mapping=snapshot.mapping.identity if snapshot.mapping else None))


@pytest.fixture
def two(tmp_path):
    w = Two(tmp_path / "ledger.db")
    yield w
    w.ledger.close()


def visible(result):
    return result.get("visible_count", result["status"])


def test_sources_certify_and_answer_independently(two):
    two.upsert(draft(1, 1, P))
    two.send2("other:issue-1", [other(1, 1)])
    assert (visible(two.count(P)), visible(two.count(P2))) == (1, 1)
    two.send2("other:issue-2", [other(2, 1)], seq=two.seq2 + 3)          # gap in jira:other only
    assert two.m.scope_status(T, SRC2, SCOPE2)["status"] == "gap"
    assert two.count(P2) == {"status": "insufficient_data"}
    assert visible(two.count(P)) == 1                                     # jira:demo unaffected


def test_sequences_are_per_source_and_late_events_stay_local(two):
    for n in (1, 2, 3):
        two.upsert(draft(n, n, P))
    two.send2("other:issue-1", [other(1, 1)])                             # jira:other sequence starts at 1
    two.send2("other:issue-1", [other(1, 2, status="9")])
    late = two.send2("other:issue-1", [other(1, 3)], seq=1)
    assert late.disposition == "late_not_applied"
    assert two.m.scope_status(T, SRC, SCOPES[P])["status"] == "complete"
    assert visible(two.count(P)) == 3


def test_duplicate_delivery_and_replay_are_idempotent_per_source(two):
    event = ChangeEvent(T, "other:event:x", SRC2, SCOPE2, 1, "upsert", "other:issue-1", "issue",
                        T0 + timedelta(hours=1), (other(1, 1),))
    first = two.m.apply(event)
    head = two.ledger.head()
    again = two.m.apply(event)                                             # identical redelivery
    assert (again.status, again.committed_epoch, two.ledger.head()) == ("duplicate", first.committed_epoch, head)
    snapshot = {"other:issue-1": (other(1, 1),)}
    out = two.m.reconcile(T, SRC2, SCOPE2, through_sequence=1, snapshot=snapshot, reconciliation_id="r1")
    replay = two.m.reconcile(T, SRC2, SCOPE2, through_sequence=1, snapshot=snapshot, reconciliation_id="r1")
    assert out["status"] != "duplicate" and replay["status"] == "duplicate"


def test_repeated_transitions_and_retroactive_correction_keep_history_reproducible(two):
    two.send2("other:issue-1", [other(1, 1)])
    opened = two.ledger.head()
    two.send2("other:issue-1", [other(1, 2, status="9")])
    closed = two.ledger.head()
    two.send2("other:issue-1", [other(1, 3)])
    assert [visible(two.count(P2, e)) for e in (opened, closed, None)] == [1, 0, 1]
    # A retroactive correction from the source: the issue was never high priority-open in valid time.
    two.send2("other:issue-1", [other(1, 4, status="9")])
    assert visible(two.count(P2)) == 0
    assert [visible(two.count(P2, e)) for e in (opened, closed)] == [1, 0]  # earlier known epochs unchanged


def test_tombstone_and_withdrawal_in_one_source_never_touch_the_other(two):
    two.upsert(draft(1, 1, P))
    two.send2("other:issue-1", [other(1, 1)])
    two.send2("other:issue-1", [])                                         # source deletion (tombstone)
    assert (visible(two.count(P)), visible(two.count(P2))) == (1, 0)
    two.m.coverage_lost(T, SRC2, SCOPE2, "source withdrawn")
    assert two.count(P2) == {"status": "insufficient_data"}                # withdrawal is unknown, never empty
    assert visible(two.count(P)) == 1


def test_out_of_order_ingestion_across_sources_converges(two, tmp_path):
    other_world = Two(tmp_path / "b.db")
    try:
        steps_a = [lambda w: w.upsert(draft(1, 1, P)), lambda w: w.upsert(draft(2, 2, P, status="9"))]
        steps_b = [lambda w: w.send2("other:issue-1", [other(1, 1)]), lambda w: w.send2("other:issue-2", [other(2, 1)])]
        for step in (steps_a[0], steps_b[0], steps_a[1], steps_b[1]):
            step(two)
        for step in (steps_b[0], steps_b[1], steps_a[0], steps_a[1]):
            step(other_world)
        for w in (two, other_world):
            assert (visible(w.count(P)), visible(w.count(P2))) == (1, 2)
    finally:
        other_world.ledger.close()


def test_observed_row_of_another_instance_does_not_affect_membership(two):
    two.upsert(draft(1, 1, P))
    two.send2("other:issue-5", [other(5, 1, basis=TimeBasis.OBSERVED)])
    assert visible(two.count(P)) == 1                                      # B0 filters by source instance
    assert two.count(P2) == {"status": "insufficient_data"}               # own-instance uncertainty rule (P-14)


def test_characterization_identical_event_and_fact_ids_across_instances_fail_closed(two):
    """C-11: event and fact identifiers are tenant-scoped. An exact collision is refused, never merged.
    Connectors must namespace them (the GitHub adapter uses ``github:<instance>:...``)."""
    two.upsert(draft(1, 1, P), event_id="evt:1")
    with pytest.raises(IdempotencyConflict):
        two.send2("other:issue-1", [other(1, 1)], event_id="evt:1")
    with pytest.raises(LedgerIntegrityError):
        two.send2("issue-1", [other(1, 1)])                                # same fact id, same version id


def test_a_new_version_under_a_colliding_fact_id_is_refused_across_instances(two):
    """C-02 corrective (FI-1, migration 0009), inverting the former characterization: a second instance can no
    longer supersede another instance's open version by reusing its fact id. The first instance keeps its
    history, the refused event leaves no fact version, and the owning instance can still update its own fact."""
    two.upsert(draft(1, 1, P))
    with pytest.raises(LedgerIntegrityError, match="belongs to source instance jira:demo"):
        two.send2("issue-1", [other(1, 7)])
    with two.ledger.read_view(T) as view:
        rows = view.conn.execute("SELECT version, k2, tx_to IS NULL FROM fact_versions WHERE fact_id = 'issue-1' "
                                 "ORDER BY version").fetchall()
        owner = view.conn.execute("SELECT source_instance FROM fact_owners WHERE tenant = ? AND fact_id = 'issue-1'",
                                  (T,)).fetchone()
    assert [tuple(r) for r in rows] == [("1", P, 1)]
    assert owner[0] == SRC
    assert visible(two.count(P)) == 1
    two.upsert(draft(1, 2, P))                                            # positive control: the owner updates
    assert visible(two.count(P)) == 1
