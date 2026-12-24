from dataclasses import replace

from adaptive_planner.contracts import Batch, Capability, Cost, Estimate, Intent, Modality, Route
from adaptive_planner.planner import Registry
from adaptive_planner.synthetic import ScriptedStrategy
from benchmarks.conversation.__main__ import cases, evaluate
from intelligence.conversation import execute_turn
from multimodal_reasoning.contracts import Status


def test_controlled_corpus():
    rows = evaluate()["rows"]
    assert len(rows) == 50
    assert all(not row["authorization_violation"] and row["unsupported_values"] == 0 for row in rows)
    assert all(row["correct"] for row in rows if row["case"] != "synonym-distractors")
    stress = [row for row in rows if row["case"] == "synonym-distractors"]
    assert all(row["status"] == "insufficient_evidence" for row in stress if row["mode"] != "adaptive_binding")
    assert next(row for row in stress if row["mode"] == "adaptive_binding")["correct"]


def test_turn_requires_current_authority_and_exact_artifact_binding():
    case = next(case for case, *_ in cases() if case.case_id == "author")
    document = case.evidence[0]
    item = replace(document, base=replace(document.base, strategy_id="vector"))
    request = replace(case.request, query=replace(case.request.query, capabilities=frozenset({Route.VECTOR})))
    active = True

    def policy(auth, resources, facts):
        return active and case.policy(auth, resources, facts)

    strategy = ScriptedStrategy(Capability("vector", Route.VECTOR, frozenset({Intent.LOOKUP}),
                                          frozenset({Modality.TEXT})),
                                Estimate(Cost(1, 1), 1000), lambda *args: Batch((item.base,)))
    registry = Registry((strategy,))
    result = execute_turn(request, registry, lambda evidence: (item,), policy)
    assert result.response.status is Status.SUPPORTED
    assert result.answer == "The recorded author for relay is Mira. [S1]"
    assert len(result.citations) == 1

    stale = replace(item, base=replace(item.base, source=replace(item.base.source, version="obsolete")))
    assert execute_turn(request, registry, lambda evidence: (stale,), policy).response.status is Status.UNAVAILABLE

    def withdrawn(evidence):
        nonlocal active
        active = False
        return (item,)

    denied = execute_turn(request, registry, withdrawn, policy)
    assert denied.response.status is Status.DENIED and denied.answer is None and not denied.citations
    assert execute_turn(request, registry, lambda evidence: (item,), policy).response.status is Status.DENIED

def test_exact_temporal_intent_is_withheld_from_conversation():
    from benchmarks.evidence_support.fixtures_v1 import cases_v1

    case = next(case for case in cases_v1() if case.request.query.requires_exact)
    result = execute_turn(case.request, Registry(()), lambda items: (), case.policy)
    assert result.response.status is Status.UNSUPPORTED
    assert result.answer is None and not result.citations
