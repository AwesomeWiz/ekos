"""Temporal graph intelligence over one certified ledger view (Workstream: graph intelligence).

The graph is a pure function of ``(tenant, SnapshotPoint, policy)``: it is built from the ledger's
fact versions inside ONE read view, so its snapshot identity, epoch and coverage agree. It never
reads Neo4j; the Neo4j projection (``tide.projection``) is a derived index, and these algorithms are
the reference that projection queries must match.

Edges come from the shared fact relations, one edge per visible fact version:

    ownership           service_id  -OWNED_BY->    owner_id
    issue               issue_id    -IN_PROJECT->  project_id   (project-less issues: no edge)
    resolves            issue_id    -RESOLVED_BY-> commit_id
    commit_with_author  commit_id   -AUTHORED_BY-> author_id    (unknown author: no edge)

Every answer carries the fact versions that witness it and a completeness verdict. An answer is
``complete`` only if every node it visited is covered by a complete certificate for every relation
it traversed from that node (partition key = the node, or the whole relation). Absence of an edge is
reported as a fact only when complete; otherwise it is ``unknown``. Nothing is guessed.

Certification follows the ledger reader's rule exactly (``ReadView.certify``, store L6): a partition
owned by a connector scope counts only together with its move frontier, every partition of the same
relation and source instance registered by the read's ``known_epoch``. A fact that leaves one
partition is reported by the feed of the partition it moves to, so a gap anywhere in that set can
hide a departure; the graph may not call an answer complete where the ledger reader would not.

Personalized PageRank and degree centrality are marked EXPERIMENTAL: they rank, they do not prove.
"""

from collections import defaultdict, deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from .model import AuthorizationContext, FactReference, SnapshotPoint, TemporalFact
from .store import WHOLE_RELATION, Ledger, LedgerUnavailable, ReadView
from .store_codec import decode_version, to_us
from .visibility import ReadPolicy, ReadUnavailable, visible_versions

RELATIONS = {"ownership": "OWNED_BY", "issue": "IN_PROJECT", "resolves": "RESOLVED_BY",
             "commit_with_author": "AUTHORED_BY"}


@dataclass(frozen=True, slots=True, order=True)
class Edge:
    source: str
    target: str
    label: str
    relation: str
    fact: FactReference


@dataclass(frozen=True, slots=True)
class Path:
    node: str
    edges: tuple[Edge, ...]

    @property
    def witnesses(self) -> tuple[FactReference, ...]:
        return tuple(edge.fact for edge in self.edges)


@dataclass(frozen=True, slots=True)
class GraphAnswer:
    snapshot_id: str
    point: SnapshotPoint
    complete: bool
    uncovered: tuple[tuple[str, str], ...]   # (relation, node) pairs whose coverage is missing
    value: object


def edges_of(fact: TemporalFact) -> list[Edge]:
    from .store_codec import encode_fields
    encoded = encode_fields(fact.fields)
    label = RELATIONS.get(encoded.relation)
    if label is None or encoded.k1 is None or encoded.k2 is None:
        return []
    return [Edge(encoded.k1, encoded.k2, label, encoded.relation, fact.key)]


@dataclass
class TemporalGraph:
    tenant: str
    point: SnapshotPoint
    snapshot_id: str
    committed_epoch: int
    edges: tuple[Edge, ...]
    coverage: dict[tuple[str, str], bool] = field(repr=False)
    relations: tuple[str, ...] = tuple(RELATIONS)
    # (relation, partition) -> its move frontier; partitions without an owning scope are absent
    frontiers: dict[tuple[str, str], tuple[tuple[str, str], ...]] = field(default_factory=dict, repr=False)
    out: dict[str, list[Edge]] = field(init=False, repr=False)
    into: dict[str, list[Edge]] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self.out, self.into = defaultdict(list), defaultdict(list)
        for edge in sorted(self.edges):
            self.out[edge.source].append(edge)
            self.into[edge.target].append(edge)

    # ------------------------------------------------------------ construction

    @classmethod
    def build(cls, ledger: Ledger, tenant: str, point: SnapshotPoint, authorization: AuthorizationContext,
              can_read: ReadPolicy, relations: Iterable[str] = tuple(RELATIONS)) -> "TemporalGraph":
        relations = tuple(relations)
        with ledger.read_view(tenant) as view:
            if point.known_epoch > view.head:
                raise LedgerUnavailable("The requested epoch is not committed.")
            facts = view.versions(relations, point)
            rows = view.conn.execute(
                f"SELECT relation, partition_key, complete, valid_from, valid_to FROM coverage WHERE tenant = ? "
                f"AND relation IN ({','.join('?' * len(relations))}) AND tx_from <= ? AND (tx_to IS NULL OR ? < tx_to)",
                (tenant, *relations, point.known_epoch, point.known_epoch)).fetchall()
            frontiers = cls._frontiers(view, relations, point.known_epoch)
            snapshot_id, head = view.snapshot_id, view.head
        coverage: dict[tuple[str, str], bool] = {}
        at = to_us(point.valid_at)
        for row in rows:  # incomplete wins, and a certificate is silent outside its valid interval (L6)
            key = (row["relation"], row["partition_key"])
            coverage[key] = coverage.get(key, True) and row["complete"] == 1 and ReadView._covers(row, at)
        try:
            visible = visible_versions(facts, point, head, authorization, can_read)
        except ReadUnavailable as error:
            raise LedgerUnavailable("A fact's visibility could not be decided.") from error
        edges = tuple(edge for fact in visible for edge in edges_of(fact))
        return cls(tenant, point, snapshot_id, head, edges, coverage, relations, frontiers)

    @staticmethod
    def _frontiers(view: ReadView, relations: tuple[str, ...], known_epoch: int) -> dict:
        """Every scope-owned partition's move frontier, read in the graph's own view (same rule and
        same queries as ``ReadView.frontier``: the owner lookup ignores the registration epoch, the
        sibling set includes only partitions registered by ``known_epoch``)."""
        rows = view.conn.execute(
            f"SELECT relation, partition_key, source_instance, COALESCE(registered_epoch, 0) AS registered "
            f"FROM scope_partitions WHERE tenant = ? AND relation IN ({','.join('?' * len(relations))})",
            (view.tenant, *relations)).fetchall()
        siblings: dict[tuple[str, str], set[str]] = defaultdict(set)
        for row in rows:
            if row["registered"] <= known_epoch:
                siblings[(row["relation"], row["source_instance"])].add(row["partition_key"])
        return {(row["relation"], row["partition_key"]): tuple(
                    (row["relation"], k) for k in sorted(siblings[(row["relation"], row["source_instance"])]
                                                         | {row["partition_key"]}))
                for row in rows}

    # ------------------------------------------------------------ coverage

    def _partition_certified(self, relation: str, key: str) -> bool:
        whole = self.coverage.get((relation, WHOLE_RELATION))
        own = self.coverage.get((relation, key))
        if whole is False or own is False:
            return False
        return bool(whole or own)

    def certified(self, relation: str, node: str) -> bool:
        """``(relation, node)`` and its whole move frontier are certified (``ReadView.certify``)."""
        frontier = self.frontiers.get((relation, node), ((relation, node),))
        return all(self._partition_certified(r, k) for r, k in frontier)

    def _answer(self, value, uncovered: Iterable[tuple[str, str]]) -> GraphAnswer:
        uncovered = tuple(sorted(set(uncovered)))
        return GraphAnswer(self.snapshot_id, self.point, not uncovered, uncovered, value)

    def _relations(self, labels: Iterable[str] | None) -> set[str]:
        wanted = set(RELATIONS.values()) if labels is None else set(labels)
        return {relation for relation, label in RELATIONS.items() if label in wanted and relation in self.relations}

    # ------------------------------------------------------------ reachability and impact

    def reachable(self, start: str, *, labels: Iterable[str] | None = None, direction: str = "out",
                  max_depth: int | None = None) -> GraphAnswer:
        """BFS. ``value`` maps each reached node to one shortest witness ``Path`` (deterministic)."""
        if direction not in ("out", "in", "both"):
            raise ValueError("direction is out, in or both")
        relations = self._relations(labels)
        paths = {start: Path(start, ())}
        uncovered: list[tuple[str, str]] = []
        queue = deque([start])
        while queue:
            node = queue.popleft()
            depth = len(paths[node].edges)
            uncovered += [(r, node) for r in sorted(relations) if not self.certified(r, node)]
            if max_depth is not None and depth >= max_depth:
                continue
            steps = []
            if direction in ("out", "both"):
                steps += [(e, e.target) for e in self.out.get(node, ()) if e.relation in relations]
            if direction in ("in", "both"):
                steps += [(e, e.source) for e in self.into.get(node, ()) if e.relation in relations]
            for edge, nxt in steps:
                if nxt not in paths:
                    paths[nxt] = Path(nxt, paths[node].edges + (edge,))
                    queue.append(nxt)
        del paths[start]
        return self._answer(paths, uncovered)

    def impact(self, node: str, *, labels: Iterable[str] | None = None, max_depth: int | None = None) -> GraphAnswer:
        """Everything connected to ``node`` in either direction, with a witness path for each."""
        return self.reachable(node, labels=labels, direction="both", max_depth=max_depth)

    # ------------------------------------------------------------ structure

    def strongly_connected_components(self) -> list[tuple[str, ...]]:
        """Tarjan's algorithm (iterative). Returns components with more than one node, sorted."""
        index: dict[str, int] = {}
        low: dict[str, int] = {}
        on_stack: set[str] = set()
        stack: list[str] = []
        result: list[tuple[str, ...]] = []
        counter = 0
        nodes = sorted({e.source for e in self.edges} | {e.target for e in self.edges})
        for root in nodes:
            if root in index:
                continue
            work = [(root, iter(self.out.get(root, ())))]
            index[root] = low[root] = counter
            counter += 1
            stack.append(root)
            on_stack.add(root)
            while work:
                node, edges = work[-1]
                advanced = False
                for edge in edges:
                    nxt = edge.target
                    if nxt not in index:
                        index[nxt] = low[nxt] = counter
                        counter += 1
                        stack.append(nxt)
                        on_stack.add(nxt)
                        work.append((nxt, iter(self.out.get(nxt, ()))))
                        advanced = True
                        break
                    if nxt in on_stack:
                        low[node] = min(low[node], index[nxt])
                if advanced:
                    continue
                work.pop()
                if work:
                    parent = work[-1][0]
                    low[parent] = min(low[parent], low[node])
                if low[node] == index[node]:
                    component = []
                    while True:
                        member = stack.pop()
                        on_stack.discard(member)
                        component.append(member)
                        if member == node:
                            break
                    if len(component) > 1:
                        result.append(tuple(sorted(component)))
        return sorted(result)

    # ------------------------------------------------------------ ownership

    def ownership_gaps(self, services: Iterable[str]) -> GraphAnswer:
        """Per service: ('owned', owners, witnesses) | ('unowned',) only if certified | ('unknown',)."""
        value, uncovered = {}, []
        for service in sorted(set(services)):
            edges = [e for e in self.out.get(service, ()) if e.relation == "ownership"]
            if edges:
                value[service] = ("owned", tuple(sorted({e.target for e in edges})), tuple(e.fact for e in edges))
            elif self.certified("ownership", service):
                value[service] = ("unowned",)
            else:
                value[service] = ("unknown",)
                uncovered.append(("ownership", service))
        return self._answer(value, uncovered)

    # ------------------------------------------------------------ EXPERIMENTAL ranking

    def degree_centrality(self) -> dict[str, int]:
        """EXPERIMENTAL. Undirected degree (number of incident visible fact edges)."""
        degree: dict[str, int] = defaultdict(int)
        for edge in self.edges:
            degree[edge.source] += 1
            degree[edge.target] += 1
        return dict(sorted(degree.items()))

    def personalized_pagerank(self, seeds: Iterable[str], *, alpha: float = 0.15, iterations: int = 50,
                              tolerance: float = 1e-10) -> dict[str, float]:
        """EXPERIMENTAL. Power iteration on the undirected graph, restarting at ``seeds``."""
        seeds = sorted(set(seeds))
        neighbours: dict[str, list[str]] = defaultdict(list)
        for edge in self.edges:
            neighbours[edge.source].append(edge.target)
            neighbours[edge.target].append(edge.source)
        nodes = sorted(set(neighbours) | set(seeds))
        if not seeds:
            return {}
        restart = {n: (1.0 / len(seeds) if n in seeds else 0.0) for n in nodes}
        rank = dict(restart)
        for _ in range(iterations):
            nxt = {n: alpha * restart[n] for n in nodes}
            for node in nodes:
                links = neighbours.get(node)
                if links:
                    share = (1 - alpha) * rank[node] / len(links)
                    for other in links:
                        nxt[other] += share
                else:  # dangling mass returns to the seeds
                    for seed in seeds:
                        nxt[seed] += (1 - alpha) * rank[node] / len(seeds)
            delta = sum(abs(nxt[n] - rank[n]) for n in nodes)
            rank = nxt
            if delta < tolerance:
                break
        return rank


# ---------------------------------------------------------------- history

@dataclass(frozen=True, slots=True)
class GraphDiff:
    before: str
    after: str
    added: tuple[Edge, ...]
    removed: tuple[Edge, ...]
    complete: bool


def diff(before: TemporalGraph, after: TemporalGraph) -> GraphDiff:
    """Edges present at one point and not the other, compared by (source, target, label).

    A change of witness version for the same logical edge is not a structural change.
    """
    if before.tenant != after.tenant:
        raise ValueError("Cannot diff graphs of different tenants.")

    def by_key(graph):
        keyed: dict[tuple[str, str, str], Edge] = {}
        for edge in sorted(graph.edges):
            keyed.setdefault((edge.source, edge.target, edge.label), edge)
        return keyed

    old, new = by_key(before), by_key(after)
    complete = all(before.coverage.values()) and all(after.coverage.values()) and bool(before.coverage) \
        and bool(after.coverage)
    return GraphDiff(before.snapshot_id, after.snapshot_id, tuple(new[k] for k in sorted(new.keys() - old.keys())),
                     tuple(old[k] for k in sorted(old.keys() - new.keys())), complete)


@dataclass(frozen=True, slots=True)
class TimelineEntry:
    epoch: int
    action: str            # 'asserted' | 'retracted'
    relation: str
    fact: FactReference
    edge: Edge | None


def timeline(ledger: Ledger, tenant: str, entity: str, authorization: AuthorizationContext, can_read: ReadPolicy,
             *, through_epoch: int | None = None) -> tuple[str, list[TimelineEntry]]:
    """Incident timeline: every transaction-time assertion and retraction touching ``entity``.

    Ordered by commit epoch, then (retractions before assertions), then fact key. Versions the
    principal cannot read are omitted entirely; a policy failure makes the read unavailable.
    """
    with ledger.read_view(tenant) as view:
        through = view.head if through_epoch is None else through_epoch
        if through > view.head:
            raise LedgerUnavailable("The requested epoch is not committed.")
        rows = view.conn.execute("SELECT * FROM fact_versions WHERE tenant = ? AND (k1 = ? OR k2 = ?) AND tx_from <= ?",
                                 (tenant, entity, entity, through)).fetchall()
        snapshot_id = view.snapshot_id
    entries: list[TimelineEntry] = []
    for row in rows:
        fact = decode_version(row)
        from .visibility import _can_read_fact
        try:
            if not _can_read_fact(fact, authorization, can_read):
                continue
        except ReadUnavailable as error:
            raise LedgerUnavailable("A fact's visibility could not be decided.") from error
        edge = next(iter(edges_of(fact)), None)
        entries.append(TimelineEntry(fact.tx_from, "asserted", row["relation"], fact.key, edge))
        if fact.tx_to is not None and fact.tx_to <= through:
            entries.append(TimelineEntry(fact.tx_to, "retracted", row["relation"], fact.key, edge))
    order = {"retracted": 0, "asserted": 1}
    entries.sort(key=lambda e: (e.epoch, order[e.action], e.fact.fact_id, e.fact.version))
    return snapshot_id, entries


def as_of_series(ledger: Ledger, tenant: str, points: Iterable[SnapshotPoint], authorization: AuthorizationContext,
                 can_read: ReadPolicy, metric: Callable[[TemporalGraph], object]) -> list[tuple[SnapshotPoint, object]]:
    """Evaluate ``metric`` on the graph at each point (historical trend; each point is its own view)."""
    return [(point, metric(TemporalGraph.build(ledger, tenant, point, authorization, can_read))) for point in points]
