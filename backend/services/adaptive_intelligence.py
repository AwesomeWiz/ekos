"""Internal, controlled application routing over the published R2/R4/R8 ports.

The catalog is trusted configuration, not a request schema. No HTTP route or
semantic release authority is installed by this module.
"""

from dataclasses import dataclass, field, replace
from enum import StrEnum
from math import ceil
from time import monotonic, perf_counter_ns, process_time_ns

from adaptive_planner.contracts import (
    AnswerKind, Batch, Budget as RetrievalBudget, Capability, Cost, Estimate, Evidence, Intent, Modality, Need,
    Query, Route, Status as RetrievalStatus,
)
from adaptive_planner.planner import Planner, Registry
from adaptive_planner.synthetic import ScriptedStrategy
from agent_runtime.contracts import Failure, Limits, Stop, Task, Usage
from agent_runtime.runtime import ToolContext
from intelligence.durable_fresh import FreshRequest, FreshStatus, PendingFresh
from intelligence.entry import Ports, Question
from intelligence.inference import DraftReview, debit_model, review_draft
from intelligence.live_text import GrantBoundLane, IntentOption, PlanStatus, match_intent, run_bound_question, select_intent
from knowledge.source_identity import canonical_digest, component, storage_id
from model_runtime.contracts import Budget, Cancellation, Control, Usage as ModelUsage
from multimodal_reasoning.contracts import (
    Artifact, Claim, ClaimState, Diagram, DiagramLocation, Edge, Kind, Locator, Request, Requirement, Response,
    Status as ReasoningStatus, Trust,
)
from services.fresh_query_service import FreshQueryService, GitHubFixtureBinding
from services.live_intelligence_service import ExactIntent
from services.qualified_retrieval import (
    ProjectionAuthority, ProjectionUnavailable, compatible_index, matches_vector_artifact, scoped_candidates,
)
from services.source_access import ReadScope
from tide.model import AuthorizationContext, FactReference, SnapshotPoint, SourceReference, TimeBasis, validate_identifier


class Family(StrEnum):
    EXACT = "exact"
    HISTORICAL = "historical_exact"
    SEMANTIC = "semantic"
    GRAPH = "graph_relationship"
    HYBRID = "hybrid"
    INVESTIGATION = "read_only_investigation"
    DOCUMENT = "document_text"
    VISUAL = "visual"


class Status(StrEnum):
    EXACT_READY = "exact_ready"
    SUPPORTED = "supported"
    CLARIFY = "clarification_required"
    UNSUPPORTED = "unsupported"
    DENIED = "authorization_denied"
    UNAVAILABLE = "unavailable"
    INSUFFICIENT = "insufficient_evidence"
    CONFLICT = "conflicting_evidence"
    BUDGET = "budget_exhausted"
    CANCELLED = "cancelled"


class Ranking(StrEnum):
    ADAPTIVE = "adaptive_cost_order"
    FIXED_VECTOR_FIRST = "fixed_vector_first"


RANKED_ROUTES = {
    Family.SEMANTIC: frozenset({Route.VECTOR}), Family.DOCUMENT: frozenset({Route.VECTOR}),
    Family.GRAPH: frozenset({Route.GRAPH}),
    Family.HYBRID: frozenset({Route.VECTOR, Route.GRAPH}),
    Family.INVESTIGATION: frozenset({Route.VECTOR, Route.GRAPH}),
}
INTENTS = {Family.SEMANTIC: Intent.SEMANTIC, Family.DOCUMENT: Intent.SEMANTIC, Family.GRAPH: Intent.DEPENDENCY,
           Family.HYBRID: Intent.CROSS_DOCUMENT, Family.INVESTIGATION: Intent.CROSS_DOCUMENT}
MODALITIES = {Route.VECTOR: Modality.TEXT, Route.GRAPH: Modality.GRAPH}
# Conservative reservations. Vector is informed by the measured warm BGE pilot;
# graph is an initial estimate, not a measured Neo4j cost model.
ESTIMATES = {Route.VECTOR: Estimate(Cost(850, 650), 1000), Route.GRAPH: Estimate(Cost(200, 700), 1000)}
DRAFT_LEASE = Usage(inferences=1, input_tokens=1600, output_tokens=64, context_bytes=8000)
VERIFY_LEASE = Usage(context_bytes=32000)


@dataclass(frozen=True, slots=True)
class GraphBinding:
    """One explicitly bound native commit-to-repository relationship.

    No cross-provider entity equivalence or historical coverage is inferred.
    R5's diagram locator is a logical graph-view locator, not a document page.
    """

    need: Need
    commit_sha: str

    def artifact(self, scope: ReadScope, auth: AuthorizationContext) -> Artifact:
        if self.need.modality is not Modality.GRAPH:
            raise ValueError("Graph bindings require a graph need")
        # The team has not ratified a cross-schema source-instance translator.
        # Only the controlled subset whose raw and escaped token agree is admitted.
        if component(scope.identity.source_instance) != scope.identity.source_instance:
            raise ValueError("Source-instance mapping requires coordination")
        commit = GitHubFixtureBinding(scope.identity, "commit", self.commit_sha, scope.projection)
        repository = GitHubFixtureBinding(scope.identity, "repository", None, scope.projection)
        start, end = commit.reference(), repository.reference()
        key = "github-source-v1:edge:" + canonical_digest([start.resource_id, "BELONGS_TO", end.resource_id])
        source = SourceReference(key, scope.projection, key)
        if not {start.resource_id, end.resource_id, key} <= set(scope.resources):
            raise ValueError("Native relationship grant incomplete")
        locator = DiagramLocation(1, key)
        diagram = Diagram(((commit.entity(), DiagramLocation(1, start.resource_id)),
                           (repository.entity(), DiagramLocation(1, end.resource_id))),
                          (Edge(commit.entity(), repository.entity(), "BELONGS_TO", locator),))
        base = Evidence(storage_id(scope.projection, key), self.need, "Authorized relationship", source,
                        key, "canonical-graph", auth)
        return Artifact(base, Kind.DIAGRAM, locator, diagram, source_instance=scope.identity.source_instance,
                        trust=Trust.NATIVE, extraction_method="canonical graph relationship", roots=(start, end))


@dataclass(frozen=True, slots=True)
class RankedBinding:
    authorization: AuthorizationContext
    scope: ReadScope = field(repr=False)
    requirements: tuple[Requirement, ...]
    claims: tuple[Claim, ...] = field(repr=False)
    documents: tuple[Artifact, ...] = field(default=(), repr=False)
    relationships: tuple[GraphBinding, ...] = field(default=(), repr=False)

    def artifacts(self) -> tuple[Artifact, ...]:
        # R2 covers declared needs; R5 decides claims, including contradictions.
        # The current text capability reviews a direct canonical projection.
        # A derivative or additional root needs a separately certified extraction binding.
        if any(item.derivative is not None or item.roots not in ((), (item.base.source,)) for item in self.documents):
            raise ValueError("Uncertified document lineage")
        documents = tuple(replace(item, base=replace(item.base, value="Authorized source segment"))
                          for item in self.documents)
        graph = tuple(item.artifact(self.scope, self.authorization) for item in self.relationships)
        return documents + graph


@dataclass(frozen=True, slots=True)
class CatalogEntry:
    option: IntentOption
    family: Family
    exact: ExactIntent | None = field(default=None, repr=False)
    ranked: RankedBinding | None = field(default=None, repr=False)

    def __post_init__(self):
        if self.family in {Family.EXACT, Family.HISTORICAL}:
            if (self.exact is None or self.ranked is not None or self.exact.option.key != self.option.key
                    or self.exact.option.phrases != self.option.phrases):
                raise ValueError("Exact family requires a pre-bound typed intent")
        elif self.family in RANKED_ROUTES:
            if self.ranked is None or self.exact is not None:
                raise ValueError("Ranked family requires a controlled evidence binding")
        elif self.exact is not None or self.ranked is not None:
            raise ValueError("Unsupported family cannot supply an executable binding")


@dataclass(frozen=True, slots=True)
class RetrievalMeasurement:
    route: Route
    elapsed_ns: int
    process_cpu_ns: int
    candidates: int | None
    admitted: int | None
    status: RetrievalStatus
    embedding_usage: ModelUsage | None = None


@dataclass(frozen=True, slots=True)
class EvidenceReference:
    """Application citation envelope reusing the native R5 locator and lineage types."""

    evidence_id: str = field(repr=False)
    source: SourceReference = field(repr=False)
    roots: tuple[SourceReference, ...] = field(repr=False)
    source_instance: str = field(repr=False)
    locator: Locator = field(repr=False)
    strategy: str
    kind: Kind
    authorization: AuthorizationContext = field(repr=False)
    state: ClaimState
    extraction_method: str
    point: SnapshotPoint | None = None
    derivative: SourceReference | None = field(default=None, repr=False)
    dependencies: frozenset[FactReference] = field(default=frozenset(), repr=False)
    trust: Trust = Trust.PROVISIONAL
    time_basis: TimeBasis = TimeBasis.OBSERVED


@dataclass(frozen=True, slots=True)
class Answer:
    status: Status
    family: Family | None = None
    exact: PendingFresh | None = field(default=None, repr=False)
    verified: Response | None = field(default=None, repr=False)
    evidence: tuple[EvidenceReference, ...] = field(default=(), repr=False)
    classification_usage: ModelUsage | None = None
    retrieval: tuple[RetrievalMeasurement, ...] = ()
    workflow_usage: Usage = Usage()
    workflow_estimated: bool = False
    draft_usage: Usage = Usage()
    elapsed_ns: int = 0


_FRESH_STATUS = {FreshStatus.EXACT: Status.EXACT_READY, FreshStatus.EMPTY: Status.EXACT_READY,
                 FreshStatus.INSUFFICIENT: Status.INSUFFICIENT,
                 FreshStatus.CONFLICT: Status.CONFLICT}
_FAILURE_STATUS = {Failure.DENIED: Status.DENIED, Failure.SNAPSHOT: Status.DENIED, Failure.EPOCH: Status.DENIED,
                   Failure.INSUFFICIENT: Status.INSUFFICIENT, Failure.CONFLICT: Status.CONFLICT,
                   Failure.BUDGET: Status.BUDGET, Failure.TIMEOUT: Status.BUDGET, Failure.CANCELLED: Status.CANCELLED}
_PLAN_STATUS = {PlanStatus.AMBIGUOUS: Status.CLARIFY, PlanStatus.DENIED: Status.DENIED,
                PlanStatus.INVALID: Status.CLARIFY, PlanStatus.UNAVAILABLE: Status.UNAVAILABLE}


class UnifiedIntelligence:
    def __init__(self, entries, *, provider, fresh: FreshQueryService | None = None,
                 chroma=None, embeddings=None, graph=None, ranking=Ranking.ADAPTIVE):
        self.entries = tuple(entries)
        if not 1 <= len(self.entries) <= 8 or len({item.option.key for item in self.entries}) != len(self.entries):
            raise ValueError("Expected a bounded, uniquely keyed trusted catalog")
        self.provider, self.fresh = provider, fresh
        self.chroma, self.embeddings, self.graph = chroma, embeddings, graph
        if not isinstance(ranking, Ranking):
            raise ValueError("Trusted retrieval ranking required")
        self.ranking = ranking

    def prepare_exact(self, db, credentials, request: FreshRequest) -> PendingFresh:
        """Direct typed fresh path remains usable independently of model discovery."""
        if self.fresh is None:
            return PendingFresh(FreshStatus.UNAVAILABLE)
        return self.fresh.prepare(db, credentials, request)

    def run(self, db, credentials, question, request_id, *, cancel=None, wall_ms=30000):
        started = perf_counter_ns()
        cancel = cancel or Cancellation()

        def finish(status, family=None, **values):
            return Answer(status, family, elapsed_ns=perf_counter_ns() - started, **values)

        if type(wall_ms) is not int or not 1 <= wall_ms <= 30000:
            return finish(Status.BUDGET)
        deadline = monotonic() + wall_ms / 1000
        try:
            validate_identifier(request_id)
            if len(request_id) > 64:
                raise ValueError
        except (TypeError, ValueError):
            return finish(Status.CLARIFY)
        principal = FreshQueryService._principal(db, credentials)
        if principal is None:
            return finish(Status.DENIED)
        if cancel.cancelled:
            return finish(Status.CANCELLED)

        def authenticated():
            return FreshQueryService._principal(db, credentials) == principal

        options = tuple(entry.option for entry in self.entries)
        match = match_intent(question, options, admitted=authenticated)
        if match.status is not PlanStatus.ACCEPTED:
            return finish(_PLAN_STATUS[match.status])
        entry = next(item for item in self.entries if item.option.key == match.key)
        family = entry.family
        if family not in RANKED_ROUTES and family not in {Family.EXACT, Family.HISTORICAL}:
            return finish(Status.UNSUPPORTED, family)
        authority = None
        if entry.exact is not None:
            if self.fresh is None or self.fresh.fixture.catalog.tenant != principal.tenant:
                return finish(Status.UNAVAILABLE, family)
            admitted = authenticated
        else:
            binding = entry.ranked
            try:
                authority = ProjectionAuthority(db, credentials, binding.authorization, binding.scope)
            except ValueError:
                return finish(Status.DENIED, family)
            routes = RANKED_ROUTES[family]
            if ((Route.VECTOR in routes and (self.chroma is None or self.embeddings is None
                                             or not compatible_index(self.chroma, self.embeddings)))
                    or (Route.GRAPH in routes and self.graph is None)):
                return finish(Status.UNAVAILABLE, family)

            def admitted():
                return authority.allows(binding.authorization, frozenset(binding.scope.resources))

            if not self._supported(binding, routes):
                return finish(Status.UNSUPPORTED, family)
        remaining = int((deadline - monotonic()) * 1000)
        if self.provider is None or remaining < 1:
            return finish(Status.UNAVAILABLE if self.provider is None else Status.BUDGET, family)
        # Only the unique, already admitted catalog entry reaches the language model.
        selection = select_intent(question, (entry.option,), self.provider,
                                  Control(Budget(input_tokens=1800, output_tokens=32, timeout_ms=remaining,
                                                 idle_ms=min(15000, remaining)), cancel), admitted=admitted,
                                  keep_alive="5m" if entry.ranked and Route.VECTOR in routes else "0")
        usage = selection.usage
        if cancel.cancelled:
            return finish(Status.CANCELLED, family, classification_usage=usage)
        if selection.status is not PlanStatus.ACCEPTED:
            return finish(_PLAN_STATUS[selection.status], family, classification_usage=usage)
        remaining = int((deadline - monotonic()) * 1000)
        if remaining < 1:
            return finish(Status.BUDGET, family, classification_usage=usage)
        if entry.exact is not None:
            if remaining < 3000:
                return finish(Status.BUDGET, family, classification_usage=usage)
            bound = entry.exact
            exact_start, exact_cpu = perf_counter_ns(), process_time_ns()
            pending = self.prepare_exact(db, credentials, FreshRequest(request_id, bound.option.target, bound.point, bound.mapping))
            measured = RetrievalMeasurement(Route.FRESH, perf_counter_ns() - exact_start, process_time_ns() - exact_cpu,
                                            None, None, RetrievalStatus.EXACT if pending.release_id else RetrievalStatus.UNAVAILABLE)
            if cancel.cancelled or monotonic() >= deadline:
                return finish(Status.CANCELLED if cancel.cancelled else Status.BUDGET, family,
                              classification_usage=usage, retrieval=(measured,))
            return finish(_FRESH_STATUS.get(pending.status, Status.UNAVAILABLE), family, exact=pending,
                          classification_usage=usage, retrieval=(measured,))
        return self._ranked(entry, authority, question, request_id, cancel, remaining, deadline, finish, usage)

    @staticmethod
    def _supported(binding, routes):
        modalities = frozenset(MODALITIES[route] for route in routes)
        needs = frozenset(req.need for req in binding.requirements)
        return (0 < len(needs) == len(binding.requirements) <= 8 and frozenset(n.modality for n in needs) == modalities
                and all(req.required and req.point is None and req.interval is None
                        and req.kinds == frozenset({Kind.TEXT if req.need.modality is Modality.TEXT else Kind.DIAGRAM})
                        for req in binding.requirements)
                and 0 < len(binding.claims) <= 8 and all(claim.needs and claim.needs <= needs for claim in binding.claims)
                and len(binding.documents) <= 10 and len(binding.relationships) <= 6
                and all(item.kind is Kind.TEXT and item.trust in {Trust.NATIVE, Trust.REVIEWED}
                        for item in binding.documents)
                and bool(binding.documents) == (Route.VECTOR in routes)
                and bool(binding.relationships) == (Route.GRAPH in routes))

    def _ranked(self, entry, authority, question, request_id, cancel, remaining, deadline, finish, classification_usage):
        binding, family = entry.ranked, entry.family
        routes = RANKED_ROUTES[family]
        resources = frozenset(binding.scope.resources)
        needs = frozenset(req.need for req in binding.requirements)
        try:
            artifacts = binding.artifacts()
            if (len({item.base.evidence_id for item in artifacts}) != len(artifacts)
                    or any(item.base.authorization != binding.authorization or item.base.need not in needs
                           or item.base.point is not None or item.base.dependencies
                           or item.source_instance != binding.scope.identity.source_instance
                           or any(source.resource_id not in resources or source.source_id != source.resource_id
                                  or source.version != binding.scope.projection for source in item.sources)
                           for item in artifacts)):
                return finish(Status.DENIED, family, classification_usage=classification_usage)
        except (ValueError, TypeError):
            return finish(Status.DENIED, family, classification_usage=classification_usage)
        query = Query(request_id, question, INTENTS[family], AnswerKind.EVIDENCE, binding.authorization, resources,
                      routes, RetrievalBudget(Cost(1200, 1400), len(routes), len(routes)), needs=needs)
        model_backed = Route.VECTOR in routes
        lease = Usage(cpu_ms=1200, retrievals=len(routes), inferences=int(model_backed),
                      input_tokens=512 if model_backed else 0, evidence_items=20, evidence_bytes=16000)
        measurements = []
        lane = self._lane(query, binding, authority, artifacts, lease, measurements)
        rights = frozenset({"read", "verify", "model"} if model_backed else {"read", "verify"})
        total = lease + VERIFY_LEASE
        task = Task(request_id, "unified-adaptive", binding.authorization, resources, rights, rights,
                    frozenset(need.modality for need in needs), Limits(total, remaining, plans=1, steps=2, calls=2, retries=0),
                    question=question)

        def policy(context, keys, facts):
            return not facts and authority.allows(context, keys)

        ports = Ports(policy, lambda context: context.policy_epoch if policy(context, frozenset(), frozenset()) else None,
                      authority.fence)
        inputs = Question(Request(query, binding.requirements, binding.claims), (lane,), VERIFY_LEASE)
        result = run_bound_question(task, inputs, ports, cancel=cancel).result
        spent = Usage()
        for event in result.trace:
            if event.charged is not None:
                spent += event.charged
        common = {"classification_usage": classification_usage, "retrieval": tuple(measurements), "workflow_usage": spent,
                  "workflow_estimated": any(event.estimated for event in result.trace)}
        if (result.failure is not None or not isinstance(result.value, Response)
                or result.value.status is not ReasoningStatus.SUPPORTED):
            return finish(_FAILURE_STATUS.get(result.failure, Status.UNAVAILABLE), family, **common)
        if not authority.fence(task):
            return finish(Status.DENIED, family, **common)
        by_key = {item.key: item for item in artifacts}
        references = []
        cited = {}
        for finding in result.value.findings:
            for citation in (*finding.support, *finding.contradictions):
                item = by_key.get(citation.evidence_key)
                if item is None or citation.source != item.base.source:
                    return finish(Status.UNAVAILABLE, family, **common)
                cited[item.key] = item
                references.append(EvidenceReference(item.base.evidence_id, citation.source, item.lineage,
                                                    item.source_instance, citation.locator, item.base.strategy_id,
                                                    item.kind, binding.authorization, finding.state, item.extraction_method,
                                                    citation.point, item.derivative, item.base.dependencies, item.trust,
                                                    item.time_basis))
        if model_backed:
            # The frozen R8 verification tool has a 1.5 s window. Keep that
            # contract and reserve the actual local draft separately, after R5 verification.
            failure, draft_usage = self._review_verified(task, ports, tuple(cited.values()), cancel, deadline)
            common["draft_usage"] = draft_usage
            if failure is not None:
                return finish(_FAILURE_STATUS.get(failure, Status.UNAVAILABLE), family, **common)
        if cancel.cancelled or monotonic() >= deadline:
            return finish(Status.CANCELLED if cancel.cancelled else Status.BUDGET, family, **common)
        if not authority.fence(task):
            return finish(Status.DENIED, family, **common)
        return finish(Status.SUPPORTED, family, verified=result.value, evidence=tuple(references), **common)

    def _review_verified(self, task, ports, artifacts, cancel, deadline):
        if not any(isinstance(item.payload, str) for item in artifacts):
            return Failure.INSUFFICIENT, Usage()
        if "model" not in task.permissions or "model" not in task.capabilities:
            return Failure.DENIED, Usage()
        deadline = min(deadline, monotonic() + 8)

        def remaining_ms():
            return max(0, int((deadline - monotonic()) * 1000))

        def checkpoint():
            if cancel.cancelled:
                raise Stop(Failure.CANCELLED)
            if remaining_ms() <= 0:
                raise Stop(Failure.TIMEOUT)

        def authorize(resources, facts):
            checkpoint()
            if (not resources <= task.scope or ports.epoch(task.authority) != task.authority.policy_epoch
                    or ports.policy(task.authority, resources, facts) is not True):
                raise Stop(Failure.DENIED)

        context = ToolContext(task, checkpoint, authorize, DRAFT_LEASE, remaining_ms, cancel, artifacts)
        try:
            checkpoint()
            draft = DraftReview(self.provider, self.provider.profile.model, DRAFT_LEASE, output_tokens=64, repairs=0)
            result = review_draft(context, draft, ports.check)
            charged = context.nested + (result.used if result.used is not None else DRAFT_LEASE)
            if not charged.fits(DRAFT_LEASE):
                return Failure.BUDGET, DRAFT_LEASE
            if result.failure is not None:
                return result.failure, charged
            checkpoint()
            ports.check(task)
            return None, charged
        except Stop as error:
            return error.failure, DRAFT_LEASE
        except Exception:
            return Failure.UNAVAILABLE, DRAFT_LEASE

    def _lane(self, query, binding, authority, artifacts, lease, measurements):
        catalog = {item.base.evidence_id: item for item in artifacts}
        graph_artifacts = {item.base.source.resource_id: item for item in artifacts if item.kind is Kind.DIAGRAM}

        def factory(context):
            def retrieve(route, request, targets, attempt):
                start, cpu_start = perf_counter_ns(), process_time_ns()
                usage = None
                selected, count = [], 0
                failure = None
                try:
                    attempt.checkpoint()
                    current = authority.current_user()
                    time_left = min(attempt.allocation.elapsed_ms, int((attempt.deadline - monotonic()) * 1000))
                    if time_left <= 0:
                        raise Stop(Failure.BUDGET)
                    if route is Route.VECTOR:
                        remaining_tokens = lease.input_tokens - context.nested.input_tokens
                        hits, usage = scoped_candidates(self.chroma, self.embeddings, request.question, authority.db,
                                                       current, binding.scope, Control(Budget(input_tokens=remaining_tokens,
                                                       output_bytes=32000, max_calls=1, timeout_ms=time_left), context.cancel))
                        context.charge_nested(debit_model(usage, Usage(inferences=1, input_tokens=remaining_tokens)))
                        count = len(hits)
                        for hit in hits:
                            item = catalog.get(hit["document_id"])
                            if item is not None and item.base.need in targets:
                                if not matches_vector_artifact(item, hit):
                                    raise ValueError("Projection artifact binding mismatch")
                                selected.append(item)
                    else:
                        keys = tuple(key for key, item in graph_artifacts.items() if item.base.need in targets)
                        rows = self.graph.get_github_evidence(binding.scope, keys, timeout=time_left / 1000)
                        count = len(rows)
                        seen = set()
                        for row in rows:
                            key = row["relationship_id"]
                            item = graph_artifacts.get(key)
                            if (key in seen or key not in keys or item is None
                                    or row["projection_id"] != binding.scope.projection
                                    or row["source_instance"] != binding.scope.identity.source_instance
                                    or row["relationship"] != "BELONGS_TO"
                                    or row["source_kind"] != "commit" or row["target_kind"] != "repository"
                                    or (row["source_id"], row["target_id"]) != tuple(root.resource_id for root in item.roots)):
                                raise ValueError("Graph witness binding mismatch")
                            seen.add(key)
                            selected.append(item)
                    attempt.checkpoint()
                    for item in selected:
                        context.authorize(frozenset(source.resource_id for source in item.sources), item.base.dependencies)
                    if not authority.fence(context.task):
                        failure = RetrievalStatus.DENIED
                except Stop as error:
                    failure = {Failure.DENIED: RetrievalStatus.DENIED, Failure.POLICY_UNAVAILABLE: RetrievalStatus.AUTH_UNAVAILABLE,
                               Failure.CANCELLED: RetrievalStatus.CANCELLED, Failure.BUDGET: RetrievalStatus.BUDGET,
                               Failure.TIMEOUT: RetrievalStatus.BUDGET}.get(error.failure, RetrievalStatus.UNAVAILABLE)
                except ProjectionUnavailable:
                    failure = RetrievalStatus.UNAVAILABLE
                except ValueError:
                    # An invalid native binding or ambiguous authority cannot be retried on another route.
                    failure = RetrievalStatus.DENIED
                except Exception:
                    failure = RetrievalStatus.UNAVAILABLE
                elapsed, cpu = perf_counter_ns() - start, process_time_ns() - cpu_start
                status = failure or (RetrievalStatus.SUFFICIENT if selected else RetrievalStatus.MISSING)
                measurements.append(RetrievalMeasurement(route, elapsed, cpu, count, len(selected) if not failure else 0, status, usage))
                if failure:
                    return Batch(failure=failure)
                return Batch(tuple(item.base for item in selected), used=Cost(ceil(cpu / 1e6), ceil(elapsed / 1e6)))

            strategies = tuple(ScriptedStrategy(Capability("qualified-projection" if route is Route.VECTOR else "canonical-graph",
                                                          route, frozenset({query.intent}), frozenset({MODALITIES[route]})),
                                                ESTIMATES[route] if self.ranking is Ranking.ADAPTIVE else
                                                replace(ESTIMATES[route], utility=1000 if route is Route.VECTOR else 0),
                                                lambda request, targets, attempt, route=route:
                                                retrieve(route, request, targets, attempt)) for route in query.capabilities)
            prices = Cost(1, 1) if self.ranking is Ranking.ADAPTIVE else Cost()
            return Planner(Registry(strategies), lambda context, keys, facts: not facts and authority.allows(context, keys), prices=prices)

        return GrantBoundLane(query=query, lease=lease, artifacts=artifacts, required_ids=frozenset(),
                              model_backed=Route.VECTOR in query.capabilities, source_fence=authority.fence,
                              _planner_factory=factory)
