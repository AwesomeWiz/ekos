"""Real SQLite, local policy, R8 and synthetic R7 evidence. No external endpoints."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event

import pytest

from benchmarks.enterprise.fixtures_v1 import MAPPING, exact_sources, task
from benchmarks.integration.fixtures_v1 import exact_case, workflow_case
from tide.maintenance import Maintenance
from tide.policy import ReadRule, TenantPolicy
from tide.resolver import EvidenceResolver
from tide.store import CoverageClaim, Ledger, WHOLE_RELATION
from tide.team import Session
from tide.visibility import ReadUnavailable


def setup(tmp_path, *, complete=True, split=False, absent=()):
    work = task("team", scope=frozenset({"docs", "graph", "a", "b"})) if split else task("team")
    subject = work.authority.principal
    tenant = subject.tenant
    reads, facts = exact_sources(work, witness_resources=("a", "b") if split else None)
    tmp_path.mkdir(exist_ok=True)
    ledger = Ledger(tmp_path / "team.db")
    claims = [CoverageClaim(r, WHOLE_RELATION, complete) for r in
              ("ownership", "issue", "resolves", "commit_with_author", "author")]
    ledger.restore(tenant, [f for f in facts if f.key.fact_id not in absent], head_epoch=2,
                   coverage=claims, mappings=[MAPPING], unit_id="controlled")
    owner = EvidenceResolver(tenant)
    for i in range(2):
        change(owner, ledger, work, i, ())
    session = Session.acquire(ledger, owner, subject, work.point, [r.query.exact.query for r in reads], generation=0)
    return session, owner, work


def change(owner, ledger, work, epoch, denied):
    principal = work.authority.principal
    policy = TenantPolicy(principal.tenant, frozenset(), frozenset(
        ReadRule(r, principal.principal_id, False, r not in denied) for r in work.scope))
    assert Maintenance(ledger).apply_policy_change(principal.tenant, str(epoch), {"deny": list(denied)})[
        "policy_epoch"] == owner.replace_policy(epoch, policy)


@pytest.mark.parametrize("key", ["owners", "list", "count", "resolvers"])
def test_sqlite_through_r8(tmp_path, key):
    session, _, _ = setup(tmp_path)
    case = exact_case(key)
    execution = session.run(case.task, session.exact(case.task, case.inputs.read))
    expected = case.run().result.value.exact
    assert execution.result.release == "internal_only"
    assert execution.result.value.exact == replace(expected, snapshot_id=session.views[0].snapshot_id)


@pytest.mark.parametrize("name", ["incident", "project-report", "research"])
def test_workflow(tmp_path, name):
    session, _, _ = setup(tmp_path)
    case = workflow_case(name)
    original = case.inputs.inputs
    reads = tuple(map(session.workflow_read, original.exact_reads))
    inputs = replace(case.inputs, inputs=replace(original, exact_reads=reads))
    output = session.run(case.task, inputs)
    assert output.report == case.run().report
    assert len(output.result.exact_inputs) == len(reads)


def test_revocations_and_control_world(tmp_path):
    session, owner, work = setup(tmp_path, split=True)
    query = session.views[-1].covered_query

    def answer(s, t):
        q = exact_case("resolvers").inputs.read
        lane = replace(q, query=replace(q.query, scope=t.scope, authorization=t.authority))
        return s.run(t, s.exact(t, lane)).result.value.exact.rows

    assert len(answer(session, work)[0].witnesses) == 2
    for epoch, denied in enumerate([("a",), ("a", "b")], 2):
        change(owner, session.ledger, work, epoch, denied)
        assert not session.seal(work)
        session = Session.acquire(session.ledger, owner, work.authority.principal, work.point,
                                  [query], generation=epoch - 1)
        work = replace(work, authority=session.pin.context, scope=work.scope.difference(denied))
        rows = answer(session, work)
        control, _, baseline = setup(tmp_path / str(epoch), split=True,
                                     absent=tuple("commit-proof-" + r for r in denied))
        assert rows == answer(control, baseline)
        native = session.pin.exact(query, work.point, session.views[0].snapshot_id)
        assert rows == native.rows
        if epoch == 2:
            assert len(rows[0].witnesses) == 1
        else:
            assert rows == ()


@pytest.mark.parametrize("change_kind", ["withdraw", "ledger_policy", "coverage", "generation"])
def test_change_before_seal(tmp_path, monkeypatch, change_kind):
    session, owner, work = setup(tmp_path)
    inputs = session.exact(work, exact_case("owners").inputs.read)
    ready, resume = Event(), Event()
    seal = Session.seal

    def pause(self, task):
        ready.set()
        assert resume.wait(10)
        return seal(self, task)

    monkeypatch.setattr(Session, "seal", pause)
    with ThreadPoolExecutor() as pool:
        result = pool.submit(session.run, work, inputs)
        assert ready.wait(10)
        tenant = session.stamp.tenant
        try:
            if change_kind == "withdraw":
                owner.replace_policy(2, None)
            elif change_kind == "ledger_policy":
                Maintenance(session.ledger).apply_policy_change(tenant, "late", {})
            elif change_kind == "coverage":
                session.ledger.commit(tenant, 5, coverage=[CoverageClaim("ownership", WHOLE_RELATION, False)],
                                      unit_id="gap")
            else:
                owner.replace_snapshots(1, ())
        finally:
            resume.set()
        assert result.result(timeout=10) is None


def test_missing_coverage_and_wrong_epoch(tmp_path):
    session, owner, work = setup(tmp_path, complete=False)
    assert session.run(work, session.exact(work, exact_case("count").inputs.read)) is None
    owner.replace_policy(2, None)
    with pytest.raises(ReadUnavailable):
        Session.acquire(session.ledger, owner, work.authority.principal, work.point,
                        [session.views[0].covered_query], generation=1)


def test_graph_is_pinned_and_scoped(tmp_path):
    session, _, work = setup(tmp_path)
    graph = session.graph(work)
    root = session.views[-1].covered_query.issue_id
    paths = graph.reachable(root, labels=["RESOLVED_BY", "AUTHORED_BY"])
    assert paths.complete and any(len(path.witnesses) == 2 for path in paths.value.values())
    with pytest.raises(ReadUnavailable):
        session.graph(replace(work, scope=frozenset({"graph"})))


def test_concurrent_withdrawal_inside_mock_inference():
    from benchmarks.integration.model_fixture import run_draft
    from benchmarks.integration.fixtures_v1 import question_case
    from tide.r8 import workflow_ports

    work = question_case("runbook-text").task
    subject = work.authority.principal
    owner = EvidenceResolver(subject.tenant)
    epoch = work.authority.policy_epoch
    for i in range(epoch):
        owner.replace_policy(i, TenantPolicy(subject.tenant, frozenset(), frozenset(
            ReadRule(resource, subject.principal_id, False, True) for resource in work.scope)))
    ready, resume = Event(), Event()

    def pause():
        ready.set()
        assert resume.wait(10)

    def configure(case):
        return replace(case, ports=workflow_ports(owner.pin(subject), case.task))

    with ThreadPoolExecutor() as pool:
        result = pool.submit(run_draft, ('{"candidate":"buffered"}',), callback=pause, configure=configure)
        assert ready.wait(10)
        owner.replace_policy(epoch, None)
        resume.set()
        output, calls = result.result(timeout=10)
        assert calls == 1 and output.result.value is None and output.result.release == "withheld"
        assert "buffered" not in repr(output.result)


def test_policy_epoch_skew_is_unavailable(tmp_path):
    session, owner, work = setup(tmp_path)
    Maintenance(session.ledger).apply_policy_change(session.stamp.tenant, "ahead", {})
    with pytest.raises(ReadUnavailable):
        Session.acquire(session.ledger, owner, work.authority.principal, work.point,
                        [session.views[0].covered_query], generation=1)


def test_reject_unbound_checkpoint_or_narrower_exact_scope(tmp_path):
    session, _, work = setup(tmp_path)
    original = exact_case("owners").inputs
    with pytest.raises(ReadUnavailable):
        session.exact(work, replace(original.read, query=replace(original.read.query, scope=frozenset({"graph"}))))
    with pytest.raises(ReadUnavailable):
        session.run(exact_case("owners").task, original)


def test_ranked_resolver_sources_keep_all_paths_and_exclude_exact_queries(tmp_path):
    from adaptive_planner.contracts import Intent, Reasoning, Route, Status
    from adaptive_planner.planner import Planner, Registry
    from enterprise_workflows.tools import base_query
    from tide.team_ranked import ResolverSources

    session, _, work = setup(tmp_path)
    ranked = ResolverSources(session, work)
    planner = Planner(Registry([ranked]), session.ports(work).policy)
    root = session.views[-1].covered_query.issue_for(session.stamp.tenant)
    query = replace(base_query(work, frozenset({ranked.need})), entities=(root,), intent=Intent.HISTORICAL,
                    reasoning=Reasoning.MULTI_HOP, capabilities=frozenset({Route.TEMPORAL}))
    result = planner.run(query)
    assert result.status == Status.SUFFICIENT
    assert len(result.evidence) == 2 and all(len(item.dependencies) == 4 for item in result.evidence)
    assert all(item.relevance > 0 for item in result.evidence)
    exact = exact_case("resolvers").inputs.read.query
    assert planner.run(replace(exact, capabilities=query.capabilities)).status == Status.UNSUPPORTED
