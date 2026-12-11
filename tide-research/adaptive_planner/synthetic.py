"""In-memory strategies for synthetic replays. No service or model clients."""

from collections.abc import Callable
from dataclasses import dataclass

from tide.evaluator import evaluate
from tide.issue_snapshot import IssueSnapshot
from tide.model import AuthorizationContext, EvaluationFailure, FactReference, Snapshot

from .contracts import Attempt, Batch, Capability, Cost, Estimate, Intent, Need, Query, Reasoning, Route, Status


@dataclass(frozen=True, slots=True)
class FixturePolicy:
    context: AuthorizationContext
    resources: frozenset[str]
    facts: frozenset[FactReference] = frozenset()

    def __call__(
        self, context: AuthorizationContext, resources: frozenset[str], facts: frozenset[FactReference],
    ) -> bool:
        return context == self.context and resources <= self.resources and facts <= self.facts


@dataclass(frozen=True, slots=True)
class ScriptedStrategy:
    capability: Capability
    forecast: Estimate | Callable[[Query], Estimate]
    script: Callable[[Query, frozenset[Need], Attempt], Batch]

    def estimate(self, query: Query) -> Estimate:
        return self.forecast(query) if callable(self.forecast) else self.forecast

    def execute(self, query: Query, targets: frozenset[Need], attempt: Attempt) -> Batch:
        attempt.checkpoint()
        return self.script(query, targets, attempt)


@dataclass(frozen=True, slots=True)
class FreshFixture:
    """Pass a certified synthetic view through the unmodified exact evaluator."""

    reader: Callable[[Query], Snapshot | IssueSnapshot]
    allocation: Cost
    capability: Capability = Capability(
        Route.FRESH.value, Route.FRESH, frozenset(Intent), reasoning=frozenset(Reasoning), historical=True,
    )

    def estimate(self, query: Query) -> Estimate:
        return Estimate(self.allocation, 1000)

    def execute(self, query: Query, targets: frozenset[Need], attempt: Attempt) -> Batch:
        attempt.checkpoint()
        binding = query.exact
        snapshot = self.reader(query)

        def can_read(context: AuthorizationContext, resource: str) -> bool:
            attempt.checkpoint()
            return context == query.authorization and attempt.can_read(resource)

        result = evaluate(
            binding.query, snapshot, query.authorization, can_read, requested_point=query.point,
            requested_mapping=binding.mapping, requested_snapshot_id=binding.snapshot_id,
        )
        attempt.checkpoint()
        if isinstance(result, EvaluationFailure):
            status = Status.MISSING if result.status == "insufficient_data" else Status.UNAVAILABLE
            return Batch(failure=status)
        return Batch(exact=result)
