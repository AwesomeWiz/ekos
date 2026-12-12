"""One bounded reasoning request with fail-closed policy and typed findings."""

from dataclasses import dataclass, replace

from adaptive_planner.contracts import AnswerKind, Outcome, Policy, Status as RetrievalStatus
from model_runtime.contracts import Cancellation, Control, FailureCode, ImageInput, InferenceError, Operation
from model_runtime.registry import Demand, Hardware, Registry
from tide.evaluator import ExactResult
from tide.issue_evaluator import IssueCountResult, IssueListResult, IssueResolverResult
from tide.issue_model import CountOpenHighPriorityQuery, EntityId, IssueResolversQuery, OpenHighPriorityQuery
from tide.model import ServiceOwnersQuery, TimeBasis

from .contracts import (
    MODALITY, Artifact, Assessor, Calculate, ChartLocation, Citation, ClaimState, Compare, Field, Finding, Judgment,
    Link, Media, Path, Quantity, Relation, Request, Response, Stance, Status, Trust,
)
from .fusion import Mode, check_locator, fuse, normalize, valid_scalar
from .structured import Computed, Unverifiable, calculate, diagram_path

_SUPPORTED = {ClaimState.DIRECT, ClaimState.DERIVED}
_EXACT = {
    ServiceOwnersQuery: ExactResult, OpenHighPriorityQuery: IssueListResult,
    CountOpenHighPriorityQuery: IssueCountResult, IssueResolversQuery: IssueResolverResult,
}


class _Stop(Exception):
    def __init__(self, status: Status):
        self.status = status


def _authorize(policy: Policy, request: Request, resources: frozenset, facts: frozenset) -> bool:
    query = request.query
    if not resources <= query.scope or any(fact.tenant != query.authorization.principal.tenant for fact in facts):
        return False
    try:
        allowed = policy(query.authorization, resources, facts)
    except Exception:
        raise _Stop(Status.AUTH_UNAVAILABLE) from None
    if type(allowed) is not bool:
        raise _Stop(Status.AUTH_UNAVAILABLE)
    return allowed


def _compatible(request: Request, item: Artifact, requirements: dict) -> bool:
    entry = requirements.get(item.base.need)
    if (entry is None or item.kind not in entry.kinds or item.base.authorization != request.query.authorization
            or not item.base.strategy_id):
        return False
    point = entry.point if entry.point is not None else request.query.point
    if item.base.point != point or (point is not None and item.time_basis is not TimeBasis.EFFECTIVE):
        return False
    interval = entry.interval
    if interval is not None:
        locator = item.locator
        return (isinstance(locator, Media) and locator.start_ms <= interval.start_ms
                and locator.end_ms >= interval.end_ms
                and (interval.keyframe_ms is None or locator.keyframe_ms == interval.keyframe_ms))
    return True


def _accept(request, items, requirements, policy, control):
    accepted = {}
    for item in items:
        control.remaining()
        try:
            compatible = _compatible(request, item, requirements)
            if not compatible or not _authorize(
                policy, request, frozenset(source.resource_id for source in item.sources), item.base.dependencies,
            ):
                continue
            normalize(item)
        except (Unverifiable, InferenceError, AttributeError, TypeError, ValueError, KeyError):
            continue
        prior = accepted.setdefault(item.key, item)
        if prior != item:
            raise _Stop(Status.CONFLICT)
    return tuple(accepted.values())


def _cite(item, locator=None):
    source = item.base.source
    # Rendered chart cells can only cite the declared original chart element.
    location = item.locator if locator is None or isinstance(item.locator, ChartLocation) else locator
    return Citation(item.key, source, location, item.base.point)


def _refs(items):
    return (frozenset(source.resource_id for item in items for source in item.sources),
            frozenset(fact for item in items for fact in item.base.dependencies))


def _same(left, right):
    return type(left) is type(right) and left == right


def _values(values):
    distinct = []
    for value in values:
        if not any(_same(value, seen) for seen in distinct):
            distinct.append(value)
    return distinct


@dataclass
class _Meter:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0


class Engine:
    def __init__(
        self, policy: Policy, *, assessor: Assessor | None = None,
        registry: Registry | None = None, hardware: Hardware | None = None,
    ):
        self.policy = policy
        self.assessor = assessor
        self.registry = registry
        self.hardware = hardware

    def _exact(self, request: Request, retrieval: Outcome | None) -> Response:
        query = request.query
        binding = query.exact
        if retrieval is None or binding is None or retrieval.status is not RetrievalStatus.EXACT:
            status = {
                RetrievalStatus.DENIED: Status.DENIED, RetrievalStatus.AUTH_UNAVAILABLE: Status.AUTH_UNAVAILABLE,
                RetrievalStatus.BUDGET: Status.BUDGET, RetrievalStatus.UNAVAILABLE: Status.UNAVAILABLE,
                RetrievalStatus.UNSUPPORTED: Status.UNSUPPORTED,
            }.get(retrieval.status if retrieval else None, Status.INSUFFICIENT)
            return Response(status, query.authorization, query.point)
        exact = retrieval.exact
        if (exact is None or type(exact) is not _EXACT.get(type(binding.query))
                or (query.answer is AnswerKind.COUNT) != isinstance(exact, IssueCountResult)
                or exact.query != binding.query or exact.point != query.point or exact.authorization != query.authorization
                or exact.snapshot_id != binding.snapshot_id or getattr(exact, "mapping", None) != binding.mapping):
            raise _Stop(Status.INSUFFICIENT)
        rows = exact.evidence if isinstance(exact, IssueCountResult) else exact.rows
        atoms = (atom for row in rows for witness in row.witnesses
                 for atom in (witness if isinstance(exact, IssueResolverResult) else (witness,)))
        sources, facts = set(), set()
        for atom in atoms:
            facts.add(atom.fact)
            sources.update(source.resource_id for source in (atom.source, *atom.additional_sources))
        if not _authorize(self.policy, request, query.scope | frozenset(sources), frozenset(facts)):
            raise _Stop(Status.DENIED)
        return Response(Status.EXACT, query.authorization, query.point, exact=exact)

    def _assess(self, request, claim, item, control, meter):
        operations = {Operation.CHAT, Operation.STRUCTURED}
        if isinstance(item.payload, ImageInput):
            operations.add(Operation.VISION)
        assessor = self.assessor
        if assessor is None:
            return None, "interpretation_unavailable"
        fixture = assessor.fixture is True
        if not fixture and (self.registry is None or self.hardware is None):
            return None, "interpretation_unavailable"
        limits = control.budget
        input_left = limits.input_tokens - meter.input_tokens
        output_left = limits.output_tokens - meter.output_tokens
        if meter.calls >= min(limits.max_calls, request.query.budget.max_invocations, request.query.budget.limit.inferences):
            return None, "inference_budget"
        if input_left <= 0 or output_left <= 0:
            return None, "inference_budget"
        left = min(input_left + output_left, request.query.budget.limit.tokens - meter.input_tokens - meter.output_tokens)
        if left <= 1:
            return None, "inference_budget"
        output_left = min(output_left, left - 1)
        input_left = min(input_left, left - output_left)
        if input_left <= 0 or output_left <= 0:
            return None, "inference_budget"
        if not fixture:
            # This checks the selected model specifically, not merely any verifier in the registry.
            choice = self.registry.select(
                Demand(frozenset(operations), input_left + output_left, int(Operation.VISION in operations)), self.hardware,
            ).choice
            if choice is None or choice.model != getattr(assessor, "model", None):
                return None, "interpretation_unavailable"
        if not _authorize(self.policy, request, *_refs((item,))):
            raise _Stop(Status.DENIED)
        duration = max(1, int(control.remaining() * 1000))
        attempt = replace(limits, max_calls=1, input_tokens=input_left, output_tokens=output_left, timeout_ms=duration)
        meter.calls += 1
        try:
            judgment = assessor.assess(request.query, claim, item, Control(attempt, control.cancel, control.clock))
            control.remaining()
        except InferenceError:
            meter.input_tokens += input_left
            meter.output_tokens += output_left
            raise
        except Exception:
            judgment = None
        if (not isinstance(judgment, Judgment) or judgment.evidence_key != item.key
                or not isinstance(judgment.stance, Stance)
                or type(judgment.input_tokens) is not int or judgment.input_tokens < 0
                or type(judgment.output_tokens) is not int or judgment.output_tokens < 0
                or (judgment.stance is not Stance.UNKNOWN and not valid_scalar(judgment.value))):
            meter.input_tokens += input_left
            meter.output_tokens += output_left
            return None, "invalid_provider_output"
        if judgment.input_tokens > input_left or judgment.output_tokens > output_left:
            meter.input_tokens += input_left
            meter.output_tokens += output_left
            return None, "inference_budget"
        meter.input_tokens += judgment.input_tokens
        meter.output_tokens += judgment.output_tokens
        if not fixture:
            return None, "model_judgment_provisional"
        return judgment, "fixture_assessment"

    def _observation(self, request, claim, selected, relevant, groups, control, meter) -> Finding:
        labels = []
        seen = []
        offered = {item.key for item in selected}
        for item in relevant:
            control.remaining()
            assertions = [obs.value for obs in item.observations if obs.field == claim.proposition]
            if assertions and item.trust is not Trust.PROVISIONAL:
                seen.extend((value, item, "typed_observation") for value in assertions)
            elif item.key in offered and (item.trust is Trust.PROVISIONAL or isinstance(item.payload, ImageInput)):
                assessment, label = self._assess(request, claim, item, control, meter)
                labels.append(label)
                if assessment is not None and assessment.stance is not Stance.UNKNOWN:
                    if claim.value is not None and (
                        _same(assessment.value, claim.value) != (assessment.stance is Stance.SUPPORTS)
                    ):
                        labels.append("invalid_provider_output")
                        continue
                    # An unbound claim has no proposition value to contradict.
                    if claim.value is None and assessment.stance is Stance.CONTRADICTS:
                        continue
                    seen.append((assessment.value, item, label))
        evidence_times = {item.base.point for _, item, _ in seen}
        if len(evidence_times) > 1:
            return Finding(claim.claim_id, ClaimState.UNVERIFIABLE, "observation", limitations=("incompatible_snapshots",))
        values = _values(value for value, _, _ in seen)
        opposed = [(value, item) for value, item, _ in seen if claim.value is not None and not _same(value, claim.value)]
        if opposed or (claim.value is None and len(values) > 1):
            conflicting = [item for _, item in opposed] if opposed else [item for _, item, _ in seen]
            return Finding(claim.claim_id, ClaimState.CONTRADICTED, "observation",
                           contradictions=tuple(dict.fromkeys(_cite(item) for item in conflicting)))
        usable = [(value, item, method) for value, item, method in seen if item.key in offered]
        if not usable:
            uncertainty = tuple(sorted(set(labels) - {"fixture_assessment"}))
            return Finding(claim.claim_id, ClaimState.UNVERIFIABLE if uncertainty else ClaimState.UNSUPPORTED,
                           "observation", limitations=uncertainty)
        covers = {item.base.need for _, item, _ in usable}
        independent = {groups[item.key] for _, item, _ in usable if groups[item.key] is not None}
        enough = claim.needs <= covers and (claim.min_independent == 1 or len(independent) >= claim.min_independent)
        fixture = any(method == "fixture_assessment" for _, _, method in usable)
        if not enough:
            reasons = sorted({"unmet_coverage_or_independence", *labels} - {"fixture_assessment"})
            return Finding(claim.claim_id, ClaimState.PARTIAL, "fixture_assessment" if fixture else "typed_observation",
                           limitations=tuple(reasons))
        return Finding(claim.claim_id, ClaimState.DIRECT, "fixture_assessment" if fixture else "typed_observation",
                       usable[0][0], tuple(dict.fromkeys(_cite(item) for _, item, _ in usable)))

    def _derive(self, claim, selected, relevant, groups, control) -> Finding:
        proposition = claim.proposition
        computed = None
        if isinstance(proposition, Calculate):
            computations = []
            for item in relevant:
                control.remaining()
                if item.trust is not Trust.PROVISIONAL:
                    computations.append((item, calculate(item, proposition)))
            if not computations:
                raise Unverifiable("uncertified_table")
            distinct = _values(result.value for _, result in computations)
            if len(distinct) > 1:
                return Finding(claim.claim_id, ClaimState.CONTRADICTED, "table",
                               contradictions=tuple(_cite(item) for item, _ in computations))
            offered_keys = {item.key for item in selected}
            projected = [result for item, result in computations if item.key in offered_keys]
            if projected:
                computed = replace(projected[0], locations=tuple(pair for result in projected for pair in result.locations))
            method = "table"
        elif isinstance(proposition, Path):
            computed = diagram_path(selected, proposition)
            method = "directed_diagram"
        else:
            if not isinstance(proposition, Compare):
                raise Unverifiable("invalid_proposition")
            method = "snapshot_comparison"
            positions = []
            for need in (proposition.left, proposition.right):
                known = [(obs.value, item) for item in relevant if item.base.need == need and item.trust is not Trust.PROVISIONAL
                         for obs in item.observations if obs.field == proposition.field]
                distinct = _values(value for value, _ in known)
                if len(distinct) > 1:
                    return Finding(claim.claim_id, ClaimState.CONTRADICTED, method,
                                   contradictions=tuple(dict.fromkeys(_cite(item) for _, item in known)))
                candidates = [(value, item) for value, item in known if item in selected]
                if not candidates:
                    raise Unverifiable("missing_comparison_operand")
                positions.append(candidates)
            left, right = (part[0][0] for part in positions)
            if not (isinstance(left, Quantity) and isinstance(right, Quantity) and left.unit == right.unit):
                raise Unverifiable("incompatible_units")
            computed = Computed(Quantity(right.value - left.value, left.unit), tuple(
                (item, item.locator) for part in positions for _, item in part
            ))
        if computed is None:
            return Finding(claim.claim_id, ClaimState.UNSUPPORTED, method)
        sources = {item.key: item for item, _ in computed.locations}
        if not claim.needs <= {item.base.need for item in sources.values()} or (
            claim.min_independent > 1 and len({groups[key] for key in sources if groups[key] is not None}) < claim.min_independent
        ):
            return Finding(claim.claim_id, ClaimState.PARTIAL, method, limitations=("unmet_coverage_or_independence",))
        citations = tuple(dict.fromkeys(_cite(item, location) for item, location in computed.locations))
        if claim.value is not None and not _same(computed.value, claim.value):
            return Finding(claim.claim_id, ClaimState.CONTRADICTED, method, contradictions=citations)
        return Finding(claim.claim_id, ClaimState.DERIVED, method, computed.value, citations)

    @staticmethod
    def _validate(request, items):
        if (len(items) > 64 or len(request.claims) > 24 or len(request.requirements) > 24
                or not 0 <= request.max_items <= 64 or not 0 <= request.max_context_bytes <= 4_000_000):
            raise _Stop(Status.BUDGET)
        requirements = {entry.need: entry for entry in request.requirements}
        if (len(requirements) != len(request.requirements) or set(requirements) != request.query.needs
                or len({claim.claim_id for claim in request.claims}) != len(request.claims)
                or not request.claims or not {entry.need for entry in request.requirements if entry.required}
                <= set().union(*(claim.needs for claim in request.claims))):
            raise _Stop(Status.UNSUPPORTED)
        tenant = request.query.authorization.principal.tenant
        for claim in request.claims:
            proposition = claim.proposition
            key = proposition.field if isinstance(proposition, Compare) else proposition
            if (not claim.claim_id or not claim.needs or not claim.needs <= set(requirements)
                    or not 1 <= claim.min_independent <= 16 or (claim.value is not None and not valid_scalar(claim.value))
                    or (isinstance(key, Field) and isinstance(key.subject, EntityId) and key.subject.tenant != tenant)
                    or (isinstance(proposition, Compare) and
                        (proposition.left == proposition.right or claim.needs != {proposition.left, proposition.right}))
                    or (isinstance(proposition, Path) and
                        (proposition.start.tenant != tenant or (proposition.end is not None and proposition.end.tenant != tenant)))):
                raise _Stop(Status.UNSUPPORTED)
        for entry in request.requirements:
            if not entry.kinds or any(MODALITY[kind] is not entry.need.modality for kind in entry.kinds):
                raise _Stop(Status.UNSUPPORTED)
            if entry.interval is not None:
                check_locator(entry.interval)
        return requirements

    def run(
        self, request: Request, items: tuple[Artifact, ...] = (), *, retrieval: Outcome | None = None,
        mode: Mode = Mode.FULL, semantic_ranks: dict[tuple, int] | None = None, cancel: Cancellation | None = None,
    ) -> Response:
        query = request.query
        control = Control(request.inference, cancel)
        meter = _Meter()
        try:
            control.remaining()
            if not _authorize(self.policy, request, query.scope, frozenset()):
                raise _Stop(Status.DENIED)
            if query.requires_exact:
                exact = self._exact(request, retrieval)
                control.remaining()
                return exact
            if retrieval is not None:
                if retrieval.status in {RetrievalStatus.DENIED, RetrievalStatus.AUTH_UNAVAILABLE}:
                    raise _Stop(Status.DENIED if retrieval.status is RetrievalStatus.DENIED else Status.AUTH_UNAVAILABLE)
                if retrieval.status is not RetrievalStatus.SUFFICIENT or any(item.base not in retrieval.evidence for item in items):
                    raise _Stop(Status.INSUFFICIENT)
            requirements = self._validate(request, items)
            accepted = _accept(request, items, requirements, self.policy, control)
            fusion = fuse(request, accepted, mode, semantic_ranks)
            findings = []
            for claim in request.claims:
                control.remaining()
                relevant = tuple(item for item in fusion.relevant if item.base.need in claim.needs)
                selected = tuple(item for item in fusion.selected if item.base.need in claim.needs)
                if fusion.conflicting_needs & claim.needs:
                    finding = Finding(claim.claim_id, ClaimState.CONTRADICTED, "source_revision",
                                      contradictions=tuple(_cite(item) for item in relevant),
                                      limitations=("incompatible_source_versions",))
                elif not selected:
                    finding = Finding(claim.claim_id, ClaimState.UNSUPPORTED, "relevance_and_coverage")
                else:
                    try:
                        if isinstance(claim.proposition, Field):
                            finding = self._observation(request, claim, selected, relevant, fusion.groups, control, meter)
                        else:
                            finding = self._derive(claim, selected, relevant, fusion.groups, control)
                    except (Unverifiable, ValueError) as error:
                        finding = Finding(claim.claim_id, ClaimState.UNVERIFIABLE, "structured",
                                          limitations=(str(error),) if isinstance(error, Unverifiable) else ("invalid_calculation",))
                findings.append(finding)
            control.remaining()
            # Selected context, comparison evidence, and graph provenance all require a fresh policy check.
            resources, facts = _refs(accepted)
            if not _authorize(self.policy, request, query.scope | resources, facts):
                raise _Stop(Status.DENIED)
            control.remaining()
            return _assemble(request, accepted, fusion, findings, meter)
        except _Stop as error:
            status = error.status
        except InferenceError as error:
            status = Status.BUDGET if error.code in {FailureCode.BUDGET, FailureCode.TIMEOUT, FailureCode.CANCELLED} else Status.UNAVAILABLE
        except (Unverifiable, AttributeError, KeyError, TypeError, ValueError):
            status = Status.UNSUPPORTED
        return Response(status, query.authorization, query.point,
                        inference_calls=meter.calls, input_tokens=meter.input_tokens, output_tokens=meter.output_tokens)


def _assemble(request, accepted, fusion, findings, meter):
    supported = [finding for finding in findings if finding.state in _SUPPORTED]
    unanswered = tuple(finding.claim_id for finding in findings if finding.state not in _SUPPORTED)
    limitations = {detail for finding in findings for detail in finding.limitations}
    if not unanswered:
        status = Status.SUPPORTED
    elif supported and request.partial_allowed:
        status = Status.PARTIAL
    elif any(finding.state is ClaimState.CONTRADICTED for finding in findings):
        status = Status.CONFLICT
    elif "inference_budget" in limitations or (
        not supported and any(reason in {"context_or_cost", "item_limit"} for _, reason in fusion.decisions)
    ):
        status = Status.BUDGET
    elif limitations & {"interpretation_unavailable", "invalid_provider_output", "model_judgment_provisional"}:
        status = Status.UNAVAILABLE
    else:
        status = Status.INSUFFICIENT
    ready = status in {Status.SUPPORTED, Status.PARTIAL}
    if not ready:
        findings = [replace(finding, value=None, support=()) if finding.state in _SUPPORTED else finding for finding in findings]
    graph = list(fusion.links)
    question = ("question", request.query.query_id)
    for requirement in request.requirements:
        graph.append(Link(Relation.COMPLEMENTS, ("need", requirement.need.name, requirement.need.modality.value), question))
    for item in accepted:
        graph.extend(Link(Relation.DERIVED_FROM, item.key, ("source", source.source_id, source.version, source.resource_id))
                     for source in item.lineage if item.derivative is not None)
    for claim, finding in zip(request.claims, findings, strict=True):
        node = ("claim", finding.claim_id)
        for need in sorted(claim.needs, key=lambda need: (need.name, need.modality)):
            graph.append(Link(Relation.COMPLEMENTS, node, ("need", need.name, need.modality.value)))
        graph.extend(Link(Relation.SUPPORTS, citation.evidence_key, node) for citation in finding.support)
        graph.extend(Link(Relation.CONTRADICTS, citation.evidence_key, node) for citation in finding.contradictions)
    rendered = []
    if ready:
        for finding in supported:
            value = finding.value
            rendered.append(f"{finding.claim_id} — {value.value} {value.unit}" if isinstance(value, Quantity)
                            else f"{finding.claim_id} — {value}")
    return Response(
        status, request.query.authorization, request.query.point, tuple(findings), unanswered,
        graph=tuple(dict.fromkeys(graph)), decisions=fusion.decisions, evidence_count=len(fusion.selected),
        duplicates=fusion.duplicates, inference_calls=meter.calls, input_tokens=meter.input_tokens,
        output_tokens=meter.output_tokens, answer="\n".join(rendered) if rendered else None,
    )
