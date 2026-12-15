"""Research-only ranked resolver sources. Native exact answers stay on PinnedExact."""
from dataclasses import dataclass

from adaptive_planner.contracts import (
    Batch, Capability, Cost, Estimate, Evidence, Intent, Modality, Need, Reasoning, Route, Status,
)
from .issue_evaluator import IssueResolverResult
from .issue_model import IssueResolversQuery
from .team import Session


@dataclass(frozen=True)
class ResolverSources:
    session: Session
    task: object
    need = Need("resolver-sources", Modality.GRAPH)
    capability = Capability("ledger-resolver-sources", Route.TEMPORAL, frozenset({Intent.HISTORICAL}),
                            frozenset({Modality.GRAPH}), frozenset({Reasoning.MULTI_HOP}), historical=True)

    def estimate(self, query):
        # Experimental reservation, not a latency measurement.
        return Estimate(Cost(16, 500), 500)

    def execute(self, query, targets, attempt):
        attempt.checkpoint()
        session, task = self.session, self.task
        if (query.requires_exact or query.authorization != task.authority or query.point != task.point
                or query.scope != task.scope or targets != {self.need} or len(query.entities) != 1):
            return Batch(failure=Status.UNSUPPORTED)
        root, = query.entities
        view = next((v for v in session.views if isinstance(v.covered_query, IssueResolversQuery)
                     and v.covered_query.issue_for(session.stamp.tenant) == root), None)
        if view is None:
            return Batch(failure=Status.UNSUPPORTED)
        ports = session.ports(task)
        ports.check(task)
        native = session.pin.exact(view.covered_query, task.point, view.snapshot_id, scope=query.scope)
        if not isinstance(native, IssueResolverResult):
            return Batch(failure=Status.UNAVAILABLE)
        if sum(len(row.witnesses) for row in native.rows) > attempt.max_evidence:
            return Batch(failure=Status.BUDGET)
        # Rank only the edges actually supported by complete authorized paths.
        refs = {atom.fact for row in native.rows for path in row.witnesses for atom in path}
        graph = session.graph(task)
        from dataclasses import replace
        graph = replace(graph, edges=tuple(edge for edge in graph.edges if edge.fact in refs))
        scores = graph.personalized_pagerank([root.token])
        evidence = []
        for i, row in enumerate(native.rows):
            for j, path in enumerate(row.witnesses):
                attempt.checkpoint()
                link = path[1]
                evidence.append(Evidence(
                    f"resolver-{i}-{j}", self.need, "Authorized resolver support", link.source,
                    f"fact:{link.fact.fact_id}:{link.fact.version}", self.capability.strategy_id,
                    query.authorization, query.point, frozenset(atom.fact for atom in path),
                    scores.get(row.commit_id.token, 0.0),
                ))
        ports.check(task)
        return Batch(tuple(evidence))
