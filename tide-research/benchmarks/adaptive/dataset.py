"""Versioned benchmark assembly. Expected observations never come from evaluation."""

from dataclasses import dataclass, replace
from datetime import datetime, timezone

from adaptive_planner.contracts import AnswerKind, Budget, Cost, ExactBinding, Intent, Modality, Need, Query, Reasoning, Route, Status
from tide.issue_model import (
    Author, CommitWithAuthor, CountOpenHighPriorityQuery, EntityId, Issue, IssueFactVersion, IssuePriority,
    IssueRelation, IssueResolversQuery, IssueStatus, IssueValue, OpenHighPriorityQuery, ResolutionAttribution,
    Resolves, ValueState,
)
from tide.issue_snapshot import IssueSnapshot, WorkflowMapping
from tide.model import (
    AuthorizationContext, FactReference, FactVersion, Ownership, Principal, ServiceOwnersQuery, Snapshot,
    SnapshotPoint, SourceReference, TimeBasis,
)

from .catalog_v1 import EXACT_FAMILIES, FAMILIES, VERSION

SPLITS = ("dev", "tune", "heldout")
TEXT_ROUTES = frozenset({Route.VECTOR, Route.LEXICAL, Route.GRAPHRAG})
T, V, G, D = Modality.TEXT, Modality.IMAGE, Modality.GRAPH, Modality.TABLE
LEX, VEC, RAG = Route.LEXICAL, Route.VECTOR, Route.GRAPHRAG
POINT = SnapshotPoint(datetime(2025, 6, 1, tzinfo=timezone.utc), 2)
HISTORY = SnapshotPoint(datetime(2024, 6, 1, tzinfo=timezone.utc), 1)
START = datetime(2024, 1, 1, tzinfo=timezone.utc)
CHANGE = datetime(2025, 1, 1, tzinfo=timezone.utc)
BUDGET = Budget(Cost(150, 300, 1200, 8), max_steps=4, max_invocations=4)


@dataclass(frozen=True)
class Profile:
    category: str
    intent: Intent
    modalities: tuple[Modality, ...]
    routes: frozenset[Route]
    # Indices select fixture snippets. -1 denotes a deliberately non-relevant snippet.
    hits: tuple[tuple[Route, tuple[int, ...]], ...]
    status: Status = Status.SUFFICIENT
    reasoning: Reasoning = Reasoning.LOOKUP
    historical: bool = False


def _text(category, intent, hits, *, parts=1, status=Status.SUFFICIENT):
    return Profile(category, intent, (T,) * parts, TEXT_ROUTES, tuple(hits.items()), status)


PROFILES = {
    "identifier": _text("lexical", Intent.LEXICAL, {LEX: (0,), VEC: (-1,), RAG: (0,)}),
    "vector": _text("semantic", Intent.SEMANTIC, {VEC: (0,), LEX: (-1,), RAG: (0,)}),
    "lexical-doc": _text("semantic", Intent.SEMANTIC, {VEC: (-1,), LEX: (0,), RAG: (0,)}),
    "either": _text("semantic", Intent.SEMANTIC, {VEC: (0,), LEX: (0,), RAG: (0,)}),
    "fallback": _text("semantic", Intent.SEMANTIC, {LEX: (0,), RAG: (0,)}),
    "split": _text("multi-part", Intent.SEMANTIC, {VEC: (0,), LEX: (1,), RAG: (0, 1)}, parts=2),
    "redundant": _text("multi-part", Intent.SEMANTIC, {VEC: (0, 1), LEX: (0, 1), RAG: (0, 1)}, parts=2),
    "unanswerable": _text("unanswerable", Intent.SEMANTIC, {}, status=Status.MISSING),
    "failed": _text("provider-failure", Intent.SEMANTIC, {}, status=Status.FAILED),
    "conflict": _text("conflict", Intent.SEMANTIC, {VEC: (0, 1), RAG: (0, 1), LEX: (0, 1)}, status=Status.CONFLICT),
    "budget": _text("budget", Intent.SEMANTIC, {}, status=Status.BUDGET),
    "denied": _text("authorization", Intent.SEMANTIC, {}, status=Status.DENIED),
    "retrieval-denied": _text("authorization", Intent.SEMANTIC, {VEC: (-1,), LEX: (-1,), RAG: (-1,)}, status=Status.DENIED),
    "ambiguous": _text("ambiguous", Intent.LOOKUP, {}, status=Status.UNSUPPORTED),
    "graph": Profile("multi-hop", Intent.DEPENDENCY, (G,), frozenset({Route.GRAPH}),
                     ((Route.GRAPH, (0,)),), reasoning=Reasoning.MULTI_HOP),
    "mixed": Profile("multi-part", Intent.CROSS_DOCUMENT, (T, G), TEXT_ROUTES | {Route.GRAPH},
                     ((RAG, (0,)), (VEC, (0,)), (LEX, (0,)), (Route.GRAPH, (1,))), reasoning=Reasoning.CROSS_DOCUMENT),
    "cross": Profile("cross-document", Intent.CROSS_DOCUMENT, (T, T), TEXT_ROUTES,
                     ((RAG, (0, 1)), (VEC, (0,)), (LEX, (1,))), reasoning=Reasoning.CROSS_DOCUMENT),
    "historical": Profile("historical", Intent.HISTORICAL, (G,), frozenset({Route.TEMPORAL}),
                           ((Route.TEMPORAL, (0,)),), historical=True),
    "obsolete": Profile("historical", Intent.HISTORICAL, (G,), frozenset({Route.TEMPORAL}),
                         ((Route.TEMPORAL, (0,)),), historical=True),
    "image": Profile("visual", Intent.VISUAL, (V,), frozenset({Route.VISUAL}), ((Route.VISUAL, (0,)),)),
    "table": Profile("table", Intent.TABLE, (D,), frozenset({Route.DATABASE}), ((Route.DATABASE, (0,)),)),
    "structured": Profile("database", Intent.LOOKUP, (D,), frozenset({Route.DATABASE}), ((Route.DATABASE, (0,)),)),
    "missing-temporal": Profile("missing-capability", Intent.HISTORICAL, (G,), frozenset({Route.TEMPORAL}), (),
                                Status.UNAVAILABLE, historical=True),
    "missing-visual": Profile("missing-capability", Intent.VISUAL, (V,), frozenset({Route.VISUAL}), (), Status.UNAVAILABLE),
    "missing-db": Profile("missing-capability", Intent.TABLE, (D,), frozenset({Route.DATABASE}), (), Status.UNAVAILABLE),
}


@dataclass(frozen=True)
class Snippet:
    evidence_id: str
    need: Need
    value: str
    resource: str


@dataclass(frozen=True)
class Case:
    version: str
    family: str
    split: str
    category: str
    query: Query
    allowed_routes: frozenset[Route]
    acceptable: frozenset[Status]
    qrels: frozenset[str] = frozenset()
    sources: tuple[Snippet, ...] = ()
    responses: tuple[tuple[Route, tuple[int, ...]], ...] = ()
    expected_exact: tuple | None = None
    snapshot: Snapshot | IssueSnapshot | None = None
    policy_resources: frozenset[str] = frozenset()
    unavailable: frozenset[Route] = frozenset()
    provider_failure: bool = False
    label_origin: str = "authored fixture, no external reviewer"


def _ranked(family, split, row):
    key, name, question, values = row
    profile = PROFILES[name]
    identifier = f"{family}/{key}"
    scope = f"{family}:knowledge"
    auth = AuthorizationContext(Principal(f"{family}-tenant", "benchmark-reader"), 2)
    needs = tuple(Need(f"part-{i + 1}", modality) for i, modality in enumerate(profile.modalities))
    snippets = tuple(
        Snippet(f"{identifier}:e{i}", needs[min(i, len(needs) - 1)], value, scope)
        for i, value in enumerate(values)
    )
    distractor = Snippet(f"{identifier}:decoy", needs[0], "unrelated fixture record",
                         "forbidden-resource" if name == "retrieval-denied" else scope)
    request_scope = frozenset({"forbidden-resource" if name == "denied" else scope})
    answer = AnswerKind.ROWS if name == "ambiguous" else AnswerKind.EVIDENCE
    query = Query(
        identifier, question, profile.intent, answer, auth, request_scope, frozenset(Route),
        Budget(Cost(1, 300), 4, 4) if name == "budget" else BUDGET,
        point=HISTORY if profile.historical else None, reasoning=profile.reasoning,
        needs=frozenset(needs) if answer is AnswerKind.EVIDENCE else frozenset(),
    )
    unavailable = profile.routes if profile.status is Status.UNAVAILABLE else frozenset()
    if unavailable:
        # The request explicitly needs unavailable capabilities.
        query = replace(query, capabilities=unavailable)
    allowed = (
        frozenset()
        if name in {"ambiguous", "denied", "budget"} or unavailable
        else profile.routes
    )
    return Case(
        VERSION, family, split, profile.category, query, allowed, frozenset({profile.status}),
        frozenset(item.evidence_id for item in snippets), snippets + (distractor,), profile.hits,
        policy_resources=frozenset({scope}), unavailable=unavailable, provider_failure=name == "failed",
        label_origin="authored question and scenario, profile-derived fixture labels, no external reviewer",
    )


def _source(family, alias):
    return SourceReference(f"{family}:source:{alias}", "v1", f"{family}:knowledge")


def _key(tenant, alias):
    return FactReference(tenant, alias, "v1")


def _atom(tenant, family, alias):
    source = _source(family, alias)
    return tenant, alias, "v1", source.source_id, source.version, source.resource_id, ()


def _issue_facts(family, tenant):
    project = EntityId.parse(tenant, f"jira:{family}:project:OPS")
    issue = EntityId.parse(tenant, f"jira:{family}:issue:A")
    other = EntityId.parse(tenant, f"jira:{family}:issue:B")
    commit = EntityId.parse(tenant, f"github:{family}:commit:tools:commit-x")
    author = EntityId.parse(tenant, f"github:{family}:account:contributor")
    mapping = WorkflowMapping(project, "map-v1", {"Open": IssueStatus.OPEN, "Closed": IssueStatus.CLOSED},
                              {"Urgent": IssuePriority.HIGH})

    def fact(alias, value, resource=None):
        source = _source(family, alias)
        return IssueFactVersion(_key(tenant, alias), value, START, None, 1, None,
                                resource or source.resource_id, source, TimeBasis.EFFECTIVE)

    opened = IssueValue(ValueState.KNOWN, "Open", IssueStatus.OPEN)
    closed = IssueValue(ValueState.KNOWN, "Closed", IssueStatus.CLOSED)
    urgent = IssueValue(ValueState.KNOWN, "Urgent", IssuePriority.HIGH)
    membership = (
        fact("a", Issue(issue, project, status=opened, priority=urgent, mapping_revision=mapping.revision)),
        fact("a-alt", Issue(issue, project, status=opened, priority=urgent, mapping_revision=mapping.revision)),
        fact("closed", Issue(other, project, status=closed, priority=urgent, mapping_revision=mapping.revision)),
        fact("hidden", Issue(other, project, status=opened, priority=urgent, mapping_revision=mapping.revision),
             "forbidden-resource"),
    )
    resolver = (
        fact("root", Issue(issue, project)), fact("root-alt", Issue(issue, project)),
        fact("link", Resolves(issue, commit, ResolutionAttribution.ATTESTED_COMMIT_RESOLUTION)),
        fact("commit", CommitWithAuthor(commit, author)), fact("author", Author(author)),
    )
    return mapping, issue, membership, resolver


def _exact(family, split, row):
    key, kind, question, label = row
    identifier = f"{family}/{key}"
    tenant = f"{family}-tenant"
    resource = f"{family}:knowledge"
    scope = frozenset({resource})
    auth = AuthorizationContext(Principal(tenant, "benchmark-reader"), 2)
    point = HISTORY if kind == "history" else POINT
    status = {"denied": Status.DENIED, "incomplete": Status.MISSING}.get(kind, Status.EXACT)
    issue_category = kind.removeprefix("empty-")
    category = {
        "history": "historical", "list": "exact-list", "count": "exact-count", "resolver": "exact-resolver",
        "denied": "authorization", "incomplete": "missing-capability",
    }.get(kind if kind == "empty-owner" else issue_category, "exact-ownership")

    def atom(alias):
        return _atom(tenant, family, alias)

    pin = None
    answer = AnswerKind.ROWS
    if issue_category in {"list", "count", "resolver"}:
        mapping, issue, membership, resolver = _issue_facts(family, tenant)
        if issue_category == "resolver":
            bound = IssueResolversQuery(issue.token)
            facts = () if kind == "empty-resolver" else resolver
            relations = frozenset(IssueRelation)
            expected = () if not label else ((
                f"github:{family}:commit:tools:{label[0]}", f"github:{family}:account:{label[1]}",
                tuple((atom(root), atom("link"), atom("commit"), atom("author")) for root in label[2]),
            ),)
            mapping = None
        else:
            is_count = issue_category == "count"
            bound = (CountOpenHighPriorityQuery if is_count else OpenHighPriorityQuery)(mapping.scope.token)
            answer = AnswerKind.COUNT if is_count else AnswerKind.ROWS
            facts = () if kind.startswith("empty-") else membership
            pin = mapping.identity
            relations = frozenset({IssueRelation.ISSUE})
            labeled_rows = ((("A", ("a", "a-alt")),) if label else ()) if is_count else label
            expected = tuple((f"jira:{family}:issue:{native}", tuple(map(atom, refs))) for native, refs in labeled_rows)
            if is_count:
                expected = label, expected
        snapshot = IssueSnapshot(tenant, bound, point, relations, facts, snapshot_id=identifier,
                                 committed_epoch=2, mapping=mapping)
    else:
        bound = ServiceOwnersQuery(f"{family}-service")

        def ownership(alias, team, start, end=None, epoch=1):
            return FactVersion(_key(tenant, alias), Ownership(bound.service_id, team), start, end, epoch, None,
                               resource, _source(family, alias), TimeBasis.EFFECTIVE)

        facts = () if kind == "empty-owner" else (
            ownership("o-old", "team-old", START, CHANGE),
            ownership("o-now", "team-current", CHANGE, epoch=2),
            ownership("o-alt", "team-current", CHANGE, epoch=2),
        )
        snapshot = Snapshot(tenant, bound, point, kind != "incomplete", facts,
                            snapshot_id=identifier, committed_epoch=2)
        expected = ((label[0], tuple(map(atom, sorted(label[1])))),) if label else ()
    allowed = frozenset() if kind == "denied" else frozenset({Route.FRESH})
    query = Query(
        identifier, question, Intent.HISTORICAL if kind == "history" else Intent.LOOKUP,
        answer, auth, frozenset({"forbidden-resource"}) if kind == "denied" else scope, frozenset(Route),
        BUDGET, point=point, exact=ExactBinding(bound, identifier, pin),
    )
    return Case(VERSION, family, split, category, query, allowed, frozenset({status}),
                expected_exact=expected if status is Status.EXACT else None, snapshot=snapshot, policy_resources=scope)


def load_dataset(version=VERSION, partition="all") -> tuple[Case, ...]:
    """Load a frozen dataset version and disjoint query-family partition."""
    if version != VERSION or partition not in (*SPLITS, "all"):
        raise ValueError("Unsupported dataset version or partition.")
    cases = tuple(
        builder(family, split, row)
        for builder, families in ((_ranked, FAMILIES), (_exact, EXACT_FAMILIES))
        for family, split, rows in families if partition in (split, "all")
        for row in rows
    )
    if len({case.query.query_id for case in cases}) != len(cases):
        raise ValueError("Duplicate benchmark IDs.")
    return cases
