"""C-02: isolate the collision on P without D's unpublished-to-P mapping API."""
from datetime import timedelta
import pytest

from test_maintenance_a2 import P, T, T0, World, draft
from test_maintenance_a2 import STATUS, PRIORITY, REV
from tide.events import ChangeEvent, VersionDraft
from tide.issue_model import EntityId, Issue, IssueValue, RecordKind, ValueState
from tide.model import SourceReference, TimeBasis
from tide.store import LedgerIntegrityError


P2 = "jira:other:project:100"


def other(n, version, *, status="1", basis=TimeBasis.EFFECTIVE, valid_from=T0):
    fields = Issue(EntityId.parse(T, f"jira:other:issue:{n}"), EntityId.parse(T, P2), RecordKind.ISSUE,
                   IssueValue(ValueState.KNOWN, status, STATUS[status]),
                   IssueValue(ValueState.KNOWN, "100", PRIORITY["100"]), REV)
    resource = f"other:res:{n}"
    return VersionDraft(str(version), fields, valid_from, None, resource,
                        SourceReference(f"other:src:{n}", str(version), f"{resource}:{version}"), basis)


class CrossSourceMove(AssertionError):
    pass


@pytest.mark.xfail(strict=True, raises=CrossSourceMove, reason="C-02: foreign revision closes original fact")
def test_cross_source_supersession_must_not_close_original(tmp_path):
    w = World(tmp_path / "identity.db")
    try:
        w.upsert(draft(1, 1, P))
        project = P2
        w.m.register_scope(T, "jira:other", "other", [("issue", project)])
        w.m.reconcile(T, "jira:other", "other", through_sequence=0, snapshot={}, reconciliation_id="other")
        event = ChangeEvent(T, "other:7", "jira:other", "other", 1, "upsert", "issue-1",
                            "issue", T0 + timedelta(minutes=2), (other(1, 7),))
        try:
            w.m.apply(event)
        except LedgerIntegrityError:
            pass
        with w.ledger.read_view(T) as view:
            rows = [tuple(r) for r in view.conn.execute(
                "SELECT version, k2, tx_to IS NULL FROM fact_versions WHERE fact_id='issue-1' ORDER BY version")]
        if rows == [("1", P, 0), ("7", project, 1)]:
            raise CrossSourceMove("One source displaced another")
        assert ("1", P, 1) in rows
    finally:
        w.ledger.close()
