"""Temporal graph intelligence over the certified ledger (tide/graph.py)."""

import random
from datetime import datetime, timedelta, timezone

import pytest

from tide.graph import TemporalGraph, diff, timeline
from tide.model import (
    AuthorizationContext, FactReference, FactVersion, Ownership, Principal, SnapshotPoint, SourceReference, TimeBasis,
)
from tide.store import CoverageClaim, Ledger, LedgerUnavailable

T = "synthetic:tenant"
T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
DAY = timedelta(days=1)
AUTH = AuthorizationContext(Principal(T, "synthetic:user:sre"), 0)


def own(fact_id, service, owner, *, version="1", tx_from=1, tx_to=None, valid_from=T0, valid_to=None, tenant=T):
    return FactVersion(FactReference(tenant, fact_id, version), Ownership(service, owner), valid_from, valid_to,
                       tx_from, tx_to, f"synthetic:res:{fact_id}", SourceReference(f"synthetic:src:{fact_id}", version,
                                                                                    f"synthetic:res:{fact_id}"),
                       TimeBasis.EFFECTIVE)


def allow_all(context, resource):
    return True


def ledger_with(tmp_path, facts, *, head=5, coverage=(CoverageClaim("ownership", "*", True),)):
    ledger = Ledger(tmp_path / "g.db", synchronous="NORMAL")
    ledger.restore(T, facts, head_epoch=head, coverage=coverage, unit_id="bootstrap")
    return ledger


def graph(ledger, *, at=T0 + DAY, epoch=None, can_read=allow_all, relations=("ownership",)):
    return TemporalGraph.build(ledger, T, SnapshotPoint(at, ledger.head() if epoch is None else epoch), AUTH, can_read,
                               relations)


CHAIN = [own("f1", "svc:checkout", "svc:payments"), own("f2", "svc:payments", "svc:ledger"),
         own("f3", "svc:ledger", "team:core"), own("f4", "svc:search", "team:discovery")]


def test_reachability_returns_shortest_witness_paths(tmp_path):
    g = graph(ledger_with(tmp_path, CHAIN))
    answer = g.reachable("svc:checkout")
    assert answer.complete
    assert set(answer.value) == {"svc:payments", "svc:ledger", "team:core"}
    assert [f.fact_id for f in answer.value["team:core"].witnesses] == ["f1", "f2", "f3"]
    assert set(g.reachable("svc:checkout", max_depth=1).value) == {"svc:payments"}
    assert set(g.reachable("team:core", direction="in").value) == {"svc:ledger", "svc:payments", "svc:checkout"}


def test_impact_is_undirected_and_snapshot_identified(tmp_path):
    ledger = ledger_with(tmp_path, CHAIN)
    answer = graph(ledger).impact("svc:payments")
    assert set(answer.value) == {"svc:checkout", "svc:ledger", "team:core"}
    assert answer.snapshot_id == f"{ledger.lineage_id}:{ledger.head()}"


def test_missing_coverage_makes_answers_incomplete_and_gaps_unknown(tmp_path):
    ledger = ledger_with(tmp_path, CHAIN, coverage=[CoverageClaim("ownership", "svc:checkout", True),
                                                    CoverageClaim("ownership", "svc:payments", True),
                                                    CoverageClaim("ownership", "svc:orphan", True)])
    g = graph(ledger)
    answer = g.reachable("svc:checkout")
    assert not answer.complete and ("ownership", "svc:ledger") in answer.uncovered
    gaps = g.ownership_gaps(["svc:checkout", "svc:orphan", "svc:unlisted"])
    assert gaps.value["svc:checkout"][0] == "owned"
    assert gaps.value["svc:orphan"] == ("unowned",)          # certified absence
    assert gaps.value["svc:unlisted"] == ("unknown",)        # never guessed
    assert not gaps.complete


def test_incomplete_certificate_wins_over_complete(tmp_path):
    ledger = ledger_with(tmp_path, CHAIN, coverage=[CoverageClaim("ownership", "*", True),
                                                    CoverageClaim("ownership", "svc:search", False, "gap")])
    assert graph(ledger).ownership_gaps(["svc:none"]).complete
    assert not graph(ledger).reachable("svc:search").complete


def test_strongly_connected_components_find_cycles(tmp_path):
    facts = CHAIN + [own("f5", "team:core", "svc:checkout"), own("f6", "svc:x", "svc:y"), own("f7", "svc:y", "svc:x")]
    components = graph(ledger_with(tmp_path, facts)).strongly_connected_components()
    assert components == [("svc:checkout", "svc:ledger", "svc:payments", "team:core"), ("svc:x", "svc:y")]


def test_tarjan_matches_naive_mutual_reachability_on_random_graphs(tmp_path):
    rng = random.Random(3)
    for trial in range(15):
        nodes = [f"n:{i}" for i in range(rng.randint(2, 9))]
        pairs = {(rng.choice(nodes), rng.choice(nodes)) for _ in range(rng.randint(1, 18))}
        facts = [own(f"e{i}", a, b) for i, (a, b) in enumerate(sorted(pairs)) if a != b]
        if not facts:
            continue
        (tmp_path / str(trial)).mkdir()
        ledger = ledger_with(tmp_path / str(trial), facts)
        g = graph(ledger)
        reach = {n: set(g.reachable(n).value) for n in nodes}
        naive = set()
        for n in nodes:
            component = tuple(sorted({n} | {m for m in reach[n] if n in reach[m]}))
            if len(component) > 1:
                naive.add(component)
        assert g.strongly_connected_components() == sorted(naive), trial


def test_graph_respects_valid_time_and_transaction_time(tmp_path):
    facts = [own("a", "svc:a", "team:old", version="1", tx_from=1, tx_to=3),
             own("a", "svc:a", "team:new", version="2", tx_from=3),
             own("b", "svc:b", "team:x", valid_from=T0 + 10 * DAY)]
    ledger = ledger_with(tmp_path, facts)
    assert set(graph(ledger, epoch=2).reachable("svc:a").value) == {"team:old"}
    assert set(graph(ledger, epoch=5).reachable("svc:a").value) == {"team:new"}
    assert graph(ledger).reachable("svc:b").value == {}
    assert set(graph(ledger, at=T0 + 11 * DAY).reachable("svc:b").value) == {"team:x"}
    with pytest.raises(LedgerUnavailable):
        graph(ledger, epoch=99)


def test_historical_diff_reports_structural_changes_only(tmp_path):
    facts = [own("a", "svc:a", "team:old", version="1", tx_from=1, tx_to=3),
             own("a", "svc:a", "team:new", version="2", tx_from=3),
             own("c", "svc:c", "team:z", version="1", tx_from=1, tx_to=4),
             own("c", "svc:c", "team:z", version="2", tx_from=4)]
    ledger = ledger_with(tmp_path, facts)
    change = diff(graph(ledger, epoch=2), graph(ledger, epoch=5))
    assert [(e.source, e.target) for e in change.added] == [("svc:a", "team:new")]
    assert [(e.source, e.target) for e in change.removed] == [("svc:a", "team:old")]
    assert change.complete


def test_policy_hides_edges_and_failures_are_unavailable(tmp_path):
    ledger = ledger_with(tmp_path, CHAIN)
    hidden = graph(ledger, can_read=lambda c, r: r != "synthetic:res:f2")
    assert set(hidden.reachable("svc:checkout").value) == {"svc:payments"}

    def broken(context, resource):
        raise RuntimeError("policy service down")

    with pytest.raises(LedgerUnavailable):
        graph(ledger, can_read=broken)


def test_incident_timeline_orders_assertions_and_retractions(tmp_path):
    facts = [own("a", "svc:a", "team:old", version="1", tx_from=1, tx_to=3),
             own("a", "svc:a", "team:new", version="2", tx_from=3),
             own("z", "svc:z", "svc:a", tx_from=2)]
    ledger = ledger_with(tmp_path, facts)
    snapshot_id, entries = timeline(ledger, T, "svc:a", AUTH, allow_all)
    assert [(e.epoch, e.action, e.fact.fact_id, e.fact.version) for e in entries] == [
        (1, "asserted", "a", "1"), (2, "asserted", "z", "1"), (3, "retracted", "a", "1"), (3, "asserted", "a", "2")]
    assert [e.epoch for e in timeline(ledger, T, "svc:a", AUTH, allow_all, through_epoch=2)[1]] == [1, 2]
    assert snapshot_id.endswith(":5")


def test_uncertified_relations_make_a_full_graph_answer_incomplete(tmp_path):
    answer = graph(ledger_with(tmp_path, CHAIN), relations=("ownership", "issue")).reachable("svc:checkout")
    assert not answer.complete and ("issue", "svc:checkout") in answer.uncovered


def test_experimental_rankings_are_well_formed(tmp_path):
    g = graph(ledger_with(tmp_path, CHAIN))
    assert g.degree_centrality()["svc:payments"] == 2
    rank = g.personalized_pagerank(["svc:checkout"])
    assert abs(sum(rank.values()) - 1.0) < 1e-6
    assert rank["svc:payments"] > rank["team:core"]
    assert rank.get("svc:search", 0.0) == 0.0  # disconnected component receives no mass


def test_graph_certificates_are_silent_outside_their_valid_interval(tmp_path):
    """Requirement A for graph answers: a certificate bounded to [T0+2d, T0+9d) proves the instant
    T0+5d, but not T0+1d or T0+9d (exclusive end); there an orphan service is unknown, never unowned."""
    bounded = [CoverageClaim("ownership", "*", True, valid_from=T0 + 2 * DAY, valid_to=T0 + 9 * DAY)]
    ledger = ledger_with(tmp_path, CHAIN, coverage=bounded)
    assert graph(ledger, at=T0 + 5 * DAY).ownership_gaps(["svc:orphan"]).value["svc:orphan"] == ("unowned",)
    for at in (T0 + DAY, T0 + 9 * DAY):
        answer = graph(ledger, at=at).ownership_gaps(["svc:orphan"])
        assert answer.value["svc:orphan"] == ("unknown",) and not answer.complete
    ledger.close()


# ---------------------------------------------------------------- move frontier (parity with ReadView.certify)

class _Bare:
    """A ledger with no connector scopes yet (test_maintenance_a2.World registers all of them)."""

    def __init__(self, path):
        from tide.maintenance import Maintenance
        self.ledger = Ledger(path, synchronous="NORMAL")
        self.ledger.restore(T, [], head_epoch=1, unit_id="bootstrap")
        self.m = Maintenance(self.ledger)


def _scoped_world(tmp_path):
    return _Bare(tmp_path / "frontier.db")


def test_graph_certification_requires_the_move_frontier_like_the_ledger_reader(tmp_path):
    from test_maintenance_a2 import P, Q, SRC, draft
    world = _scoped_world(tmp_path)
    m, ledger = world.m, world.ledger
    m.register_scope(T, SRC, "project-100", [("issue", P)])
    m.register_scope(T, SRC, "project-200", [("issue", Q)])
    m.reconcile(T, SRC, "project-100", through_sequence=0, snapshot={"jira:demo:issue:1": (draft(1, "v1", P),)},
                reconciliation_id="p100")
    point = SnapshotPoint(T0 + DAY * 40, ledger.head())
    g = TemporalGraph.build(ledger, T, point, AUTH, allow_all, ("issue",))
    with ledger.read_view(T) as view:
        assert view.certified("issue", P, point.known_epoch, point.valid_at)   # its own certificate is complete
        assert not view.certify("issue", P, point)                             # but project 200 is in its frontier
    assert not g.certified("issue", P)                                         # the graph agrees (it did not before)
    answer = g.reachable(P, labels=["IN_PROJECT"], direction="in")
    assert set(answer.value) == {"jira:demo:issue:1"} and not answer.complete
    assert ("issue", P) in answer.uncovered

    m.reconcile(T, SRC, "project-200", through_sequence=0, snapshot={}, reconciliation_id="p200")
    point = SnapshotPoint(T0 + DAY * 40, ledger.head())
    g = TemporalGraph.build(ledger, T, point, AUTH, allow_all, ("issue",))
    assert g.certified("issue", P)
    # The project is now certified with its frontier; the walk still visits the issue node, whose own
    # partition (issue/<issue id>) carries no certificate, so only that node remains uncovered.
    assert g.reachable(P, labels=["IN_PROJECT"], direction="in").uncovered == (("issue", "jira:demo:issue:1"),)
    ledger.close()


def test_graph_and_ledger_reader_agree_on_certification_at_every_epoch(tmp_path):
    """Randomized parity: scopes registered late, gaps, reconciliations with VT windows, direct claims."""
    import random
    from test_maintenance_a2 import P, Q, R, SRC, draft
    world = _scoped_world(tmp_path)
    m, ledger = world.m, world.ledger
    rng = random.Random(20261221)
    scopes = {"project-100": P, "project-200": Q, "project-300": R}
    registered = []
    keys = [("issue", P), ("issue", Q), ("issue", R), ("issue", "<unscoped>"), ("issue", "*"), ("issue", "x")]
    for step in range(40):
        action = rng.choice(["register", "reconcile", "reconcile", "gap"])
        if action == "register" or not registered:
            free = [s for s in scopes if s not in registered]
            if free:
                scope = rng.choice(free)
                m.register_scope(T, SRC, scope, [("issue", scopes[scope])])
                registered.append(scope)
            continue
        scope = rng.choice(registered)
        if action == "gap":
            m.mark_gap(T, SRC, scope, "synthetic gap")
        else:
            low = rng.choice([None, T0 + DAY * rng.randint(0, 20)])
            m.reconcile(T, SRC, scope, through_sequence=0, snapshot={}, reconciliation_id=f"r{step}",
                        valid_from=low)
    checked = 0
    for epoch in range(1, ledger.head() + 1):
        for at in (T0 + DAY, T0 + DAY * 15, T0 + DAY * 40):
            point = SnapshotPoint(at, epoch)
            g = TemporalGraph.build(ledger, T, point, AUTH, allow_all, ("issue",))
            with ledger.read_view(T) as view:
                for relation, key in keys:
                    assert g.certified(relation, key) == view.certify(relation, key, point), (epoch, at, key)
                    checked += 1
    assert checked > 500
    ledger.close()
