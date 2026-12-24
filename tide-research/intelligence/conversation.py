"""Controlled conversational turns over the existing planner and verifier.

The caller supplies a newly bound Request and currently authorized ports for
every turn. This module never accepts prior answers, model-selected authority,
or historical bindings synthesized from natural language.
"""
from dataclasses import dataclass, field

from adaptive_planner.contracts import Status as RetrievalStatus
from adaptive_planner.planner import Planner, Registry
from multimodal_reasoning.contracts import Citation, ClaimState, Field, Request, Response, Status
from multimodal_reasoning.pipeline import Engine


@dataclass(frozen=True, slots=True)
class Turn:
    response: Response = field(repr=False)
    answer: str | None = None
    # Internal citation objects preserve the complete existing lineage envelope.
    citations: tuple[Citation, ...] = field(default=(), repr=False)


def _withheld(request, status):
    return Turn(Response(status, request.query.authorization, request.query.point))


def execute_turn(request: Request, registry: Registry, read_artifacts, policy) -> Turn:
    """Read only planner-selected evidence, verify its binding and recheck authority.

    Ports must establish eligibility before ranking. This internal API is for
    controlled catalogs. It does not acquire or dispatch production exact results.
    """
    query = request.query
    if query.requires_exact or query.point is not None:
        return _withheld(request, Status.UNSUPPORTED)
    try:
        if policy(query.authorization, query.scope, frozenset()) is not True:
            return _withheld(request, Status.DENIED)
        outcome = Planner(registry, policy).run(query, collect_all=True)
        failures = {
            RetrievalStatus.DENIED: Status.DENIED,
            RetrievalStatus.AUTH_UNAVAILABLE: Status.AUTH_UNAVAILABLE,
            RetrievalStatus.CONFLICT: Status.CONFLICT,
            RetrievalStatus.BUDGET: Status.BUDGET,
            RetrievalStatus.UNSUPPORTED: Status.UNSUPPORTED,
            RetrievalStatus.UNAVAILABLE: Status.UNAVAILABLE,
            RetrievalStatus.FAILED: Status.UNAVAILABLE,
            RetrievalStatus.CANCELLED: Status.BUDGET,
        }
        if outcome.status is not RetrievalStatus.SUFFICIENT:
            return _withheld(request, failures.get(outcome.status, Status.INSUFFICIENT))
        ranked_resources = frozenset(item.source.resource_id for item in outcome.evidence)
        ranked_facts = frozenset(fact for item in outcome.evidence for fact in item.dependencies)
        if policy(query.authorization, query.scope | ranked_resources, ranked_facts) is not True:
            return _withheld(request, Status.DENIED)
        try:
            artifacts = tuple(read_artifacts(outcome.evidence))
            if len(artifacts) != len(outcome.evidence) or {a.base for a in artifacts} != set(outcome.evidence):
                return _withheld(request, Status.UNAVAILABLE)
        except (AttributeError, KeyError, OSError, TypeError, ValueError):
            return _withheld(request, Status.UNAVAILABLE)
        resources = frozenset(ref.resource_id for a in artifacts for ref in a.sources)
        facts = frozenset(f for a in artifacts for f in a.base.dependencies)
        if not resources <= query.scope or policy(query.authorization, query.scope | resources, facts) is not True:
            return _withheld(request, Status.DENIED)
        verified = Engine(policy).run(request, artifacts, retrieval=outcome)
        if policy(query.authorization, query.scope | resources, facts) is not True:
            return _withheld(request, Status.DENIED)
    except Exception:
        return _withheld(request, Status.AUTH_UNAVAILABLE)
    if verified.status not in {Status.SUPPORTED, Status.PARTIAL}:
        return Turn(verified)
    claims = {claim.claim_id: claim for claim in request.claims}
    citations = []
    sentences = []
    for finding in verified.findings:
        if finding.state not in {ClaimState.DIRECT, ClaimState.DERIVED}:
            continue
        proposition = claims[finding.claim_id].proposition
        if not isinstance(proposition, Field) or not isinstance(proposition.subject, str):
            # Other verified structured findings remain available to the caller.
            continue
        refs = []
        for citation in finding.support:
            if citation not in citations:
                citations.append(citation)
            refs.append(f"[S{citations.index(citation) + 1}]")
        if refs:
            sentences.append(f"The recorded {proposition.predicate.replace('_', ' ')} for "
                             f"{proposition.subject} is {finding.value}. {' '.join(refs)}")
    if verified.unanswered:
        sentences.append("Some requested information could not be verified.")
    return Turn(verified, "\n".join(sentences) or None, tuple(citations))
