"""Read-only adapters over existing R2 retrieval and R5 reasoning.

Bindings come from a trusted caller. The proposal supplies bounded selector keys.
"""

from dataclasses import replace
from collections.abc import Mapping

from adaptive_planner.contracts import Budget, Cost, Status
from adaptive_planner.planner import Planner
from multimodal_reasoning.contracts import Artifact, Request
from multimodal_reasoning.fusion import context_bytes
from multimodal_reasoning.pipeline import Engine

from .contracts import EvidenceBatch, Failure, ToolResult, Usage

_RETRIEVAL_FAILURE = {
    Status.DENIED: Failure.DENIED, Status.AUTH_UNAVAILABLE: Failure.POLICY_UNAVAILABLE,
    Status.BUDGET: Failure.BUDGET, Status.UNAVAILABLE: Failure.UNAVAILABLE, Status.FAILED: Failure.UNAVAILABLE,
    Status.CANCELLED: Failure.CANCELLED, Status.CONFLICT: Failure.CONFLICT,
}


class Retrieval:
    """Adapt registered planners and bound queries, including the fresh evaluator."""

    def __init__(self, bindings: Mapping):
        self.bindings = dict(bindings)

    def __call__(self, context, args):
        query, planner, artifacts = self.bindings[args["key"]]
        if not isinstance(planner, Planner) or query.authorization != context.task.authority:
            return ToolResult(failure=Failure.DENIED, used=Usage())
        if query.point != context.task.point:
            return ToolResult(failure=Failure.SNAPSHOT, used=Usage())
        context.authorize(query.scope)
        ceiling = context.allocation
        invocations = min(query.budget.max_invocations, ceiling.retrievals)
        if invocations <= 0:
            return ToolResult(failure=Failure.BUDGET, used=Usage())
        cost = query.budget.limit
        # These adapters expose fixture/fresh retrieval, so hidden model calls are disabled.
        tightened = Budget(Cost(min(cost.cpu_ms, ceiling.cpu_ms), min(cost.elapsed_ms, context.remaining_ms()), 0, 0),
                          query.budget.max_steps, invocations)
        context.checkpoint()
        outcome = planner.run(replace(query, budget=tightened), cancelled=lambda: (
            context.cancel.cancelled or context.remaining_ms() <= 0
        ))
        context.charge_nested(Usage(retrievals=max(1, len(outcome.events)), cpu_ms=outcome.reserved.cpu_ms))
        if outcome.status is Status.EXACT and query.requires_exact:
            return ToolResult(outcome, Usage())
        if outcome.status is Status.SUFFICIENT and not query.requires_exact:
            mapped = []
            for item in outcome.evidence:
                counterpart = artifacts.get(item.evidence_id)
                if not isinstance(counterpart, Artifact) or counterpart.base != item:
                    return ToolResult(failure=Failure.RESPONSE, used=Usage())
                mapped.append(counterpart)
            return ToolResult(EvidenceBatch(tuple(mapped)), Usage())
        return ToolResult(failure=_RETRIEVAL_FAILURE.get(outcome.status, Failure.INSUFFICIENT), used=Usage())


class Verify:
    def __init__(self, requests: Mapping, engine: Engine):
        self.requests = dict(requests)
        self.engine = engine

    def __call__(self, context, args):
        request = self.requests[args["key"]]
        if not isinstance(request, Request) or request.query.authorization != context.task.authority:
            return ToolResult(failure=Failure.DENIED, used=Usage())
        if request.query.point != context.task.point:
            return ToolResult(failure=Failure.SNAPSHOT, used=Usage())
        context.authorize(request.query.scope)
        # Reconcile any retained counterevidence, even if a proposal only names one batch.
        items = context.evidence
        footprint = sum(context_bytes(item) for item in items)
        if footprint > context.allocation.context_bytes:
            return ToolResult(failure=Failure.BUDGET, used=Usage())
        context.charge_nested(Usage(context_bytes=footprint))
        # Real assessors require a separate future adapter with a trustworthy usage meter.
        budget = replace(request.inference, max_calls=0, timeout_ms=max(1, context.remaining_ms()))
        result = self.engine.run(replace(request, inference=budget, max_context_bytes=min(
            request.max_context_bytes, context.allocation.context_bytes,
        )), items, cancel=context.cancel)
        return ToolResult(result, Usage())
