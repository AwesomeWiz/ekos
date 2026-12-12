"""Synthetic fixture inputs. Expected answers live in labels_v1."""

from dataclasses import dataclass, replace
from datetime import datetime, timezone
from decimal import Decimal

from adaptive_planner.contracts import AnswerKind, Evidence, ExactBinding, Modality, Need, Route
from adaptive_planner.simulation import AUTH, COUNT, ISSUES, MAPPING, OWNERS, POINT
from adaptive_planner.synthetic import FixturePolicy
from agent_runtime.contracts import Cancellation, Limits, Task, Usage
from enterprise_workflows.graph import Direction, GraphView, ImpactQuery, Relationship, RelationshipType, TraversalLimits
from enterprise_workflows.impact import ImpactInputs, IssueAssociation
from enterprise_workflows.registry import Workflow, WorkflowId
from enterprise_workflows.tools import DocumentBatch, EvidenceQuestions, ExactRead, base_query
from enterprise_workflows.workflows import Acquisition, InvestigationInputs, ProjectInputs, WORKFLOWS
from multimodal_reasoning.contracts import (
    Artifact, Claim, Compare, Diagram, DiagramLocation, Edge, Field, Kind, Observation, Page, Path, Quantity, Requirement, Trust,
)
from tide.issue_model import (
    Author, CommitWithAuthor, EntityId, Issue, IssueFactVersion, IssueRelation, IssueResolversQuery, OpenHighPriorityQuery,
    ResolutionAttribution, Resolves,
)
from tide.issue_snapshot import IssueSnapshot
from tide.model import FactReference, ServiceOwnersQuery, Snapshot, SnapshotPoint, SourceReference, TemporalFact, TimeBasis


DOC = SourceReference("enterprise-fixture-document", "v1", "docs")
CERTIFICATE = SourceReference("scoped-graph-certificate", "v1", "graph")
NEW = SnapshotPoint(datetime(2025, 1, 1, tzinfo=timezone.utc), 2)
LIMITS = Limits(Usage(256, 12, 0, 0, 0, 320, 300_000, 100_000), 10_000, plans=1, steps=24, calls=24)
SCOPE = frozenset({"docs", "graph"})
RESOLVER = IssueResolversQuery("github:r7:issue:historical")
LIST = OpenHighPriorityQuery(COUNT.project_id)


def entity(name, tenant=AUTH.principal.tenant):
    return EntityId.parse(tenant, f"github:r7:repository:{name}")


def task(name, *, point=POINT, scope=SCOPE, auth=AUTH, limits=LIMITS):
    rights = frozenset({"read", "verify"})
    return Task(name, "r7-fixture-agent", auth, scope, rights, rights, frozenset({Modality.GRAPH, Modality.TEXT, Modality.TABLE}),
                limits, "Investigate the authorized fixture records.", point, allow_partial=True)


def fact(key, fields, source, *, tenant=AUTH.principal.tenant, valid_from=POINT.valid_at, valid_to=None,
         tx_from=1, tx_to=None, version="v1"):
    cls = IssueFactVersion if isinstance(fields, (Issue, Resolves, CommitWithAuthor, Author)) else TemporalFact
    return cls(FactReference(tenant, key, version), fields, valid_from, valid_to, tx_from, tx_to,
               source.resource_id, source, TimeBasis.EFFECTIVE)


def link(dependent, dependency, identity, *, kind=RelationshipType.DEPENDS_ON, tenant=AUTH.principal.tenant, **interval):
    version = interval.get("version", "v1")
    source = SourceReference(f"graph-{identity}", version, "graph")
    return fact(identity, Relationship(entity(dependent, tenant), entity(dependency, tenant), kind), source,
                tenant=tenant, **interval)


def node(name, tenant=AUTH.principal.tenant):
    return fact(f"node-{name}", entity(name, tenant), SourceReference(f"inventory-{name}", "v1", "graph"), tenant=tenant)


def text(task_, name, need, observations=(), *, source=None, roots=()):
    source = source or SourceReference(name, "v1", "docs")
    base = Evidence(name, need, "Source observation", source, "page:1", "source_fixture", task_.authority, task_.point)
    return Artifact(base, Kind.TEXT, Page(1), f"Fixture record {name}.", trust=Trust.REVIEWED,
                    derivative=source if roots else None, roots=roots, observations=tuple(observations),
                    time_basis=TimeBasis.EFFECTIVE)


def question(name, field, *, independent=1):
    need = Need(name, Modality.TEXT)
    return Requirement(need, frozenset({Kind.TEXT})), Claim(name, frozenset({need}), field, min_independent=independent)


def exact_sources(task_, allowed_owner=True, *, witness_resources=None):
    tenant = task_.authority.principal.tenant
    issue = RESOLVER.issue_for(tenant)
    commit = EntityId.parse(tenant, "github:r7:commit:checkout:sha")
    author = EntityId.parse(tenant, "github:r7:account:author")
    sources = witness_resources or ("docs", "docs")
    history = (
        fact("history-issue", Issue(issue), DOC, tenant=tenant),
        fact("history-closure", Resolves(issue, commit, ResolutionAttribution.GITHUB_CLOSED_COMMIT), DOC, tenant=tenant),
        fact("commit-proof-a", CommitWithAuthor(commit, author), SourceReference("source-a", "v1", sources[0]), tenant=tenant),
        fact("commit-proof-b", CommitWithAuthor(commit, author), SourceReference("source-b", "v1", sources[1]), tenant=tenant),
        fact("history-author", Author(author), DOC, tenant=tenant),
    )
    owner_service = entity("checkout").token
    owners = tuple(replace(owner, fields=replace(owner.fields, service_id=owner_service))
                   for owner in OWNERS) if allowed_owner else ()
    raw = (
        ("owners", ServiceOwnersQuery(owner_service), "owners-r7", None, owners, AnswerKind.ROWS),
        ("list", LIST, "project-r7", MAPPING, ISSUES, AnswerKind.ROWS),
        ("count", COUNT, "project-r7", MAPPING, ISSUES, AnswerKind.COUNT),
        ("resolvers", RESOLVER, "resolvers-r7", None, history, AnswerKind.ROWS),
    )
    reads = []
    for key, native, snapshot, mapping, facts, answer in raw:
        point = task_.point
        if key == "owners":
            view = Snapshot(tenant, native, point, True, facts, snapshot_id=snapshot, committed_epoch=2)
        else:
            relations = frozenset(IssueRelation) if key == "resolvers" else frozenset({IssueRelation.ISSUE})
            view = IssueSnapshot(tenant, native, point, relations, facts, snapshot_id=snapshot,
                                 committed_epoch=2, mapping=mapping)
        query = replace(base_query(task_), query_id=key, answer=answer, capabilities=frozenset({Route.FRESH}),
                        exact=ExactBinding(native, snapshot, mapping.identity if mapping else None))
        reads.append(ExactRead(key, query, lambda _, frozen=view: frozen))
    return tuple(reads), tuple(owners) + ISSUES + history


@dataclass(frozen=True, slots=True)
class Scenario:
    workflow: Workflow
    task: Task
    inputs: object
    policy: object
    mode: str = ""

    def run(self):
        cancel = Cancellation()
        if self.mode == "cancel":
            cancel.cancel()
        epoch = (lambda auth: auth.policy_epoch + 1) if self.mode == "revoked" else (lambda auth: auth.policy_epoch)
        return WORKFLOWS.run(WorkflowId(self.workflow), self.task, self.inputs, self.policy, epoch, cancel=cancel,
                             local_model=self.mode == "model", dispatch=(lambda *_: False) if self.mode == "dispatch" else None)


def impact_case(name, *, depth=None):
    edges = [link("checkout", "library", "uses-library")]
    nodes = [node(key) for key in ("library", "checkout", "gateway", "worker", "isolated")]
    root = entity("library")
    point = NEW if name == "historical-new" else replace(POINT, known_epoch=2) if name == "historical-correction-new" else POINT
    tier = TraversalLimits()
    direction = Direction.UPSTREAM if name == "upstream" else Direction.DOWNSTREAM
    if name in {"transitive", "cycle", "upstream", "depth-bound", "node-bound", "edge-bound", "path-bound", "enrichment"}:
        edges.append(link("gateway", "checkout", "gateway-link"))
    if name == "upstream":
        root = entity("gateway")
    if name == "cycle":
        edges.append(link("library", "gateway", "cycle-back"))
    if name == "diamond":
        edges.extend((link("worker", "library", "worker-link"), link("gateway", "worker", "gateway-worker"),
                      link("gateway", "checkout", "gateway-checkout")))
    if name == "relationship-type":
        edges.append(link("worker", "library", "documentation", kind=RelationshipType.DOCUMENTS))
    if name == "disconnected":
        root = entity("isolated")
    if name == "authorized-empty-control":
        edges = []
    if name in {"historical-old", "historical-new"}:
        edges = [link("checkout", "library", "uses-library", valid_to=NEW.valid_at),
                 link("worker", "library", "worker-link", valid_from=NEW.valid_at, tx_from=2, version="v2")]
    if name.startswith("historical-correction"):
        edges = [link("checkout", "library", "uses-library", tx_to=2),
                 link("worker", "library", "uses-library", tx_from=2, version="v2")]
    if name in {"unauthorized-node", "unauthorized-edge"}:
        edges = [link("checkout", "library", "uses-library"), link("gateway", "checkout", "gateway-link")]
    denied = "node-checkout" if name == "unauthorized-node" else "uses-library" if name == "unauthorized-edge" else None
    if name == "tenant-collision":
        edges.extend((link("gateway", "checkout", "uses-library", tenant="other-tenant"),))
        nodes.extend((node("gateway", "other-tenant"), node("checkout", "other-tenant")))
    if name in {"depth-bound", "node-bound", "edge-bound", "path-bound"}:
        field_name = name.split("-")[0]
        setting = {"depth": 1, "node": 2, "edge": 1, "path": 1}[field_name]
        attr = {"depth": "depth", "node": "nodes", "edge": "edges", "path": "paths"}[field_name]
        tier = replace(tier, **{attr: setting})
    if depth is not None:
        tier = replace(tier, depth=depth)
    task_ = task(name, point=point)
    native = GraphView(AUTH.principal.tenant, AUTH, frozenset({"graph"}), "fixture-graph", point, 2,
                       MAPPING.identity, CERTIFICATE, name != "coverage-gap", tuple(nodes), tuple(edges))
    query = ImpactQuery(root, point, "fixture-graph", MAPPING.identity, direction, limits=tier)
    if name == "snapshot-mismatch":
        query = replace(query, snapshot_id="different-snapshot")
    if name == "mapping-mismatch":
        query = replace(query, mapping=replace(MAPPING.identity, revision="different-revision"))
    inputs = ImpactInputs(query, native)
    additional = ()
    if name == "architecture-conflict":
        req, claim = question("architecture-claim", Field(root, "documented-dependency-mode"))
        items = tuple(text(task_, doc, req.need, (Observation(claim.proposition, value),)) for doc, value in (
            ("design-brief", "synchronous"), ("architecture-review", "asynchronous"),
        ))
        inputs = replace(inputs, documents=(DocumentBatch("design", items),), questions=EvidenceQuestions((req,), (claim,)))
    if name in {"enrichment", "missing-ownership"}:
        reads, additional = exact_sources(task_, name != "missing-ownership")
        association = Field(entity("checkout"), "issue-association")
        req, claim = question("issue-link", association)
        issue = "jira:demo:issue:OPS-1" if name == "enrichment" else "jira:demo:issue:OPS-999"
        pairs = [(req, claim, "independent-triage-link", issue)]
        if name == "enrichment":
            for label, source, value in (
                ("historical-observation", "earlier-incidents", "related timeout observed"),
                ("design-rationale", "architecture-decision", "shared serialization contract"),
            ):
                required, finding = question(label, Field(entity("checkout"), label))
                pairs.append((required, finding, source, value))
        items = tuple(text(task_, source, required.need, (Observation(finding.proposition, value),))
                      for required, finding, source, value in pairs)
        inputs = replace(inputs, documents=(DocumentBatch("triage", items),),
                         questions=EvidenceQuestions(tuple(row[0] for row in pairs), tuple(row[1] for row in pairs)),
                         exact_reads=reads[:2], associations=(IssueAssociation(claim.claim_id, entity("checkout")),))
    if name == "missing-association":
        reads, additional = exact_sources(task_)
        inputs = replace(inputs, exact_reads=reads[1:2])
    if name == "provider-failure":
        reads, additional = exact_sources(task_)

        def unavailable(_):
            raise TimeoutError("Provider fixture unavailable.")

        inputs = replace(inputs, exact_reads=(replace(reads[0], reader=unavailable),))
    if name == "budget-exhaustion":
        task_ = replace(task_, limits=replace(LIMITS, calls=1))
    mode = {"model-unavailable": "model", "cancelled": "cancel", "revoked": "revoked", "dispatch-denied": "dispatch"}.get(name, "")
    allowed = frozenset(item.key for item in (*nodes, *edges, *additional) if item.key.fact_id != denied)
    return Scenario(Workflow.IMPACT, task_, inputs, FixturePolicy(AUTH, SCOPE, allowed), mode)


def diagram(task_, need):
    source = SourceReference("component-diagram", "v1", "docs")
    locator = DiagramLocation(1, "checkout-to-library")
    base = Evidence("dependency-diagram", need, "Explicit system edge", source, "diagram:1", "source_fixture",
                    task_.authority, task_.point)
    endpoints = entity("checkout"), entity("library")
    return Artifact(base, Kind.DIAGRAM, locator, Diagram(tuple((end, locator) for end in endpoints),
                    (Edge(*endpoints, "depends_on", locator),)), trust=Trust.NATIVE, time_basis=TimeBasis.EFFECTIVE)


def investigation_case(name, acquisition=Acquisition.CONDITIONAL):
    task_ = task(name)
    incident = name.startswith("incident")
    project = name == "project-report"
    exacts, facts = exact_sources(task_)
    policy = FixturePolicy(AUTH, SCOPE, frozenset(fact.key for fact in facts))
    if incident or project:
        dependency = Need("documented-dependency", Modality.GRAPH)
        requirement = Requirement(dependency, frozenset({Kind.DIAGRAM}))
        dependency_claim = Claim("documented-dependency", frozenset({dependency}), Path(entity("checkout"), entity("library")))
        if project:
            risk_req, risk_claim = question("observed-risk", Field(entity("checkout"), "documented-risk"))
            notice = text(task_, "risk-register", risk_req.need, (Observation(risk_claim.proposition, "single dependency"),))
            questions = EvidenceQuestions((requirement, risk_req), (dependency_claim, risk_claim))
            inputs = ProjectInputs((DocumentBatch("project", (diagram(task_, dependency), notice)),), questions, exacts, DOC)
            return Scenario(Workflow.PROJECT, task_, inputs, policy)
        pairs = tuple(question(name_, Field(entity("checkout"), name_),
                               independent=2 if name_.startswith("verified") else 1) for name_ in (
            "observed-symptom", "historical-observation", "temporal-observation",
            "candidate-cause", "verified-cause", "verified-effectiveness",
        ))
        observations = (
            ("timeline", 0, "request timeouts"), ("earlier-retrospective", 1, "similar latency symptoms"),
            ("timeline-order", 2, "timeouts were recorded after deployment"),
            ("incident-review", 3, "connection saturation"), ("runbook-review", 3, "capacity loss"),
        )
        items = tuple(text(task_, source, pairs[index][0].need, (Observation(pairs[index][1].proposition, value),))
                      for source, index, value in observations)
        questions = EvidenceQuestions((requirement,) + tuple(pair[0] for pair in pairs),
                                      (dependency_claim,) + tuple(pair[1] for pair in pairs))
        inputs = InvestigationInputs((DocumentBatch("timeline", (*items[:4], diagram(task_, dependency))),
                                      DocumentBatch("counterevidence", items[4:])), questions, exacts[-1:],
                                      required_batches=frozenset({"counterevidence"}), acquisition=acquisition)
        return Scenario(Workflow.INCIDENT, task_, inputs, policy)

    baseline, current = Need("documented-before", Modality.TEXT), Need("documented-after", Modality.TEXT)
    metric = Field("migration-observation", "reported-duration")
    time_claim = Claim("reported-change", frozenset({baseline, current}), Compare(metric, baseline, current))
    reqs = (Requirement(baseline, frozenset({Kind.TEXT})), Requirement(current, frozenset({Kind.TEXT})))
    initial = text(task_, "prior-comparison-report", baseline, (Observation(metric, Quantity(Decimal(40), "minute")),))
    follow = text(task_, "later-comparison-report", current, (Observation(metric, Quantity(Decimal(30), "minute")),))
    if name == "research-redundant":
        first = (initial, follow)
        later = (replace(text(task_, "quoted-prior-report", baseline, initial.observations, roots=(initial.base.source,)),
                         payload=initial.payload),)
    else:
        first, later = (initial,), (follow,)
    if name == "research-lineage":
        independent_req, independent_claim = question("independent-observation", Field("migration", "reported-plan"),
                                                      independent=2)
        original = text(task_, "original-brief", independent_req.need, (Observation(independent_claim.proposition, "staged"),))
        copied = replace(text(task_, "copied-brief", independent_req.need, original.observations,
                              roots=(original.base.source,)), payload=original.payload)
        first += (original,)
        later += (copied,)
        reqs += (independent_req,)
        claims = (time_claim, independent_claim)
    else:
        claims = (time_claim,)
    questions = EvidenceQuestions(reqs, claims)
    inputs = InvestigationInputs((DocumentBatch("initial", first), DocumentBatch("followup", later)),
                                  questions, acquisition=acquisition)
    return Scenario(Workflow.RESEARCH, task_, inputs, policy)
