"""Eligibility, ordered fallbacks and bounded evidence assembly."""

from collections.abc import Callable, Iterable
from math import isfinite
from time import monotonic
from types import MappingProxyType

from tide.evaluator import ExactResult
from tide.issue_evaluator import IssueCountResult, IssueListResult, IssueResolverResult
from tide.issue_model import CountOpenHighPriorityQuery, IssueResolversQuery, OpenHighPriorityQuery
from tide.model import FactReference, ServiceOwnersQuery, SourceReference

from .contracts import (
    AnswerKind, Attempt, Batch, Cost, Decision, Estimate, Evidence, ExactAnswer, Event, Intent, Need, Outcome, Plan,
    Policy, Query, Route, Status, Step, Strategy,
)

_RESULTS = {
    ServiceOwnersQuery: ExactResult,
    CountOpenHighPriorityQuery: IssueCountResult,
    OpenHighPriorityQuery: IssueListResult,
    IssueResolversQuery: IssueResolverResult,
}
_EXACT_ROUTES = {Route.FRESH, Route.REUSE}
_RETRYABLE = {Status.FAILED, Status.MISSING, Status.UNAVAILABLE}
_PROVIDER_FAILURES = _RETRYABLE | {Status.DENIED, Status.AUTH_UNAVAILABLE, Status.BUDGET, Status.CANCELLED}


class _Stop(Exception):
    def __init__(self, status: Status):
        self.status = status


class Registry:
    """Only explicit injections are available. Validated reuse has no R2 adapter."""

    def __init__(self, strategies: Iterable[Strategy]):
        registered: dict[str, Strategy] = {}
        for strategy in strategies:
            capability = strategy.capability
            if capability.route is Route.REUSE:
                raise ValueError("Validated TIDE reuse is unavailable in this prototype.")
            if not capability.strategy_id or capability.strategy_id in registered:
                raise ValueError("Strategy IDs must be nonempty and unique.")
            registered[capability.strategy_id] = strategy
        self.strategies = MappingProxyType(registered)


class Planner:
    def __init__(
        self, registry: Registry, policy: Policy, *, prices: Cost = Cost(1, 1, 0, 0),
        max_evidence: int = 20, clock: Callable[[], float] = monotonic,
    ):
        if type(max_evidence) is not int or max_evidence <= 0:
            raise ValueError("The ranked evidence limit must be positive.")
        self.registry = registry
        self.policy = policy
        self.prices = prices
        self.max_evidence = max_evidence
        self.clock = clock

    def _authorize(self, query: Query, resources=frozenset(), facts=frozenset()) -> None:
        if not resources <= query.scope or any(fact.tenant != query.authorization.principal.tenant for fact in facts):
            raise _Stop(Status.DENIED)
        try:
            decision = self.policy(query.authorization, query.scope, facts)
        except Exception:
            raise _Stop(Status.AUTH_UNAVAILABLE) from None
        if decision is not True:
            raise _Stop(Status.DENIED if decision is False else Status.AUTH_UNAVAILABLE)

    @staticmethod
    def _valid_contract(query: Query) -> bool:
        if not query.query_id or any(entity.tenant != query.authorization.principal.tenant for entity in query.entities):
            return False
        if query.intent is Intent.HISTORICAL and query.point is None:
            return False
        if not query.requires_exact:
            return query.exact is None and bool(query.needs)
        if query.exact is None or query.point is None or query.needs or not query.exact.snapshot_id:
            return False
        query_type = type(query.exact.query)
        answer = AnswerKind.COUNT if query_type is CountOpenHighPriorityQuery else AnswerKind.ROWS
        return query_type in _RESULTS and query.answer is answer

    def _plan(self, query: Query, checkpoint: Callable[[], None]) -> Plan:
        self._authorize(query)
        if not self._valid_contract(query):
            return Plan((), (), Status.UNSUPPORTED)
        decisions = []
        candidates = []
        available = set()
        for strategy_id, strategy in sorted(self.registry.strategies.items()):
            checkpoint()
            cap = strategy.capability
            available.add(cap.route)
            targets = frozenset(need for need in query.needs if need.modality in cap.modalities)
            if cap.route not in query.capabilities:
                reason = "capability_disabled"
            elif query.requires_exact != (cap.route in _EXACT_ROUTES):
                reason = "answer_contract"
            elif query.point is not None and not cap.historical:
                reason = "temporal_context"
            elif query.intent not in cap.intents or query.reasoning not in cap.reasoning:
                reason = "intent_or_reasoning"
            elif not query.requires_exact and not targets:
                reason = "required_modality"
            else:
                try:
                    estimate = strategy.estimate(query)
                    if not isinstance(estimate, Estimate) or not isinstance(estimate.allocation, Cost):
                        raise TypeError("Expected a typed estimate.")
                    allocation = estimate.allocation
                    price = sum(n * p for n, p in zip(allocation.units, self.prices.units))
                    score = -price if query.requires_exact else estimate.utility - price
                except Exception:
                    decisions.append(Decision(strategy_id, cap.route, "estimate_failed"))
                    continue
                if allocation.fits(query.budget.limit):
                    candidates.append((-score, strategy_id, cap.route, targets, allocation))
                    decisions.append(Decision(strategy_id, cap.route, "eligible", score))
                else:
                    decisions.append(Decision(strategy_id, cap.route, "over_budget"))
                continue
            decisions.append(Decision(strategy_id, cap.route, reason))

        decisions.extend(Decision(route.value, route, "unavailable") for route in Route if route not in available)
        ordered = sorted(candidates)
        selected = ordered[:query.budget.max_steps]
        steps = []
        for index, (_, strategy_id, route, targets, allocation) in enumerate(selected):
            previous = selected[index - 1][1] if index else None
            following = selected[index + 1][1] if index + 1 < len(selected) else None
            steps.append(Step(strategy_id, route, targets, allocation, previous, following))
        terminal = None
        if not steps:
            if ordered or any(decision.reason == "over_budget" for decision in decisions):
                terminal = Status.BUDGET
            elif any(decision.reason == "estimate_failed" for decision in decisions):
                terminal = Status.FAILED
            else:
                enabled = query.capabilities
                if query.requires_exact:
                    enabled = enabled & _EXACT_ROUTES
                terminal = Status.UNAVAILABLE if enabled and not enabled & available else Status.UNSUPPORTED
        return Plan(tuple(steps), tuple(decisions), terminal, len(steps) < len(ordered))

    def plan(self, query: Query) -> Plan:
        """Plan without fetching evidence. Execution always plans anew."""
        try:
            return self._plan(query, lambda: None)
        except _Stop as stop:
            return Plan((), (), stop.status)

    def run(
        self, query: Query, *, cancelled: Callable[[], bool] = lambda: False, collect_all: bool = False,
    ) -> Outcome:
        deadline = self.clock() + query.budget.limit.elapsed_ms / 1000
        plan = Plan((), ())
        events: list[Event] = []
        reserved = Cost()
        collected: dict[tuple, Evidence] = {}
        claims: dict[Need, str] = {}
        budget_limited = False
        active = None

        def checkpoint() -> None:
            if cancelled():
                raise _Stop(Status.CANCELLED)
            if self.clock() >= deadline:
                raise _Stop(Status.BUDGET)

        def finish(status: Status, *, evidence=(), exact=None) -> Outcome:
            return Outcome(status, plan, tuple(events), reserved, evidence, exact)

        try:
            checkpoint()
            plan = self._plan(query, checkpoint)
            checkpoint()
            if plan.terminal is not None:
                return finish(plan.terminal)
            for step in plan.steps:
                active = None
                checkpoint()
                targets = step.targets if collect_all else step.targets.difference(claims)
                if not query.requires_exact and not targets:
                    continue
                if len(events) >= query.budget.max_invocations:
                    return finish(Status.BUDGET)
                proposed = reserved + step.allocation
                if not proposed.fits(query.budget.limit) or self.clock() + step.allocation.elapsed_ms / 1000 > deadline:
                    budget_limited = True
                    continue
                self._authorize(query)
                checkpoint()
                attempt = Attempt(step.allocation, deadline, self.max_evidence, checkpoint, query.scope.__contains__)
                reserved = proposed
                active = step.strategy_id
                try:
                    batch = self.registry.strategies[step.strategy_id].execute(query, targets, attempt)
                except _Stop:
                    raise
                except Exception:
                    batch = Batch(failure=Status.FAILED)
                checkpoint()
                if not isinstance(batch, Batch) or not isinstance(batch.evidence, tuple):
                    batch = Batch(failure=Status.FAILED)
                if batch.used is not None and (not isinstance(batch.used, Cost) or not batch.used.fits(step.allocation)):
                    events.append(Event(step.strategy_id, Status.BUDGET))
                    return finish(Status.BUDGET)
                if batch.failure is not None:
                    status = Status.FAILED
                    if isinstance(batch.failure, Status) and batch.failure in _PROVIDER_FAILURES:
                        status = batch.failure
                    events.append(Event(step.strategy_id, status))
                    if status not in _RETRYABLE:
                        return finish(status)
                    self._authorize(query)
                    continue
                if query.requires_exact:
                    exact = batch.exact
                    if batch.evidence or not self._matches(query, exact):
                        events.append(Event(step.strategy_id, Status.FAILED))
                        continue
                    resources, facts = _exact_references(exact)
                    self._authorize(query, resources, facts)
                    checkpoint()
                    events.append(Event(step.strategy_id, Status.EXACT))
                    return finish(Status.EXACT, exact=exact)
                if batch.exact is not None or len(batch.evidence) > self.max_evidence:
                    events.append(Event(step.strategy_id, Status.FAILED))
                    continue
                if not self._accept_evidence(query, step, batch.evidence):
                    events.append(Event(step.strategy_id, Status.FAILED))
                    continue
                conflict = False
                for item in sorted(batch.evidence, key=_evidence_order):
                    collected.setdefault(_evidence_key(item), item)
                    if claims.setdefault(item.need, item.value) != item.value:
                        conflict = True
                checkpoint()
                if conflict:
                    self._authorize(query, *_ranked_references(tuple(collected.values())))
                    checkpoint()
                    events.append(Event(step.strategy_id, Status.CONFLICT))
                    return finish(Status.CONFLICT)
                if query.needs <= claims.keys() and not collect_all:
                    evidence = tuple(sorted(collected.values(), key=_evidence_order))
                    self._authorize(query, *_ranked_references(evidence))
                    checkpoint()
                    events.append(Event(step.strategy_id, Status.SUFFICIENT))
                    return finish(Status.SUFFICIENT, evidence=evidence)
                events.append(Event(step.strategy_id, Status.PARTIAL if collected else Status.MISSING))
            evidence = tuple(sorted(collected.values(), key=_evidence_order))
            self._authorize(query, *_ranked_references(evidence))
            checkpoint()
            if budget_limited or plan.truncated:
                return finish(Status.BUDGET)
            if evidence and query.needs <= claims.keys():
                return finish(Status.SUFFICIENT, evidence=evidence)
            if collected:
                return finish(Status.PARTIAL)
            failures = {event.status for event in events}
            for status in (Status.FAILED, Status.UNAVAILABLE, Status.MISSING):
                if status in failures:
                    return finish(status)
            return finish(Status.MISSING)
        except _Stop as stop:
            if active is not None and (not events or events[-1].strategy_id != active):
                events.append(Event(active, stop.status))
            return finish(stop.status)

    @staticmethod
    def _matches(query: Query, exact: ExactAnswer | None) -> bool:
        binding = query.exact
        if type(exact) is not _RESULTS[type(binding.query)]:
            return False
        return (
            exact.query == binding.query and exact.point == query.point
            and exact.authorization == query.authorization and exact.snapshot_id == binding.snapshot_id
            and getattr(exact, "mapping", None) == binding.mapping
        )

    def _accept_evidence(self, query: Query, step: Step, evidence: tuple[Evidence, ...]) -> bool:
        for item in evidence:
            if not isinstance(item, Evidence):
                return False
            if item.authorization != query.authorization:
                raise _Stop(Status.DENIED)
            if (
                item.point != query.point or item.strategy_id != step.strategy_id or item.need not in step.targets
                or not all(isinstance(value, str) and value for value in (item.evidence_id, item.locator, item.value))
                or not isinstance(item.source, SourceReference)
                or not isinstance(item.dependencies, frozenset)
                or any(not isinstance(fact, FactReference) for fact in item.dependencies)
            ):
                return False
            if item.relevance is not None and (type(item.relevance) not in (float, int) or not isfinite(item.relevance)):
                return False
        self._authorize(query, *_ranked_references(evidence))
        return True


def _evidence_key(item: Evidence) -> tuple:
    source = item.source
    return (
        source.source_id, source.version, source.resource_id, item.evidence_id, item.locator,
        item.need.name, item.need.modality, item.value, tuple(sorted(item.dependencies)),
    )


def _evidence_order(item: Evidence) -> tuple:
    relevance = item.relevance if item.relevance is not None else float("-inf")
    return _evidence_key(item), item.strategy_id, -relevance


def _ranked_references(evidence: tuple[Evidence, ...]) -> tuple[frozenset, frozenset]:
    return (
        frozenset(item.source.resource_id for item in evidence),
        frozenset(fact for item in evidence for fact in item.dependencies),
    )


def _exact_references(exact: ExactAnswer) -> tuple[frozenset, frozenset]:
    rows = exact.evidence if isinstance(exact, IssueCountResult) else exact.rows
    resources = set()
    facts = set()
    for row in rows:
        for witness in row.witnesses:
            atoms = witness if isinstance(exact, IssueResolverResult) else (witness,)
            for atom in atoms:
                facts.add(atom.fact)
                resources.add(atom.source.resource_id)
                resources.update(source.resource_id for source in atom.additional_sources)
    return frozenset(resources), frozenset(facts)
