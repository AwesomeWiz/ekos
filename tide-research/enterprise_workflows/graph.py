"""Authorized fixture graph projection and budgeted BFS."""

from collections import defaultdict, deque
from dataclasses import dataclass, field
from enum import StrEnum

from adaptive_planner.contracts import Evidence, Modality, Need
from agent_runtime.contracts import EvidenceBatch, Failure, Stop, ToolResult, Usage
from multimodal_reasoning.contracts import Artifact, Diagram, DiagramLocation, Edge, Field, Kind, Observation, Page, Trust
from tide.issue_model import EntityId
from tide.issue_snapshot import MappingIdentity
from tide.model import AuthorizationContext, SnapshotPoint, SourceReference, TemporalFact, TimeBasis


class RelationshipType(StrEnum):
    DEPENDS_ON = "depends_on"
    BUILDS_WITH = "builds_with"
    DOCUMENTS = "documents"


class Direction(StrEnum):
    DOWNSTREAM = "downstream"
    UPSTREAM = "upstream"


@dataclass(frozen=True, slots=True)
class Relationship:
    dependent: EntityId
    dependency: EntityId
    kind: RelationshipType


@dataclass(frozen=True, slots=True)
class TraversalLimits:
    depth: int = 5
    nodes: int = 17  # Includes the root.
    edges: int = 128  # Counts only admitted candidates.
    paths: int = 16  # One shortest path per reported component.

    def __post_init__(self):
        for value, cap in ((self.depth, 8), (self.nodes, 17), (self.edges, 128), (self.paths, 16)):
            if type(value) is not int or not 1 <= value <= cap:
                raise ValueError("Invalid traversal bound.")


@dataclass(frozen=True, slots=True)
class ImpactQuery:
    root: EntityId = field(repr=False)
    point: SnapshotPoint
    snapshot_id: str
    mapping: MappingIdentity
    direction: Direction = Direction.DOWNSTREAM
    relationship: RelationshipType = RelationshipType.DEPENDS_ON
    limits: TraversalLimits = TraversalLimits()

    def __post_init__(self):
        if (not isinstance(self.direction, Direction)
                or self.relationship not in (RelationshipType.DEPENDS_ON, RelationshipType.BUILDS_WITH)
                or not isinstance(self.relationship, RelationshipType)):
            raise ValueError("Invalid dependency traversal binding.")


@dataclass(frozen=True, slots=True)
class GraphView:
    tenant: str
    authorization: AuthorizationContext = field(repr=False)
    scope: frozenset[str] = field(repr=False)
    snapshot_id: str
    point: SnapshotPoint
    committed_epoch: int
    mapping: MappingIdentity
    certificate: SourceReference = field(repr=False)
    certified: bool
    nodes: tuple[TemporalFact[EntityId], ...] = field(repr=False)
    relationships: tuple[TemporalFact[Relationship], ...] = field(repr=False)

    def __post_init__(self):
        if (type(self.certified) is not bool or len(self.nodes) > 128 or len(self.relationships) > 256
                or any(not isinstance(node.fields, EntityId) for node in self.nodes)
                or any(not isinstance(link.fields, Relationship) for link in self.relationships)
                or self.certificate.resource_id not in self.scope
                or self.tenant != self.authorization.principal.tenant
                or type(self.committed_epoch) is not int or self.point.known_epoch > self.committed_epoch):
            raise ValueError("Invalid fixture graph view.")


GRAPH = Need("dependency-relationships", Modality.GRAPH)
SCAN = Need("dependency-coverage", Modality.TEXT)
SCAN_FIELD = Field("graph-scan", "coverage-status")
COVERAGE_FIELD = Field("graph-scan", "certified-closure")


@dataclass(frozen=True, slots=True)
class SelectedEdge:
    relationship: TemporalFact[Relationship]
    start: TemporalFact[EntityId]
    end: TemporalFact[EntityId]


def _sources(fact):
    return (fact.source, *fact.additional_sources)


def _allowed(context, scope, *facts):
    sources = frozenset(source.resource_id for fact in facts for source in _sources(fact))
    required = {resource for fact in facts for resource in (fact.resource_id, *fact.additional_resources)}
    if not (sources | required) <= scope:
        return False
    try:
        context.authorize(sources | required, frozenset(fact.key for fact in facts))
    except Stop as error:
        if error.failure is Failure.DENIED:
            return False
        raise
    if not required <= sources:
        # There must be a source reference for every resource the handoff will recheck.
        raise Stop(Failure.RESPONSE)
    return True


def _effective(fact, query):
    return (fact.key.tenant == query.root.tenant and fact.known_at(query.point.known_epoch)
            and fact.effective_at(query.point.valid_at))


def _check_watermark(fact, view):
    if fact.tx_from > view.committed_epoch or (fact.tx_to is not None and fact.tx_to > view.committed_epoch):
        raise Stop(Failure.SNAPSHOT)


def _adjacency(context, query, view):
    nodes = {}
    for fact in view.nodes:
        context.checkpoint()
        if (_effective(fact, query) and fact.fields.tenant == view.tenant and _allowed(context, view.scope, fact)):
            _check_watermark(fact, view)
            if nodes.setdefault(fact.fields, fact) != fact:
                raise Stop(Failure.SNAPSHOT)
    adjacency = defaultdict(list)
    identities = {}
    for fact in view.relationships:
        context.checkpoint()
        link = fact.fields
        if not _effective(fact, query) or link.kind is not query.relationship:
            continue
        start, end = nodes.get(link.dependent), nodes.get(link.dependency)
        if start is None or end is None or not _allowed(context, view.scope, fact, start, end):
            continue
        _check_watermark(fact, view)
        prior = identities.get(fact.key.fact_id)
        if prior is not None:
            if prior != fact:
                raise Stop(Failure.SNAPSHOT)
            continue
        identities[fact.key.fact_id] = fact
        parent, target = (end, start) if query.direction is Direction.DOWNSTREAM else (start, end)
        adjacency[parent.fields].append((target.fields, SelectedEdge(fact, start, end)))
    for outgoing in adjacency.values():
        outgoing.sort(key=lambda item: (item[0].token, item[1].relationship.key))
    return nodes, adjacency


def _walk(context, query, view):
    nodes, adjacency = _adjacency(context, query, view)
    root = nodes.get(query.root)
    if root is None:
        return (), "coverage_uncertified", None
    queue = deque([(query.root, 0)])
    visited = {query.root}
    selected = []
    seen_edges = 0
    deep = False
    limits = query.limits
    while queue:
        node, depth = queue.popleft()
        for target, edge in adjacency[node]:
            context.checkpoint()
            if seen_edges == limits.edges:
                return tuple(selected), "edge_limit", root
            seen_edges += 1
            if target in visited:
                continue
            if depth >= limits.depth:
                deep = True
                continue
            if len(visited) >= limits.nodes:
                return tuple(selected), "node_limit", root
            if len(selected) >= limits.paths:
                return tuple(selected), "path_limit", root
            visited.add(target)
            selected.append(edge)
            queue.append((target, depth + 1))
    reason = "depth_limit" if deep else "complete_authorized_view" if view.certified else "coverage_uncertified"
    return tuple(selected), reason, root


def _graph_artifact(task, selected):
    relationship, start, end = selected.relationship, selected.start, selected.end
    facts = (relationship, start, end)
    roots = tuple(dict.fromkeys(source for fact in facts for source in _sources(fact)))
    relation = relationship.fields
    locator = DiagramLocation(1, relationship.key.fact_id)
    item = Evidence(relationship.key.fact_id, GRAPH, "Authorized dependency record", relationship.source,
                    relationship.key.fact_id, "bounded_graph_view", task.authority, task.point,
                    frozenset(fact.key for fact in facts))
    nodes = tuple(dict.fromkeys(((relation.dependent, locator), (relation.dependency, locator))))
    return Artifact(item, Kind.DIAGRAM, locator,
                    Diagram(nodes, (Edge(relation.dependent, relation.dependency, relation.kind.value, locator),)),
                    trust=Trust.NATIVE, roots=roots, time_basis=TimeBasis.EFFECTIVE)


def graph_reader(query: ImpactQuery, view: GraphView):
    def read(context, _arguments):
        task = context.task
        if (query.root.tenant != view.tenant or task.authority != view.authorization
                or not view.scope <= task.scope):
            raise Stop(Failure.DENIED)
        if ((query.snapshot_id, query.point, query.mapping) != (view.snapshot_id, view.point, view.mapping)
                or task.point != query.point):
            raise Stop(Failure.SNAPSHOT)
        context.authorize(frozenset({view.certificate.resource_id}))
        # Fixed fixture estimate keeps the administrative ledger independent of hidden candidates.
        context.charge_nested(Usage(retrievals=1, cpu_ms=8))
        edges, status, root = _walk(context, query, view)
        observations = (Observation(SCAN_FIELD, status),)
        if status == "complete_authorized_view":
            observations += (Observation(COVERAGE_FIELD, True),)
        base = Evidence("authorized-graph-scan", SCAN, "Authorized graph coverage", view.certificate,
                        "page:1", "bounded_graph_view", task.authority, task.point,
                        frozenset({root.key}) if root else frozenset())
        scan = Artifact(base, Kind.TEXT, Page(1), "Authorized temporal dependency traversal.", trust=Trust.NATIVE,
                        observations=observations, time_basis=TimeBasis.EFFECTIVE,
                        roots=_sources(root) if root else ())
        return ToolResult(EvidenceBatch(tuple(_graph_artifact(task, edge) for edge in edges) + (scan,)), Usage())

    return read
