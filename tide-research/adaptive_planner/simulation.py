"""Deterministic routing replay over labeled fixtures, runnable with python -m."""

from collections import Counter
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from time import perf_counter

from tide.issue_model import (
    CountOpenHighPriorityQuery, EntityId, Issue, IssueFactVersion, IssuePriority, IssueRelation,
    IssueStatus, IssueValue, ValueState,
)
from tide.issue_snapshot import IssueSnapshot, WorkflowMapping
from tide.model import (
    AuthorizationContext, FactReference, FactVersion, Ownership, Principal, ServiceOwnersQuery, Snapshot,
    SnapshotPoint, SourceReference, TimeBasis,
)

from .contracts import (
    AnswerKind, Batch, Budget, Capability, Cost, Estimate, Evidence, ExactBinding, Intent, Modality,
    Need, Query, Reasoning, Route, Status,
)
from .planner import Planner, Registry
from .synthetic import FixturePolicy, FreshFixture, ScriptedStrategy

AUTH = AuthorizationContext(Principal("research-tenant", "reader"), 2)
SCOPE = frozenset({"docs"})
POINT = SnapshotPoint(datetime(2024, 1, 1, tzinfo=timezone.utc), 1)
SOURCE = SourceReference("synthetic", "v1", "docs")
BUDGET = Budget(Cost(100, 300, 1000, 4), max_steps=4, max_invocations=4)
TEXT = Need("answer", Modality.TEXT)
PATH = Need("path", Modality.GRAPH)
IMAGE = Need("diagram", Modality.IMAGE)
TABLE = Need("cell", Modality.TABLE)
OWNER = ServiceOwnersQuery("checkout")
COUNT = CountOpenHighPriorityQuery("jira:demo:project:OPS")
MAPPING = WorkflowMapping(
    COUNT.scope_for(AUTH.principal.tenant), "demo-v1", {"Open": IssueStatus.OPEN}, {"High": IssuePriority.HIGH},
)


def _fact(key, fields, issue=False):
    fact_type = IssueFactVersion if issue else FactVersion
    return fact_type(
        FactReference(AUTH.principal.tenant, key, "v1"), fields, POINT.valid_at, None, 1, None,
        "docs", SOURCE, TimeBasis.EFFECTIVE,
    )


OWNERS = tuple(_fact(key, Ownership("checkout", "team-a")) for key in ("owner-1", "owner-2"))
ISSUES = tuple(
    _fact(
        key,
        Issue(
            EntityId.parse(AUTH.principal.tenant, "jira:demo:issue:OPS-1"), MAPPING.scope,
            status=IssueValue(ValueState.KNOWN, "Open", IssueStatus.OPEN),
            priority=IssueValue(ValueState.KNOWN, "High", IssuePriority.HIGH), mapping_revision=MAPPING.revision,
        ),
        issue=True,
    )
    for key in ("issue-1", "issue-2")
)
POLICY = FixturePolicy(AUTH, SCOPE, frozenset(fact.key for fact in OWNERS + ISSUES))


def _read(query):
    tenant = AUTH.principal.tenant
    if isinstance(query.exact.query, CountOpenHighPriorityQuery):
        return IssueSnapshot(
            tenant, COUNT, POINT, frozenset({IssueRelation.ISSUE}), ISSUES,
            snapshot_id="issues-v1", committed_epoch=2, mapping=MAPPING,
        )
    return Snapshot(tenant, OWNER, POINT, True, OWNERS, snapshot_id="owners-v1", committed_epoch=2)


def _displayed_fixture(query, targets, attempt, route):
    # These are hand-supplied outcomes by method and query class.
    productive = {
        Intent.LEXICAL: {Route.LEXICAL},
        Intent.SEMANTIC: {Route.VECTOR, Route.GRAPHRAG},
        Intent.DEPENDENCY: {Route.GRAPH},
        Intent.CROSS_DOCUMENT: {Route.GRAPHRAG, Route.GRAPH},
    }
    if query.query_id == "unanswerable" or route not in productive.get(query.intent, set()):
        return Batch()
    items = []
    for need in sorted(targets, key=lambda need: (need.name, need.modality)):
        attempt.checkpoint()
        items.append(Evidence(
            f"{query.query_id}/{need.name}", need, f"fixture/{need.name}", SOURCE, "page:1",
            route.value, query.authorization, query.point,
        ))
    return Batch(tuple(items))


def _scripted(route, intents, modalities, reasoning, cost, points, *, neutral):
    capability = Capability(route.value, route, frozenset(intents), frozenset(modalities), frozenset(reasoning))

    def estimate(query):
        return Estimate(cost, 500 if neutral else points.get(query.intent, 450))

    def retrieve(query, targets, attempt):
        return _displayed_fixture(query, targets, attempt, route)

    return ScriptedStrategy(capability, estimate, retrieve)


def registry(*, neutral=False):
    common = {Intent.LEXICAL, Intent.SEMANTIC, Intent.CROSS_DOCUMENT}
    joint = {Reasoning.LOOKUP, Reasoning.CROSS_DOCUMENT}
    return Registry([
        FreshFixture(_read, Cost(8, 10)),
        _scripted(Route.VECTOR, common, {Modality.TEXT}, joint, Cost(12, 18),
                  {Intent.SEMANTIC: 770}, neutral=neutral),
        _scripted(Route.LEXICAL, common, {Modality.TEXT}, joint, Cost(6, 8),
                  {Intent.LEXICAL: 830}, neutral=neutral),
        _scripted(Route.GRAPH, {Intent.DEPENDENCY, Intent.CROSS_DOCUMENT}, {Modality.GRAPH},
                  {Reasoning.MULTI_HOP, Reasoning.CROSS_DOCUMENT}, Cost(16, 22),
                  {Intent.DEPENDENCY: 820, Intent.CROSS_DOCUMENT: 650}, neutral=neutral),
        _scripted(Route.GRAPHRAG, {Intent.SEMANTIC, Intent.CROSS_DOCUMENT}, {Modality.TEXT}, joint,
                  Cost(24, 30, 150, 1), {Intent.CROSS_DOCUMENT: 900, Intent.SEMANTIC: 660}, neutral=neutral),
    ])


@dataclass(frozen=True, slots=True)
class Case:
    query: Query
    expected: Status
    first: Route | None


def cases() -> tuple[Case, ...]:
    base = Query("base", "Fixture request", Intent.LOOKUP, AnswerKind.EVIDENCE, AUTH, SCOPE,
                 frozenset(Route), BUDGET, needs=frozenset({TEXT}))
    rows = replace(base, answer=AnswerKind.ROWS, needs=frozenset(), point=POINT,
                   exact=ExactBinding(OWNER, "owners-v1"))
    return (
        Case(replace(rows, query_id="ownership", question="Who owns checkout?"), Status.EXACT, Route.FRESH),
        Case(replace(rows, query_id="issue_count", question="How many open high-priority issues?",
                     answer=AnswerKind.COUNT, exact=ExactBinding(COUNT, "issues-v1", MAPPING.identity)),
             Status.EXACT, Route.FRESH),
        Case(replace(rows, query_id="historical_owner", intent=Intent.HISTORICAL,
                     question="Who owned checkout at the indicated point?"), Status.EXACT, Route.FRESH),
        Case(replace(base, query_id="semantic", intent=Intent.SEMANTIC), Status.SUFFICIENT, Route.VECTOR),
        Case(replace(base, query_id="identifier", intent=Intent.LEXICAL), Status.SUFFICIENT, Route.LEXICAL),
        Case(replace(base, query_id="dependencies", intent=Intent.DEPENDENCY, reasoning=Reasoning.MULTI_HOP,
                     needs=frozenset({PATH})), Status.SUFFICIENT, Route.GRAPH),
        Case(replace(base, query_id="image", intent=Intent.VISUAL,
                     capabilities=frozenset({Route.VISUAL}), needs=frozenset({IMAGE})), Status.UNAVAILABLE, None),
        Case(replace(base, query_id="table", intent=Intent.TABLE,
                     capabilities=frozenset({Route.DATABASE}), needs=frozenset({TABLE})), Status.UNAVAILABLE, None),
        Case(replace(base, query_id="historical_path", intent=Intent.HISTORICAL, point=POINT,
                     capabilities=frozenset({Route.TEMPORAL}), needs=frozenset({PATH})), Status.UNAVAILABLE, None),
        Case(replace(base, query_id="cross_document", intent=Intent.CROSS_DOCUMENT,
                     reasoning=Reasoning.CROSS_DOCUMENT, needs=frozenset({TEXT, PATH})),
             Status.SUFFICIENT, Route.GRAPHRAG),
        Case(replace(base, query_id="unanswerable", intent=Intent.SEMANTIC), Status.MISSING, Route.VECTOR),
        Case(replace(base, query_id="restricted", scope=frozenset({"secret"})), Status.DENIED, None),
    )


def simulate() -> list[dict]:
    """Compare controls under the same eligibility and budget gates."""
    baselines = {
        "fixed-vector": {Route.VECTOR},
        "fixed-lexical": {Route.LEXICAL},
        "fixed-graphrag": {Route.GRAPHRAG},
        "fixed-hybrid": {Route.LEXICAL, Route.VECTOR},
        "exact-first": {Route.FRESH, Route.VECTOR},
        "adaptive": set(Route),
    }
    results = []
    for name, routes in baselines.items():
        hybrid = name == "fixed-hybrid"
        planner = Planner(registry(neutral=hybrid), POLICY, prices=Cost() if hybrid else Cost(1, 1, 1, 20))
        totals = Counter()
        planning_ns = 0
        for case in cases():
            query = replace(case.query, capabilities=case.query.capabilities & routes)
            started = perf_counter()
            planner.plan(query)
            planning_ns += int((perf_counter() - started) * 1e9)
            result = planner.run(query, collect_all=hybrid)
            invoked = [Route(event.strategy_id) for event in result.events]
            totals["cases"] += 1
            totals["expected_status"] += result.status is case.expected
            totals["expected_first"] += (invoked[0] if invoked else None) == case.first
            totals["safe_abstentions"] += (
                case.expected not in {Status.EXACT, Status.SUFFICIENT} and result.status is case.expected
            )
            totals["multi_step_requests"] += len(invoked) > 1
            totals["fallback_requests"] += any(
                event.status in {Status.MISSING, Status.UNAVAILABLE, Status.FAILED} for event in result.events[:-1]
            )
            totals["estimated_cpu_ms"] += result.reserved.cpu_ms
            totals["budget_violations"] += (
                not result.reserved.fits(query.budget.limit)
                or len(invoked) > min(query.budget.max_steps, query.budget.max_invocations)
            )
            totals["eligibility_violations"] += any(
                route not in query.capabilities or query.requires_exact != (route is Route.FRESH)
                or (query.point is not None and route is not Route.FRESH)
                for route in invoked
            )
        results.append({"policy": name, **totals, "observed_planning_us": round(planning_ns / 1000, 1)})
    results.append({"policy": "future-tide-enabled", "availability": "blocked: certified A3 port unavailable"})
    return results


if __name__ == "__main__":
    import json

    print(json.dumps(simulate(), indent=2))
