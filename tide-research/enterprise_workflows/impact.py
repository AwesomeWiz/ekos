"""Engineering impact discovery with R5 path and claim verification."""

from dataclasses import dataclass, field
from enum import StrEnum

from adaptive_planner.contracts import Modality, Need
from agent_runtime.contracts import Argument, Kind, Plan, Ref, Step, ToolId
from agent_runtime.planning import Registry
from multimodal_reasoning.contracts import Citation, Claim, Diagram, Field, Kind as ArtifactKind, Path, Requirement, Response
from tide.evaluator import ExactResult
from tide.issue_evaluator import IssueListResult
from tide.issue_model import EntityId
from tide.model import ServiceOwnersQuery

from .graph import (
    COVERAGE_FIELD, GRAPH, SCAN, SCAN_FIELD, Direction, GraphView, ImpactQuery, graph_reader,
)
from .registry import Prepared
from .tools import DocumentBatch, EvidenceQuestions, ExactRead, documents, fresh, reason, step, tool, verifier


GRAPH_READ = ToolId("impact_graph")
DOCUMENTS = ToolId("impact_documents")
EXACT = ToolId("impact_exact")
VERIFY = ToolId("impact_verify")
OWNERSHIP = Need("impact-ownership-coverage", Modality.TEXT)


@dataclass(frozen=True, slots=True)
class IssueAssociation:
    claim: str
    service: EntityId = field(repr=False)


@dataclass(frozen=True, slots=True)
class ImpactInputs:
    query: ImpactQuery
    graph: GraphView = field(repr=False)
    documents: tuple[DocumentBatch, ...] = ()
    questions: EvidenceQuestions = EvidenceQuestions()
    exact_reads: tuple[ExactRead, ...] = ()
    associations: tuple[IssueAssociation, ...] = ()


class Classification(StrEnum):
    DIRECT_POTENTIAL_IMPACT = "direct_potential_impact"
    INDIRECT_POTENTIAL_IMPACT = "indirect_potential_impact"
    DIRECT_DEPENDENCY = "direct_dependency"
    INDIRECT_DEPENDENCY = "indirect_dependency"


@dataclass(frozen=True, slots=True)
class ImpactPath:
    components: tuple[str, ...] = field(repr=False)  # Root first in the requested traversal direction.
    classification: Classification
    relationships: tuple[str, ...] = field(repr=False)
    citations: tuple[Citation, ...] = field(repr=False)


@dataclass(frozen=True, slots=True)
class RelevantIssue:
    service: str = field(repr=False)
    issue: str = field(repr=False)
    association: tuple[Citation, ...] = field(repr=False)


@dataclass(frozen=True, slots=True)
class ImpactReport:
    query: ImpactQuery
    paths: tuple[ImpactPath, ...] = field(repr=False)
    coverage: str | None
    exhaustive_authorized_view: bool
    issues: tuple[RelevantIssue, ...] = field(repr=False)
    ownership: tuple[ExactResult, ...] = field(repr=False)
    missing_ownership: tuple[str, ...] = field(repr=False)


def prepare(task, inputs: ImpactInputs, policy):
    query = inputs.query
    declared = {claim.claim_id: claim.proposition for claim in inputs.questions.claims}
    if "missing-ownership" in declared or any(name.startswith("graph-") for name in declared):
        raise ValueError("Graph claim IDs are reserved.")
    reserved = {GRAPH, SCAN, OWNERSHIP}
    if any(req.need in reserved for req in inputs.questions.requirements) or any(
        item.base.need in reserved for batch in inputs.documents for item in batch.items
    ):
        raise ValueError("Supplemental evidence must use its own source lanes.")
    for association in inputs.associations:
        field_ = declared.get(association.claim)
        if (not isinstance(field_, Field) or field_.subject != association.service
                or not field_.predicate.startswith("issue-association")):
            raise ValueError("Issue associations require a bound claim about the same service.")
    owner_reads = tuple((f"owner-{i}", f"exact-{i}") for i, read in enumerate(inputs.exact_reads)
                        if read.query.exact is not None and isinstance(read.query.exact.query, ServiceOwnersQuery))
    if 2 + query.limits.paths + len(inputs.questions.claims) + bool(owner_reads) > 24:
        raise ValueError("Impact claims exceed the verifier's supported shape.")

    def verify(context, args):
        diagrams = [item.payload for item in context.evidence if item.base.need == GRAPH
                    and isinstance(item.payload, Diagram)]
        downstream = query.direction is Direction.DOWNSTREAM
        endpoints = {edge.start if downstream else edge.end for diagram in diagrams for edge in diagram.edges}
        claims = [
            Claim("graph-scan", frozenset({SCAN}), SCAN_FIELD),
            Claim("graph-coverage", frozenset({SCAN}), COVERAGE_FIELD, True),
        ]
        requirements = [Requirement(SCAN, frozenset({ArtifactKind.TEXT}))]
        if endpoints:
            requirements.append(Requirement(GRAPH, frozenset({ArtifactKind.DIAGRAM})))
        for index, target in enumerate(sorted(endpoints, key=lambda identity: identity.token)):
            start, end = (target, query.root) if downstream else (query.root, target)
            claims.append(Claim(f"graph-path-{index}", frozenset({GRAPH}),
                                Path(start, end, query.relationship.value, query.limits.depth)))
        reached = {target.token for target in endpoints}
        owners_found = {args[key].exact.query.service_id for key, _ in owner_reads if args[key].exact.rows}
        missing = bool(owner_reads) and bool(reached - owners_found)
        if missing:
            requirements.append(Requirement(OWNERSHIP, frozenset({ArtifactKind.TEXT})))
            claims.append(Claim("missing-ownership", frozenset({OWNERSHIP}), Field("impact-owners", "complete-coverage")))
        return reason(context, policy, EvidenceQuestions(
            tuple(requirements) + inputs.questions.requirements, tuple(claims) + inputs.questions.claims,
        ), partial=task.allow_partial)

    tools = [
        tool(task, GRAPH_READ, (), Kind.EVIDENCE, graph_reader(query, inputs.graph),
             modalities=frozenset({GRAPH.modality, SCAN.modality})),
        verifier(task, VERIFY, verify, tuple(Argument(key, Kind.EXACT) for key, _ in owner_reads)),
    ]
    steps = [step("graph", GRAPH_READ)]
    if inputs.documents:
        tools.append(documents(task, inputs.documents, policy, DOCUMENTS))
        steps.extend(step(f"document-{i}", DOCUMENTS, key=batch.key) for i, batch in enumerate(inputs.documents))
    if inputs.exact_reads:
        tools.append(fresh(task, inputs.exact_reads, policy, EXACT))
        steps.extend(step(f"exact-{i}", EXACT, key=read.key) for i, read in enumerate(inputs.exact_reads))
    steps.append(Step("verify", VERIFY, tuple((key, Ref(parent)) for key, parent in owner_reads),
                      tuple(s.step_id for s in steps)))
    return Prepared(Registry(tuple(tools)), Plan(tuple(steps), "verify"))


def impact_report(result, inputs: ImpactInputs) -> ImpactReport | None:
    response = result.value
    if not isinstance(response, Response):
        return None
    findings = {finding.claim_id: finding for finding in response.findings}
    query = inputs.query
    downstream = query.direction is Direction.DOWNSTREAM
    paths = []
    for finding in findings.values():
        if not finding.claim_id.startswith("graph-path-") or not isinstance(finding.value, tuple):
            continue
        components = finding.value[::-1] if downstream else finding.value
        citations = finding.support[::-1] if downstream else finding.support
        if downstream:
            label = Classification.DIRECT_POTENTIAL_IMPACT if len(citations) == 1 else Classification.INDIRECT_POTENTIAL_IMPACT
        else:
            label = Classification.DIRECT_DEPENDENCY if len(citations) == 1 else Classification.INDIRECT_DEPENDENCY
        paths.append(ImpactPath(components, label, tuple(citation.locator.element for citation in citations), citations))
    paths.sort(key=lambda path: (len(path.relationships), path.components))
    reached = {path.components[-1] for path in paths}
    visible_issues = {
        row.issue_id.token for outcome in result.exact_inputs if isinstance(outcome.exact, IssueListResult)
        for row in outcome.exact.rows
    }
    issues = []
    for association in inputs.associations:
        source = findings.get(association.claim)
        if (association.service.tenant == query.root.tenant and association.service.token in reached
                and source is not None and isinstance(source.value, str) and source.value in visible_issues):
            issues.append(RelevantIssue(association.service.token, source.value, source.support))

    ownership = tuple(outcome.exact for outcome in result.exact_inputs if isinstance(outcome.exact, ExactResult)
                      and isinstance(outcome.exact.query, ServiceOwnersQuery)
                      and outcome.exact.query.service_id in reached)
    owned_ids = {exact.query.service_id for exact in ownership if exact.rows}
    scan = findings.get("graph-scan")
    covered = findings.get("graph-coverage")
    coverage = scan.value if scan else None
    exhaustive = bool(covered and covered.value is True)
    if exhaustive and any(key.startswith("graph-path-") for key in response.unanswered):
        coverage, exhaustive = "path_verification_incomplete", False
    return ImpactReport(query, tuple(paths), coverage, exhaustive,
                        tuple(issues), ownership, tuple(sorted(reached - owned_ids)))
