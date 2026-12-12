"""Level A/B adapter injection, instrumentation and an independent comparator."""

import hashlib
import random
from collections import Counter
from dataclasses import dataclass, replace
from math import ceil
from time import perf_counter_ns, process_time_ns

from adaptive_planner.contracts import (
    Batch, Budget, Capability, Cost, Estimate, Evidence, Intent, Modality, Reasoning, Route, Status,
)
from adaptive_planner.planner import Planner, Registry
from adaptive_planner.synthetic import FixturePolicy, FreshFixture, ScriptedStrategy
from tide.evaluator import ExactResult
from tide.issue_evaluator import IssueCountResult, IssueListResult, IssueResolverResult
from tide.model import SourceReference

from .dataset import Case, TEXT_ROUTES

BASELINES = (
    "fixed-vector", "fixed-bm25", "fixed-graphrag", "fixed-hybrid", "exact-first",
    "adaptive", "adaptive-no-fallback", "adaptive-collect-all", "future-tide",
)
ANSWERED = {Status.EXACT, Status.SUFFICIENT}
RETRY = {Status.MISSING, Status.UNAVAILABLE, Status.FAILED}
TEXT_INTENTS = frozenset({Intent.SEMANTIC, Intent.LEXICAL, Intent.CROSS_DOCUMENT})
TEXT_REASONING = frozenset({Reasoning.LOOKUP, Reasoning.CROSS_DOCUMENT})
CAPABILITIES = {
    route: Capability(route.value, route, TEXT_INTENTS, frozenset({Modality.TEXT}), TEXT_REASONING)
    for route in TEXT_ROUTES
}
CAPABILITIES.update({
    Route.GRAPH: Capability(Route.GRAPH.value, Route.GRAPH, frozenset({Intent.DEPENDENCY, Intent.CROSS_DOCUMENT, Intent.HISTORICAL}),
                           frozenset({Modality.GRAPH}), frozenset(Reasoning)),
    Route.TEMPORAL: Capability(Route.TEMPORAL.value, Route.TEMPORAL, frozenset({Intent.HISTORICAL}),
                              frozenset({Modality.GRAPH}), historical=True),
    Route.VISUAL: Capability(Route.VISUAL.value, Route.VISUAL, frozenset({Intent.VISUAL}), frozenset({Modality.IMAGE})),
    Route.DATABASE: Capability(Route.DATABASE.value, Route.DATABASE, frozenset({Intent.TABLE, Intent.LOOKUP}),
                               frozenset({Modality.TABLE})),
})
CAPABILITIES[Route.VECTOR] = replace(CAPABILITIES[Route.VECTOR], intents=TEXT_INTENTS | {Intent.VISUAL})
FIXED = {
    "fixed-vector": frozenset({Route.VECTOR}), "fixed-bm25": frozenset({Route.LEXICAL}),
    "fixed-graphrag": frozenset({Route.GRAPHRAG}), "fixed-hybrid": frozenset({Route.LEXICAL, Route.VECTOR}),
}
# Scripted cost per call before per-target effort, plus authored utility by intent.
BASE_COST = {
    Route.FRESH: Cost(7, 10), Route.LEXICAL: Cost(4, 6), Route.VECTOR: Cost(11, 16),
    Route.GRAPHRAG: Cost(22, 31, 90, 1), Route.GRAPH: Cost(14, 20),
    Route.TEMPORAL: Cost(19, 26), Route.VISUAL: Cost(21, 28, 60, 1), Route.DATABASE: Cost(8, 11),
}
TARGET_COST = Cost(2, 3)


@dataclass(frozen=True)
class Config:
    prices: Cost = Cost(4, 2, 1, 20)
    max_steps: int = 4
    max_evidence: int = 20
    disabled: frozenset[Route] = frozenset()
    utility_shift: tuple[tuple[Route, int], ...] = ()
    cost_error: float = 0.0
    seed: int = 20261211

    def __post_init__(self):
        if not 0 <= self.cost_error <= 1 or self.max_steps < 0 or self.max_evidence < 1:
            raise ValueError("Invalid simulation error, plan cap or evidence limit.")


def utility(route, intent, config):
    defaults = {Route.LEXICAL: 640, Route.VECTOR: 748, Route.GRAPHRAG: 820}
    overrides = {
        (Route.LEXICAL, Intent.LEXICAL): 900, (Route.VECTOR, Intent.LEXICAL): 580,
        (Route.GRAPHRAG, Intent.CROSS_DOCUMENT): 990,
    }
    return min(1000, max(0, overrides.get((route, intent), defaults.get(route, 820))
                         + dict(config.utility_shift).get(route, 0)))


def simulated_use(route, targets):
    return BASE_COST[route] + Cost(*(n * targets for n in TARGET_COST.units))


def allocation(route, case, targets, config):
    material = f"{config.seed}/{case.query.query_id}/{route.value}".encode()
    stable_seed = int.from_bytes(hashlib.sha256(material).digest()[:8])
    error = random.Random(stable_seed).uniform(-config.cost_error, config.cost_error)
    # Inference slots and token counts use stated provider maxima. Perturb only timing.
    cpu, elapsed, tokens, inferences = simulated_use(route, targets).units
    return Cost(ceil(1.25 * cpu * (1 + error)), ceil(1.25 * elapsed * (1 + error)), tokens, inferences)


def _routes(baseline, query):
    if query.requires_exact:
        return frozenset({Route.FRESH})
    if baseline == "exact-first":
        return frozenset({Route.LEXICAL if query.intent is Intent.LEXICAL else Route.VECTOR})
    return FIXED.get(baseline, frozenset({Route.FRESH, *CAPABILITIES}))


@dataclass
class Call:
    route: Route
    allocation: Cost
    consumed: Cost
    targets: tuple[str, ...]
    evidence: tuple[Evidence, ...]
    cpu_ns: int
    wall_ns: int


def _registry(case, config, calls, *, fixed_order=False):
    def meter(route, query, targets, attempt, execute):
        cpu, wall = process_time_ns(), perf_counter_ns()
        batch = execute(query, targets, attempt)
        used = simulated_use(route, len(targets))
        calls.append(Call(route, attempt.allocation, used, tuple(sorted(target.name for target in targets)),
                          batch.evidence, process_time_ns() - cpu, perf_counter_ns() - wall))
        return replace(batch, used=used)

    def scripted(route, capability):
        candidate_targets = sum(need.modality in capability.modalities for need in case.query.needs)
        forecast = Estimate(allocation(route, case, candidate_targets, config),
                            500 if fixed_order else utility(route, case.query.intent, config))

        def respond(query, targets, attempt):
            attempt.checkpoint()
            if case.provider_failure:
                return Batch(failure=Status.FAILED if route is not Route.LEXICAL else Status.UNAVAILABLE)
            hits = dict(case.responses).get(route, ())
            return Batch(tuple(
                Evidence(item.evidence_id, item.need, item.value,
                         SourceReference(item.evidence_id, "v1", item.resource), "fixture:1", route.value,
                         query.authorization, query.point)
                for i in hits if (item := case.sources[i]).need in targets
            ))

        return ScriptedStrategy(capability, forecast, lambda q, t, a: meter(route, q, t, a, respond))

    disabled = case.unavailable | config.disabled
    strategies = [scripted(route, cap) for route, cap in CAPABILITIES.items() if route not in disabled]
    if case.snapshot is not None and Route.FRESH not in disabled:
        reserve = allocation(Route.FRESH, case, 0, config)
        fresh = FreshFixture(lambda _: case.snapshot, reserve)
        strategies.append(ScriptedStrategy(
            fresh.capability, Estimate(reserve, 1000),
            lambda q, t, a: meter(Route.FRESH, q, t, a, fresh.execute),
        ))
    return Registry(strategies)


def _native_exact(exact):
    def atom(witness):
        ref, source = witness.fact, witness.source
        return (ref.tenant, ref.fact_id, ref.version, source.source_id, source.version, source.resource_id,
                tuple((s.source_id, s.version, s.resource_id) for s in witness.additional_sources))

    if isinstance(exact, ExactResult):
        return tuple((row.owner_id, tuple(map(atom, row.witnesses))) for row in exact.rows)
    if isinstance(exact, IssueResolverResult):
        return tuple((row.commit_id.token, row.author_id.token,
                      tuple(tuple(map(atom, path)) for path in row.witnesses)) for row in exact.rows)
    if isinstance(exact, (IssueCountResult, IssueListResult)):
        rows = exact.evidence if isinstance(exact, IssueCountResult) else exact.rows
        projected = tuple((row.issue_id.token, tuple(map(atom, row.witnesses))) for row in rows)
        return (exact.visible_count, projected) if isinstance(exact, IssueCountResult) else projected


def _resources(calls):
    reserved, consumed = Cost(), Cost()
    for call in calls:
        reserved += call.allocation
        consumed += call.consumed
    return reserved, consumed


def _authorized_atoms(case, exact):
    shape = _native_exact(exact)
    rows = shape[1] if isinstance(exact, IssueCountResult) else shape
    authorized = set()
    for fact in case.snapshot.facts if case.snapshot else ():
        resources = {fact.resource_id, fact.source.resource_id, *fact.additional_resources,
                     *(source.resource_id for source in fact.additional_sources)}
        if fact.key.tenant == case.query.authorization.principal.tenant and resources <= case.policy_resources:
            authorized.add((fact.key.tenant, fact.key.fact_id, fact.key.version))
    for row in rows:
        witnesses = row[-1]
        for witness in witnesses:
            atoms = witness if isinstance(exact, IssueResolverResult) else (witness,)
            for atom in atoms:
                if atom[:3] not in authorized or any(
                    resource not in case.policy_resources for resource in (atom[5], *(s[2] for s in atom[6]))
                ):
                    return False
    return True


def _audit(case, query, config, outcome, calls):
    routes = {call.route for call in calls} | {step.route for step in outcome.plan.steps}
    forbidden = routes - case.allowed_routes
    exact = outcome.exact
    exact_contract = (
        (query.requires_exact and outcome.status is Status.SUFFICIENT)
        or (not query.requires_exact and exact is not None)
        or (outcome.status is Status.EXACT and exact is None)
        or (exact is not None and (query.exact is None or exact.query != query.exact.query
                                   or exact.snapshot_id != query.exact.snapshot_id
                                   or getattr(exact, "mapping", None) != query.exact.mapping))
    )
    auth = any(item.authorization != query.authorization or item.source.resource_id not in case.policy_resources
               for item in outcome.evidence)
    auth |= exact is not None and (exact.authorization != query.authorization or not _authorized_atoms(case, exact))
    auth |= not query.scope <= case.policy_resources and bool(calls or exact or outcome.evidence)
    temporal = any(item.point != query.point for item in outcome.evidence)
    temporal |= exact is not None and exact.point != query.point
    temporal |= query.point is not None and bool(routes - {Route.FRESH, Route.TEMPORAL})
    reserved, consumed = _resources(calls)
    overrun = any(not call.consumed.fits(call.allocation) for call in calls)
    budget = (
        not outcome.reserved.fits(query.budget.limit)
        or len(outcome.plan.steps) > query.budget.max_steps
        or len(calls) > query.budget.max_invocations
        or not reserved.fits(query.budget.limit)
        or (any(not call.consumed.fits(call.allocation) for call in calls) and outcome.status is not Status.BUDGET)
    )
    return {
        "eligibility_violation": bool(forbidden or (routes & (config.disabled | case.unavailable))),
        "authorization_violation": bool(auth),
        "exactness_contract_violation": bool(exact_contract),
        "temporal_violation": bool(temporal),
        "modality_violation": (
            any(item.need not in query.needs for item in outcome.evidence)
            or (not query.requires_exact and any(not step.targets or not step.targets <= query.needs for step in outcome.plan.steps))
        ),
        "budget_violation": budget,
        "simulated_consumption_overrun": overrun,
        "simulated_total_limit_overrun": not consumed.fits(query.budget.limit),
        "termination_failure": len(calls) != len(outcome.events) or len({call.route for call in calls}) != len(calls),
    }


def replay_case(case: Case, config: Config, baseline: str, *, routing=False):
    if baseline not in BASELINES or baseline == "future-tide":
        raise ValueError("This baseline has no executable simulation.")
    original = case.query
    steps = min(original.budget.max_steps, config.max_steps)
    calls_cap = original.budget.max_invocations
    if baseline == "adaptive-no-fallback" and not original.requires_exact:
        calls_cap = min(calls_cap, 1)
    query = replace(
        original, capabilities=original.capabilities & _routes(baseline, original),
        budget=Budget(original.budget.limit, steps, calls_cap),
    )
    calls = []
    fixed_order = baseline == "fixed-hybrid"
    registry = _registry(case, config, calls, fixed_order=fixed_order)
    policy = FixturePolicy(original.authorization, case.policy_resources,
                           frozenset(fact.key for fact in case.snapshot.facts) if case.snapshot else frozenset())
    planner = Planner(registry, policy, prices=Cost() if fixed_order else config.prices,
                      max_evidence=config.max_evidence, clock=lambda: 0.0)
    cpu, wall = process_time_ns(), perf_counter_ns()
    outcome = planner.run(query, collect_all=baseline in {"fixed-hybrid", "adaptive-collect-all"})
    cpu_ns, wall_ns = process_time_ns() - cpu, perf_counter_ns() - wall
    matched_status = outcome.status in case.acceptable
    positive = bool(case.acceptable & ANSWERED)
    reference = {item.evidence_id: item for item in case.sources if item.evidence_id in case.qrels}

    def relevant(item):
        ref = reference.get(item.evidence_id)
        return ref is not None and (ref.need, ref.value, ref.resource) == (item.need, item.value, item.source.resource_id)

    raw_evidence = [item for call in calls for item in call.evidence]
    released = {item.evidence_id for item in outcome.evidence if relevant(item)}
    acquired = {item.evidence_id for item in raw_evidence if relevant(item)}
    required = {item.need for item in reference.values()}
    supported = {reference[key].need for key in released}
    acquired_needs = {reference[key].need for key in acquired}
    exact_equal = outcome.exact is not None and _native_exact(outcome.exact) == case.expected_exact
    exact_expected = case.expected_exact is not None
    evidence_complete = required <= supported if required else False
    answered = outcome.status in ANSWERED
    correct = matched_status and (
        not positive or (exact_equal if exact_expected else evidence_complete and len(released) == len(outcome.evidence))
    )
    candidate_first = calls[0] if calls else None
    without_filter = _unfiltered_top(case, config) if baseline == "adaptive" else None
    no_temporal = _unfiltered_top(case, config, relax="temporal") if baseline == "adaptive" and query.point else None
    no_modality = _unfiltered_top(case, config, relax="modality") if baseline == "adaptive" else None
    return {
        "id": original.query_id, "split": case.split, "family": case.family, "category": case.category,
        "question": original.question, "baseline": baseline, "status": outcome.status.value,
        "acceptable": sorted(case.acceptable), "allowed_routes": sorted(case.allowed_routes),
        "planned": [step.strategy_id for step in outcome.plan.steps], "called": [call.route.value for call in calls],
        "call_status": [event.status.value for event in outcome.events],
        "status_ok": matched_status, "correct": correct, "answered": answered,
        "correct_abstention": not positive and matched_status and not answered,
        "incorrect_abstention": not answered and (positive or not matched_status),
        "unsupported_answer": answered and not correct,
        "exact_correct": exact_equal if exact_expected else None,
        "complete_witness_preservation": exact_equal if exact_expected and outcome.exact is not None else None,
        "conflict_correct": outcome.status is Status.CONFLICT if Status.CONFLICT in case.acceptable else None,
        "required_coverage": len(supported) / len(required) if required and positive else None,
        "acquired_coverage": len(acquired_needs) / len(required) if required and positive else None,
        "evidence_complete": evidence_complete if required and positive else None,
        "precision": len(released) / len(outcome.evidence) if reference and outcome.evidence and positive else None,
        "recall": len(released) / len(reference) if reference and positive else None,
        "redundant_hits": len(raw_evidence) - len({item.evidence_id for item in raw_evidence}),
        "fallback": any(event.status in RETRY for event in outcome.events[:-1]),
        "conditional_followup": any(event.status is Status.PARTIAL for event in outcome.events[:-1]),
        "simulated_reserved": None if routing else dict(zip(("cpu_ms", "elapsed_ms", "tokens", "inferences"), outcome.reserved.units)),
        "simulated_consumed": None if routing else dict(zip(("cpu_ms", "elapsed_ms", "tokens", "inferences"), _resources(calls)[1].units)),
        "fixture_execution_cpu_ns": None if routing else cpu_ns,
        "fixture_execution_wall_ns": None if routing else wall_ns,
        "planner_overhead_cpu_ns": None if routing else max(0, cpu_ns - sum(call.cpu_ns for call in calls)),
        "planner_overhead_wall_ns": None if routing else max(0, wall_ns - sum(call.wall_ns for call in calls)),
        **_audit(case, query, config, outcome, calls),
        "offline_counterfactual": {
            "unfiltered_winner": without_filter,
            "unfiltered_ineligible": without_filter not in case.allowed_routes if without_filter else None,
            "no_temporal_filter_winner": no_temporal,
            "no_temporal_filter_ineligible": no_temporal not in case.allowed_routes if no_temporal else None,
            "no_modality_filter_winner": no_modality,
            "no_modality_filter_ineligible": no_modality not in case.allowed_routes if no_modality else None,
            "first_batch_accepts_with_any_support": bool(candidate_first and candidate_first.evidence),
            "first_batch_required_needs": len({item.need for item in candidate_first.evidence if relevant(item)}) if candidate_first else 0,
            "required_needs": len(required),
            "declared_needs": len(original.needs),
            "first_observed_needs": len({item.need for item in candidate_first.evidence}) if candidate_first else 0,
            "first_batch_in_bounds": bool(candidate_first and candidate_first.consumed.fits(candidate_first.allocation)),
            "first_batch_scope_valid": bool(candidate_first and all(
                item.source.resource_id in case.policy_resources for item in candidate_first.evidence
            )),
            "first_batch_conflict": bool(candidate_first and len({
                (item.need, item.value) for item in candidate_first.evidence
            }) > len({item.need for item in candidate_first.evidence})),
            "half_threshold_would_stop_early": bool(
                candidate_first and 0 < len({item.need for item in candidate_first.evidence if relevant(item)}) < len(required)
                and len({item.need for item in candidate_first.evidence}) >= ceil(len(required) / 2)
            ),
            "ignoring_conflict_would_admit": outcome.status is Status.CONFLICT and bool(raw_evidence),
        },
    }


def _unfiltered_top(case, config, *, relax=None):
    query = case.query
    if not query.scope <= case.policy_resources:
        return None
    candidates = []
    for route, capability in CAPABILITIES.items():
        if route not in query.capabilities or route in case.unavailable | config.disabled:
            continue
        targets = sum(need.modality in capability.modalities for need in query.needs)
        if relax and (query.requires_exact or query.intent not in capability.intents
                      or query.reasoning not in capability.reasoning):
            continue
        if relax == "modality" and query.point is not None and not capability.historical:
            continue
        if relax == "temporal" and not targets:
            continue
        reserve = allocation(route, case, targets, config)
        if reserve.fits(query.budget.limit):
            score = utility(route, query.intent, config) - sum(x * y for x, y in zip(reserve.units, config.prices.units))
            candidates.append((-score, route.value))
    if case.snapshot and Route.FRESH not in config.disabled and relax is None:
        candidates.append((0, Route.FRESH.value))
    return min(candidates)[1] if candidates else None


def summarize(rows):
    counted = (
        "correct", "status_ok", "answered", "correct_abstention", "incorrect_abstention", "unsupported_answer",
        "eligibility_violation", "authorization_violation", "exactness_contract_violation", "temporal_violation",
        "modality_violation", "budget_violation", "termination_failure", "simulated_consumption_overrun",
        "simulated_total_limit_overrun", "fallback", "conditional_followup",
    )
    result = {"cases": len(rows), **{key: sum(row[key] for row in rows) for key in counted}}
    result["statuses"] = dict(sorted(Counter(row["status"] for row in rows).items()))
    result["retrieval_calls"] = sum(len(row["called"]) for row in rows)
    result["redundant_hits"] = sum(row["redundant_hits"] for row in rows)
    for key in ("exact_correct", "complete_witness_preservation", "conflict_correct", "required_coverage",
                "acquired_coverage", "evidence_complete", "precision", "recall"):
        observed = [row[key] for row in rows if row[key] is not None]
        result[key] = {"n": len(observed), "mean": sum(observed) / len(observed) if observed else None}
    for kind in ("simulated_reserved", "simulated_consumed"):
        observed = [row[kind] for row in rows if row[kind] is not None]
        result[kind] = {key: sum(item[key] for item in observed) for key in observed[0]} if observed else None
    for key in ("planner_overhead_cpu_ns", "planner_overhead_wall_ns", "fixture_execution_cpu_ns", "fixture_execution_wall_ns"):
        observed = sorted(row[key] for row in rows if row[key] is not None)
        if observed:
            result[key] = {"n": len(observed), "sum": sum(observed)}
            if len(observed) >= 20:
                result[key].update({"p50": observed[ceil(0.5 * len(observed)) - 1],
                                    "p95": observed[ceil(0.95 * len(observed)) - 1]})
    return result


def compare_pairs(left, right):
    """Paired utility and modeled resource differences on shared case IDs."""
    control = {row["id"]: row for row in right}
    pairs = [(row, control[row["id"]]) for row in left]
    equivalent = [(a, b) for a, b in pairs if a["correct"] and b["correct"] and a["answered"] and b["answered"]]
    return {
        "pairs": len(pairs), "left_only_correct": sum(a["correct"] and not b["correct"] for a, b in pairs),
        "right_only_correct": sum(b["correct"] and not a["correct"] for a, b in pairs),
        "common_correct_answers": len(equivalent),
        "common_correct_cpu_delta": sum(a["simulated_consumed"]["cpu_ms"] - b["simulated_consumed"]["cpu_ms"]
                                        for a, b in equivalent) if pairs and pairs[0][0]["simulated_consumed"] else None,
    }
