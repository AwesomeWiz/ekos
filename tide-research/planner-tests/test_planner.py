from dataclasses import replace
from itertools import permutations, product

import pytest

from adaptive_planner.contracts import (
    AnswerKind, Batch, Budget, Capability, Cost, Estimate, Evidence, ExactBinding, Intent, Modality, Reasoning, Route,
    Status,
)
from adaptive_planner.planner import Planner, Registry
from adaptive_planner.simulation import (
    AUTH, BUDGET, IMAGE, ISSUES, MAPPING, OWNERS, PATH, POINT, POLICY, SCOPE, SOURCE, TEXT, cases, registry, simulate,
)
from adaptive_planner.synthetic import FixturePolicy, FreshFixture, ScriptedStrategy
from tide.issue_model import (
    Author, CommitWithAuthor, EntityId, IssueRelation, IssueResolversQuery, OpenHighPriorityQuery,
    ResolutionAttribution, Resolves,
)
from tide.issue_snapshot import IssueSnapshot
from tide.model import AuthorizationContext, FactReference, Principal, Snapshot, SourceReference
from tide.templates import QueryBindingError, bind_query


def query_named(name):
    return next(case.query for case in cases() if case.query.query_id == name)


SEMANTIC = query_named("semantic")
OWNERSHIP = query_named("ownership")
COUNT = query_named("issue_count")


def evidence(query, strategy, *, need=TEXT, value="supported", evidence_id="one", **changes):
    item = Evidence(evidence_id, need, value, SOURCE, "page:1", strategy, query.authorization, query.point)
    return replace(item, **changes)


def strategy(
    name, script, *, route=Route.VECTOR, cost=Cost(1, 5), points=600, historical=False, modalities=(Modality.TEXT,),
):
    cap = Capability(name, route, frozenset(Intent), frozenset(modalities), frozenset(Reasoning), historical)
    return ScriptedStrategy(cap, Estimate(cost, points), script)


def producing(name, **kwargs):
    def respond(query, targets, attempt):
        return Batch(tuple(evidence(query, name, need=need) for need in targets))
    return strategy(name, respond, **kwargs)


def planner(*strategies, policy=POLICY, **kwargs):
    return Planner(Registry(strategies), policy, **kwargs)


@pytest.mark.parametrize("case", cases(), ids=lambda case: case.query.query_id)
def test_labeled_scenarios(case):
    result = Planner(registry(), POLICY).run(case.query)
    assert result.status is case.expected
    first = Route(result.events[0].strategy_id) if result.events else None
    assert first == case.first
    if result.status not in {Status.EXACT, Status.SUFFICIENT}:
        assert result.exact is None and result.evidence == ()


def test_complete_exact_witnesses_are_retained_even_under_ranked_limit():
    reference = Planner(registry(), POLICY, max_evidence=1)
    owners = reference.run(OWNERSHIP)
    count = reference.run(COUNT)
    assert owners.status is count.status is Status.EXACT
    assert owners.exact.rows[0].witnesses == tuple(fact.witness() for fact in OWNERS)
    assert count.exact.visible_count == len(count.exact.evidence) == 1
    assert len(count.exact.evidence[0].witnesses) == 2
    assert count.exact.point == COUNT.point and count.exact.mapping == COUNT.exact.mapping


def test_native_list_witnesses_survive_the_planner():
    bound = OpenHighPriorityQuery(MAPPING.scope.token)
    snapshot = IssueSnapshot(
        AUTH.principal.tenant, bound, POINT, frozenset({IssueRelation.ISSUE}), ISSUES,
        snapshot_id="list", committed_epoch=2, mapping=MAPPING,
    )
    query = replace(OWNERSHIP, exact=ExactBinding(bound, "list", MAPPING.identity))
    result = planner(FreshFixture(lambda _: snapshot, Cost(1, 5))).run(query)
    assert result.status is Status.EXACT
    assert result.exact.rows[0].witnesses == tuple(fact.witness() for fact in ISSUES)


def test_native_resolver_alternative_paths_and_support_sources_survive_handoff():
    tenant = AUTH.principal.tenant
    issue_id = ISSUES[0].fields.issue_id
    commit = EntityId.parse(tenant, "github:demo:commit:repo:abc")
    author = EntityId.parse(tenant, "github:demo:account:42")
    support = SourceReference("attestation", "v3", "docs")
    payloads = (
        Resolves(issue_id, commit, ResolutionAttribution.ATTESTED_COMMIT_RESOLUTION),
        CommitWithAuthor(commit, author),
        Author(author),
    )
    link, commit_fact, author_fact = tuple(
        replace(ISSUES[0], key=FactReference(tenant, f"resolver-{index}", "v1"),
                fields=payload, additional_sources=(support,))
        for index, payload in enumerate(payloads)
    )
    facts = ISSUES + (link, commit_fact, author_fact)
    bound = IssueResolversQuery(issue_id.token)
    snapshot = IssueSnapshot(
        tenant, bound, POINT, frozenset(IssueRelation), facts, snapshot_id="resolver", committed_epoch=2,
    )
    query = replace(OWNERSHIP, exact=ExactBinding(bound, "resolver"), reasoning=Reasoning.MULTI_HOP)
    scope_checks = []
    policy = FixturePolicy(AUTH, SCOPE, frozenset(fact.key for fact in facts))

    def check(context, scope, dependencies):
        scope_checks.append(dependencies)
        return policy(context, scope, dependencies)

    result = planner(FreshFixture(lambda _: snapshot, Cost(1, 5)), policy=check).run(query)
    assert result.status is Status.EXACT
    assert result.exact.rows[0].witnesses == tuple(
        tuple(fact.witness() for fact in (root, link, commit_fact, author_fact)) for root in ISSUES
    )
    assert scope_checks[-1] == frozenset(fact.key for fact in facts)


@pytest.mark.parametrize("complete, expected", [(True, Status.EXACT), (False, Status.MISSING)])
def test_certified_empty_and_missing_coverage_are_distinct(complete, expected):
    snapshot = Snapshot(
        AUTH.principal.tenant, OWNERSHIP.exact.query, POINT, complete, (),
        snapshot_id=OWNERSHIP.exact.snapshot_id, committed_epoch=2,
    )
    result = planner(FreshFixture(lambda query: snapshot, Cost(1, 1))).run(OWNERSHIP)
    assert result.status is expected
    if complete:
        assert result.exact.rows == ()
    else:
        assert result.exact is None


def test_exact_binder_and_unsupported_contract_never_downgrade():
    with pytest.raises(QueryBindingError) as error:
        bind_query({"template": "service_owners", "template_version": 9, "params": {"service_id": "checkout"}})
    assert error.value.code == "unsupported"
    reference = Planner(registry(), POLICY)
    for value in (replace(OWNERSHIP, exact=None), replace(OWNERSHIP, answer=AnswerKind.COUNT),
                  replace(OWNERSHIP, point=None), replace(OWNERSHIP, answer=AnswerKind.EVIDENCE)):
        outcome = reference.run(value)
        assert outcome.status is Status.UNSUPPORTED and not outcome.events


def test_missing_or_unavailable_exact_route_and_unavailable_reuse():
    reference = planner(producing("temptingly-cheap", cost=Cost(), points=1000))
    only_reuse = replace(OWNERSHIP, capabilities=frozenset({Route.REUSE}))
    outcome = reference.run(only_reuse)
    assert outcome.status is Status.UNAVAILABLE and not outcome.events
    assert any(entry.route is Route.REUSE and entry.reason == "unavailable" for entry in outcome.plan.decisions)
    assert reference.run(OWNERSHIP).status is Status.UNAVAILABLE
    with pytest.raises(ValueError, match="unavailable"):
        Registry([producing("pretend-reuse", route=Route.REUSE)])


def test_snapshot_mismatch_fails_without_approximate_fallback():
    result = Planner(registry(), POLICY).run(replace(OWNERSHIP, exact=replace(OWNERSHIP.exact, snapshot_id="wrong")))
    assert result.status is Status.UNAVAILABLE and result.exact is None
    assert [event.strategy_id for event in result.events] == [Route.FRESH.value]


def test_historic_point_and_required_modalities_filter_before_ranking():
    routes = (
        producing("cheap-unscoped", cost=Cost(), points=1000),
        producing("text", historical=True),
        producing("image", route=Route.VISUAL, historical=True, modalities=(Modality.IMAGE,)),
    )
    request = replace(SEMANTIC, point=POINT, needs=frozenset({IMAGE}))
    outcome = planner(*routes).run(request)
    assert outcome.status is Status.SUFFICIENT
    assert [event.strategy_id for event in outcome.events] == ["image"]
    assert {d.strategy_id: d.reason for d in outcome.plan.decisions}["cheap-unscoped"] == "temporal_context"
    assert {d.strategy_id: d.reason for d in outcome.plan.decisions}["text"] == "required_modality"
    assert outcome.evidence[0].point == POINT


def test_disabled_capability_overrides_available_strategy():
    outcome = planner(producing("vector")).run(replace(SEMANTIC, capabilities=frozenset({Route.LEXICAL})))
    assert outcome.status is Status.UNAVAILABLE and not outcome.events


def test_unresolved_historical_request_never_uses_current_evidence():
    outcome = planner(producing("current")).run(replace(SEMANTIC, intent=Intent.HISTORICAL))
    assert outcome.status is Status.UNSUPPORTED and not outcome.events


def test_wrong_evidence_point_is_a_safe_retryable_failure():
    def expired(query, targets, attempt):
        return Batch((evidence(query, "wrong-point", point=None),))
    result = planner(strategy("wrong-point", expired, historical=True, points=900),
                     producing("backup", historical=True)).run(replace(SEMANTIC, point=POINT))
    assert result.status is Status.SUFFICIENT
    assert [event.status for event in result.events] == [Status.FAILED, Status.SUFFICIENT]
    assert all(item.point == POINT for item in result.evidence)


def test_equal_scores_have_stable_tie_break_under_every_registry_order():
    strategies = [producing("a"), producing("b"), producing("c")]
    reference = planner(*strategies).run(SEMANTIC)
    assert reference.plan.steps[0].strategy_id == "a" and reference.events[0].strategy_id == "a"
    for ordering in permutations(strategies):
        assert planner(*ordering).run(SEMANTIC) == reference


def test_hybrid_only_requests_missing_targets_and_preserves_prior_evidence():
    seen = []

    def synthesize(query, targets, attempt):
        seen.append(targets)
        return Batch((evidence(query, "graph", need=PATH),))

    request = replace(SEMANTIC, needs=frozenset({TEXT, PATH}))
    ref = planner(producing("text", points=800),
                  strategy("graph", synthesize, modalities=(Modality.TEXT, Modality.GRAPH)))
    result = ref.run(request)
    assert result.status is Status.SUFFICIENT
    assert seen == [frozenset({PATH})]
    assert {item.need for item in result.evidence} == {TEXT, PATH}
    assert result.plan.steps[0].fallback_to == "graph" and result.plan.steps[1].after == "text"
    assert len(result.events) == 2


def test_partially_covered_request_abstains_without_payload():
    result = planner(producing("text")).run(replace(SEMANTIC, needs=frozenset({TEXT, PATH})))
    assert result.status is Status.PARTIAL and not result.evidence
    assert result.events[-1].status is Status.PARTIAL


def test_conflicting_values_abstain_without_payload_or_rescue():
    def respond(query, targets, attempt):
        return Batch((evidence(query, "conflict", value="first"), evidence(query, "conflict", value="second")))

    result = planner(strategy("conflict", respond, points=900), producing("fallback")).run(SEMANTIC)
    assert result.status is Status.CONFLICT and not result.evidence
    assert len(result.events) == 1


def test_duplicate_lineage_order_does_not_change_deduplication():
    def adapter(reverse):
        def respond(query, targets, attempt):
            items = [evidence(query, "a", relevance=0.2), evidence(query, "a", relevance=0.8)]
            return Batch(tuple(reversed(items) if reverse else items))
        return strategy("a", respond)
    normal = planner(adapter(False)).run(SEMANTIC)
    reversed_result = planner(adapter(True)).run(SEMANTIC)
    assert normal == reversed_result
    assert len(normal.evidence) == 1 and normal.evidence[0].relevance == 0.8


def test_safe_failure_fallback_reserves_both_attempts():
    def broken(query, targets, attempt):
        raise RuntimeError("private diagnostics")
    result = planner(strategy("broken", broken, points=1000), producing("backup")).run(SEMANTIC)
    assert result.status is Status.SUFFICIENT and result.reserved == Cost(2, 10)
    assert [entry.status for entry in result.events] == [Status.FAILED, Status.SUFFICIENT]
    assert "private diagnostics" not in repr(result)


def test_cumulative_fallback_budget_can_skip_expensive_candidate():
    empty = lambda *_: Batch()
    reference = planner(strategy("first", empty, cost=Cost(3, 5), points=950),
                        producing("large", cost=Cost(3, 5), points=850),
                        producing("fits", cost=Cost(1, 5)))
    query = replace(SEMANTIC, budget=Budget(Cost(4, 50), 4, 4))
    result = reference.run(query)
    assert result.status is Status.SUFFICIENT
    assert [event.strategy_id for event in result.events] == ["first", "fits"]
    assert result.reserved == Cost(4, 10)


@pytest.mark.parametrize("budget", [
    Budget(Cost(0, 100), 4, 4), Budget(Cost(100, 0), 4, 4), Budget(BUDGET.limit, 0, 4),
    Budget(BUDGET.limit, 4, 0), Budget(Cost(100, 100, 1), 4, 4),
])
def test_budget_rejects_execution_before_adapters_are_invoked(budget):
    def must_not_run(*args):
        pytest.fail("adapter was invoked")
    result = planner(strategy("too-large", must_not_run, cost=Cost(2, 5, 2))).run(replace(SEMANTIC, budget=budget))
    assert result.status is Status.BUDGET and result.events == ()


def test_token_and_inference_reservations_and_overrun_detection():
    def respond(query, targets, attempt):
        return Batch((evidence(query, "a"),), used=Cost(1, 1, 4, 2))
    result = planner(strategy("a", respond, cost=Cost(1, 5, 4, 1))).run(SEMANTIC)
    assert result.status is Status.BUDGET and not result.evidence
    assert result.events[0].status is Status.BUDGET


def test_authorization_unavailable_uses_safe_terminal_status():
    def outage(*args):
        raise RuntimeError("policy offline")
    result = planner(producing("unused"), policy=outage).run(SEMANTIC)
    assert result.status is Status.AUTH_UNAVAILABLE and result.plan.steps == ()
    assert result.events == () and result.evidence == ()


@pytest.mark.parametrize("bad", [
    {"source": SourceReference("private", "v1", "secret")},
    {"authorization": AuthorizationContext(Principal("another-tenant", "reader"), 2)},
    {"dependencies": frozenset({FactReference("another-tenant", "fact", "v1")})},
    {"dependencies": frozenset({FactReference(AUTH.principal.tenant, "unknown", "v1")})},
])
def test_unapproved_evidence_never_escapes_or_causes_fallback(bad):
    def forbidden(query, targets, attempt):
        return Batch((evidence(query, "bad", **bad),))
    result = planner(strategy("bad", forbidden, points=1000), producing("fallback")).run(SEMANTIC)
    assert result.status is Status.DENIED and result.evidence == ()
    assert len(result.events) == 1


@pytest.mark.parametrize("exact", [False, True])
def test_revocation_during_fetch_rejects_release(exact):
    revoked = False

    def policy(*args):
        return not revoked and POLICY(*args)

    def approximate(query, targets, attempt):
        nonlocal revoked
        revoked = True
        return Batch((evidence(query, "a"),))

    def read(query):
        nonlocal revoked
        revoked = True
        return Snapshot(AUTH.principal.tenant, query.exact.query, POINT, True, OWNERS,
                        snapshot_id=query.exact.snapshot_id, committed_epoch=2)

    query = OWNERSHIP if exact else SEMANTIC
    adapter = FreshFixture(read, Cost(1, 1)) if exact else strategy("a", approximate)
    result = planner(adapter, policy=policy).run(query)
    assert result.status is Status.DENIED and not result.evidence and result.exact is None


@pytest.mark.parametrize("use_deadline", [True, False])
def test_deadline_and_cancellation_discard_inflight_evidence(use_deadline):
    now, cancelled = 0.0, False

    def interrupted(query, targets, attempt):
        nonlocal now, cancelled
        if use_deadline:
            now = attempt.deadline
        else:
            cancelled = True
        attempt.checkpoint()
        pytest.fail("provider must stop at checkpoint")

    result = planner(strategy("first", interrupted, points=900), producing("fallback"), clock=lambda: now).run(
        SEMANTIC, cancelled=lambda: cancelled,
    )
    assert result.status is (Status.BUDGET if use_deadline else Status.CANCELLED)
    assert result.evidence == () and result.reserved == Cost(1, 5)
    assert len(result.events) == 1


def test_late_result_from_noncooperative_adapter_cannot_be_released():
    now = 0.0

    def late(query, targets, attempt):
        nonlocal now
        now = attempt.deadline + 1
        return Batch((evidence(query, "late"),))

    result = planner(strategy("late", late), clock=lambda: now).run(SEMANTIC)
    assert result.status is Status.BUDGET and not result.evidence
    assert result.events[0].status is Status.BUDGET


@pytest.mark.parametrize("costs", [(0,), (3, 1), (0, 3, 2), (5, 1, 0, 4, 3, 0, 2)])
def test_reservations_and_steps_are_bounded_with_repeated_misses(costs):
    counts = []

    def miss(query, targets, attempt):
        counts.append(attempt.allocation.cpu_ms)
        return Batch()

    strategies = [strategy(f"s{i}", miss, cost=Cost(cost, 1)) for i, cost in enumerate(costs)]
    reference = planner(*strategies, clock=lambda: 0)
    for cpu, steps, invocations in product((0, 1, 4, 12), (0, 1, 3, 8), (0, 2, 4, 8)):
        counts.clear()
        budget = Budget(Cost(cpu, 300), steps, invocations)
        outcome = reference.run(replace(SEMANTIC, budget=budget))
        assert outcome.status in {Status.BUDGET, Status.MISSING}
        assert len(counts) == len(outcome.events) <= min(steps, invocations, len(costs))
        assert sum(counts) == outcome.reserved.cpu_ms <= cpu
        assert len({event.strategy_id for event in outcome.events}) == len(outcome.events)


def test_replay_compares_all_controls_and_exposes_future_control_as_unavailable():
    results = {row["policy"]: row for row in simulate()}
    assert results["adaptive"]["expected_status"] == results["adaptive"]["cases"] == 12
    assert results["adaptive"]["expected_first"] == 12
    assert results["fixed-hybrid"]["multi_step_requests"] > 0
    assert "availability" in results["future-tide-enabled"]
    for name, result in results.items():
        if name != "future-tide-enabled":
            assert result["budget_violations"] == result["eligibility_violations"] == 0
