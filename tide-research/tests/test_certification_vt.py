"""Requirement A: valid-time-qualified partition certification (registry v1) for all four templates.

A certificate states the half-open valid-time interval it speaks for. Inside it, a certified partition
may prove an exact answer, including an empty one; outside it the partition is uncertified and the
answer is insufficient_data. Partitions owned by connector scopes are certified together with their
move frontier (every partition of the same relation and source instance).

The four-template lanes load real AT01 checkpoints (neutral fixtures, not production data) into a
SQLite ledger with bounded certificates and evaluate them with B0. The scope lanes use A2 maintenance.
"""

from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

from at01_harness import _mapping, _point, checkpoints
from at01_policy_adapter import acquire
from at01_store_adapter import _coverage, _parse
from issue_examples import result_shape
from test_maintenance_a2 import AT, P, Q, R, SCOPES, SRC, T, T0, World, draft
from tide.evaluator import evaluate
from tide.issue_model import CountOpenHighPriorityQuery, IssueResolversQuery, OpenHighPriorityQuery
from tide.maintenance import Maintenance
from tide.model import SnapshotPoint
from tide.store import Ledger, SqliteIssueSnapshotReader, SqliteSnapshotReader
from tide.store_codec import to_us
from tide.templates import bind_query

US = timedelta(microseconds=1)
TEMPLATES = ("service_owners", "open_high_priority", "count_open_high_priority", "issue_resolvers")


# ---------------------------------------------------------------- four templates over AT01 checkpoints

def load(packet, path: Path, valid_from=None, valid_to=None) -> Ledger:
    """The AT01 real-store load, with every certificate bounded to [valid_from, valid_to)."""
    tenant, head = packet["tenant"], packet["committed_epoch"]
    query = bind_query(packet["query"])
    events = packet["events"]
    claims = [replace(c, valid_from=valid_from, valid_to=valid_to) for c in _coverage(query, tenant, packet["complete"])]
    ledger = Ledger(path)
    mapping = _mapping(packet)
    ledger.restore(tenant, [_parse(r) for r in packet["facts"] + packet["extra_facts"]],
                   head_epoch=(events[0]["epoch"] - 1) if events else max(head, 1), coverage=claims,
                   mappings=[mapping] if mapping is not None else [], unit_id="restore")
    for event in events:
        ledger.apply_version_images(tenant, event["epoch"], [_parse(r) for r in event["version_images"]],
                                    unit_id=f"event:{event['epoch']}")
    if ledger.head() < head:
        ledger.commit(tenant, head, unit_id=f"checkpoint:{head}")
    return ledger


def run(packet, ledger):
    query = bind_query(packet["query"])
    reader = SqliteSnapshotReader(ledger) if query.template == "service_owners" else SqliteIssueSnapshotReader(ledger)
    snapshot = reader(tenant=packet["tenant"], query=query, point=_point(packet))
    auth, read = acquire(packet)
    mapping = getattr(snapshot, "mapping", None)
    return result_shape(evaluate(query, snapshot, auth, read, requested_point=snapshot.point,
                                 requested_mapping=mapping.identity if mapping else None))


def exact_checkpoint(template, tmp_path):
    """The first certified AT01 checkpoint of ``template`` whose unbounded answer is exact."""
    for i, case in enumerate(checkpoints()):
        packet = case.input()
        if packet["query"]["template"] != template or not packet["complete"]:
            continue
        with load(packet, tmp_path / f"baseline-{i}.db") as ledger:
            shape = run(packet, ledger)
        if shape["status"] == "exact":
            return packet, shape
    raise AssertionError(f"no exact certified checkpoint for {template}")


@pytest.mark.parametrize("template", TEMPLATES)
def test_valid_time_bounds_of_certificates_for_every_template(tmp_path, template):
    packet, baseline = exact_checkpoint(template, tmp_path)
    at = _point(packet).valid_at
    windows = {
        # positive: the instant lies strictly inside, or the interval is open-ended around it
        "inside": (at - timedelta(days=1), at + timedelta(days=1), baseline),
        "open_above": (at - timedelta(days=1), None, baseline),
        "open_below": (None, at + timedelta(days=1), baseline),
        # boundary: valid_from is inclusive, valid_to is exclusive
        "starts_at_instant": (at, at + timedelta(days=1), baseline),
        "ends_one_microsecond_after": (at - timedelta(days=1), at + US, baseline),
        "ends_at_instant": (at - timedelta(days=1), at, {"status": "insufficient_data"}),
        # negative: the certificate is silent about the instant
        "entirely_before": (at - timedelta(days=10), at - timedelta(days=5), {"status": "insufficient_data"}),
        "entirely_after": (at + US, None, {"status": "insufficient_data"}),
    }
    for name, (low, high, expected) in windows.items():
        with load(packet, tmp_path / f"{template}-{name}.db", low, high) as ledger:
            assert run(packet, ledger) == expected, (template, name)


def test_an_empty_interval_cannot_be_certified():
    from tide.store import CoverageClaim
    with pytest.raises(ValueError):
        CoverageClaim("issue", P, True, valid_from=T0, valid_to=T0)


def test_certification_report_explains_every_template(tmp_path):
    for template in TEMPLATES:
        packet, _ = exact_checkpoint(template, tmp_path)
        query = bind_query(packet["query"])
        point = _point(packet)
        with load(packet, tmp_path / f"report-{template}.db", point.valid_at, None) as ledger:
            if template == "service_owners":
                reports = (SqliteSnapshotReader(ledger).certification(tenant=packet["tenant"], query=query, point=point),)
            else:
                reports = SqliteIssueSnapshotReader(ledger).certification(tenant=packet["tenant"], query=query,
                                                                           point=point)
            assert reports and all(r.certified and not r.missing for r in reports), template
            assert {c.valid_from for r in reports for c in r.certificates} == {point.valid_at}
            if isinstance(query, IssueResolversQuery):
                assert [r.relation for r in reports] == ["issue", "resolves", "commit_with_author", "author"]
            before = SnapshotPoint(point.valid_at - US, point.known_epoch)
            if template == "service_owners":
                late = SqliteSnapshotReader(ledger).certification(tenant=packet["tenant"], query=query, point=before)
                assert not late.certified and late.missing == (("ownership", query.service_id),)
            else:
                late = SqliteIssueSnapshotReader(ledger).certification(tenant=packet["tenant"], query=query,
                                                                        point=before)
                assert not all(r.certified for r in late)


# ---------------------------------------------------------------- scopes: windowed reconciliation

def count_at(world, project, valid_at, known_epoch=None):
    query = CountOpenHighPriorityQuery(project)
    point = SnapshotPoint(valid_at, world.ledger.head() if known_epoch is None else known_epoch)
    from tide.model import AuthorizationContext
    from test_maintenance_a2 import PRINCIPAL
    snapshot, fence = world.reader.snapshot_and_fence(tenant=T, query=query, point=point)
    result = evaluate(query, snapshot, AuthorizationContext(PRINCIPAL, fence.policy_epoch), world.can_read,
                      requested_point=point, requested_mapping=snapshot.mapping.identity)
    return result_shape(result)


def test_windowed_reconciliation_certifies_only_its_interval(world_factory):
    w = world_factory()
    w.upsert(draft(1, 1, P))
    since = T0 + timedelta(days=10)
    out = w.m.reconcile(T, SRC, SCOPES[P], through_sequence=w.seq[SCOPES[P]], snapshot={"issue-1": (draft(1, 1, P),)},
                        reconciliation_id="windowed", valid_from=since)
    assert out["generation"] == 2                                       # initial reconciliation was 1
    assert count_at(w, P, AT)["visible_count"] == 1                     # inside
    assert count_at(w, P, since)["visible_count"] == 1                  # boundary: inclusive
    assert count_at(w, P, since - US) == {"status": "insufficient_data"}  # outside: never an assumed absence
    status = w.m.scope_status(T, SRC, SCOPES[P])
    assert (status["generation"], status["valid_from"], status["valid_to"]) == (2, to_us(since), None)


def test_windowed_reconciliation_keeps_history_it_does_not_speak_for(world_factory):
    """A snapshot authoritative only from ``since`` must not silently close older versions."""
    w = world_factory()
    early = draft(1, 1, P)
    early = replace(early, valid_to=T0 + timedelta(days=5))
    w.send("issue-1", [early], scope=SCOPES[P])
    since = T0 + timedelta(days=10)
    w.m.reconcile(T, SRC, SCOPES[P], through_sequence=w.seq[SCOPES[P]], snapshot={}, reconciliation_id="w",
                  valid_from=since)
    conn = w.ledger._connect()
    try:
        open_rows = conn.execute("SELECT version FROM fact_versions WHERE fact_id = 'issue-1' AND tx_to IS NULL").fetchall()
    finally:
        conn.close()
    assert [r[0] for r in open_rows] == ["1"]                            # retained, not deleted
    assert count_at(w, P, T0 + timedelta(days=1)) == {"status": "insufficient_data"}  # kept but uncertified
    assert count_at(w, P, AT)["visible_count"] == 0                      # certified and empty


def test_unbounded_reconciliation_still_deletes_absent_facts(world_factory):
    w = world_factory()
    w.upsert(draft(1, 1, P))
    out = w.reconcile(SCOPES[P], "unbounded", {})
    assert out["deleted"] == 1 and count_at(w, P, T0 + timedelta(days=1))["visible_count"] == 0


def test_reconciliation_window_must_be_non_empty(world_factory):
    w = world_factory()
    with pytest.raises(ValueError):
        w.m.reconcile(T, SRC, SCOPES[P], through_sequence=0, snapshot={}, reconciliation_id="bad",
                      valid_from=AT, valid_to=AT)


# ---------------------------------------------------------------- move frontier

def test_a_gap_in_a_sibling_scope_decertifies_membership(world_factory):
    """A departure from P is reported by the destination's feed: while Q has a gap, P cannot prove
    that nothing left it, so P's exact answer is withheld; earlier known epochs are unchanged."""
    w = world_factory()
    w.upsert(draft(1, 1, P))
    before_gap = w.ledger.head()
    assert count_at(w, P, AT)["visible_count"] == 1
    w.upsert(draft(2, 2, Q), seq=w.seq[SCOPES[Q]] + 2)                    # Q: sequence gap
    assert count_at(w, P, AT) == {"status": "insufficient_data"}
    assert count_at(w, P, AT, known_epoch=before_gap)["visible_count"] == 1   # TT reproducible
    report = SqliteIssueSnapshotReader(w.ledger).certification(
        tenant=T, query=CountOpenHighPriorityQuery(P), point=SnapshotPoint(AT, w.ledger.head()))
    assert report[0].missing == (("issue", Q),)
    w.reconcile(SCOPES[Q], "q")
    assert count_at(w, P, AT)["visible_count"] == 1


def test_scope_registered_later_does_not_change_earlier_answers(world_factory):
    w = world_factory()
    w.upsert(draft(1, 1, P))
    earlier = w.ledger.head()
    w.m.register_scope(T, SRC, "project-400", [("issue", "jira:demo:project:400")])   # never reconciled
    assert count_at(w, P, AT) == {"status": "insufficient_data"}
    assert count_at(w, P, AT, known_epoch=earlier)["visible_count"] == 1


def test_frontier_is_per_source_instance(world_factory):
    w = world_factory()
    w.upsert(draft(1, 1, P))
    w.m.register_scope(T, "github:other", "repo", [("issue", "github:other:repo:1")])   # another source
    assert count_at(w, P, AT)["visible_count"] == 1


def test_direct_claims_have_no_frontier(tmp_path):
    """A direct (restore or fixture) certificate is owned by no connector scope: it is its own frontier."""
    packet, baseline = exact_checkpoint("open_high_priority", tmp_path)
    with load(packet, tmp_path / "direct.db") as ledger:
        with ledger.read_view(packet["tenant"]) as view:
            scope = bind_query(packet["query"]).scope_for(packet["tenant"]).token
            assert view.frontier("issue", scope, view.head) == (("issue", scope),)


@pytest.fixture
def world_factory(tmp_path):
    made = []

    def make():
        world = World(tmp_path / f"w{len(made)}.db")
        made.append(world)
        return world
    yield make
    for world in made:
        world.ledger.close()
