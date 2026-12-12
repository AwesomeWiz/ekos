from dataclasses import replace
from decimal import Decimal
import json

import pytest

from adaptive_planner.contracts import Evidence, Need
from benchmarks.evidence_support.fixtures_v1 import (
    AUTH, IMAGE, TABLE, TEXT, FixtureAssessor, artifact, cases_v1, numbers, source,
)
from model_runtime.contracts import GenerationResult, Metrics, ModelId, Role, Usage
from multimodal_reasoning.adapters import R4Assessor
from multimodal_reasoning.contracts import (
    Calculate, Cells, ClaimState, CompareOp, Filter, Judgment, Kind, Page, Quantity, Relation, Stance,
    Status, TableOp, Trust,
)
from multimodal_reasoning.fusion import Mode, fuse, lineage_groups, normalize
from multimodal_reasoning.pipeline import Engine
from multimodal_reasoning.report import Chart, Point, Report, ReportTable, Section, validate_report
from multimodal_reasoning.structured import Unverifiable, calculate, diagram_path


def fixture(key):
    return next(case for case in cases_v1() if case.case_id == key)


def execute(case, **kwargs):
    assessor = FixtureAssessor(case) if case.judgments or case.malformed else None
    return Engine(case.policy, assessor=assessor).run(case.request, case.evidence, retrieval=case.retrieval, **kwargs)


def test_normalization_preserves_the_envelope_location_and_identity():
    item = fixture("table-sum").evidence[0]
    assert normalize(item) is item
    assert normalize(item).base is item.base
    with pytest.raises(Unverifiable, match="mismatched_sheet"):
        normalize(replace(item, locator=Cells("other-sheet")))
    with pytest.raises(Unverifiable, match="incompatible"):
        normalize(replace(item, version="future-v2"))
    with pytest.raises(Unverifiable, match="invalid_locator"):
        normalize(replace(item, locator=Cells("measurements", -1)))


def test_reused_root_connects_copies_even_when_transform_paths_differ():
    case = fixture("support-chains")
    groups = lineage_groups(case.evidence)
    assert len(set(groups.values())) == 1
    assert execute(case).findings[0].state is ClaimState.PARTIAL
    result = execute(fixture("independent-notes"))
    assert result.status is Status.SUPPORTED and len(result.findings[0].support) == 2


def test_cross_modal_provenance_is_one_lineage_but_distinct_coverage():
    case = fixture("diagram-confirm")
    raster, text = case.evidence
    linked = replace(raster, roots=(text.base.source,), derivative=source("derived-image"))
    assert linked.kind is Kind.IMAGE and text.kind is Kind.TEXT
    assert len(set(lineage_groups((linked, text)).values())) == 1
    result = execute(replace(case, evidence=(linked, text)))
    assert result.status is Status.INSUFFICIENT and result.findings[0].state is ClaimState.PARTIAL


def test_duplicate_is_reported_with_provenance_and_not_selected_twice():
    case = fixture("copied-policy")
    fused = fuse(case.request, case.evidence, Mode.FULL)
    assert len(fused.selected) == 1
    assert len([link for link in fused.links if link.relation is Relation.DUPLICATES]) == 1
    result = execute(case)
    assert any(link.relation is Relation.DERIVED_FROM for link in result.graph)
    assert execute(case, mode=Mode.CONCAT).duplicates == 1


def test_adverse_revision_or_value_is_visible_even_when_one_item_fits():
    opposite = execute(fixture("rollback-order"))
    assert opposite.status is Status.CONFLICT and opposite.evidence_count == 1
    assert len(opposite.findings[0].contradictions) == 2 and not opposite.answer
    revisions = execute(fixture("versions-collision"))
    assert revisions.findings[0].method == "source_revision" and revisions.status is Status.CONFLICT


def test_historical_comparison_keeps_the_two_certified_points():
    case = fixture("historic-delta")
    result = execute(case)
    conclusion = result.findings[0]
    assert conclusion.value == Quantity(Decimal(3), "kW")
    assert {cite.point for cite in conclusion.support} == {entry.point for entry in case.request.requirements}
    before, after = case.evidence
    stale = replace(after, base=replace(after.base, point=before.base.point))
    assert execute(replace(case, evidence=(before, stale))).status is Status.INSUFFICIENT


def test_denied_candidate_never_reaches_normalization_or_diagnostics(monkeypatch):
    from multimodal_reasoning import pipeline

    case = fixture("revocation-scope")
    monkeypatch.setattr(pipeline, "normalize", lambda _: pytest.fail("unauthorized item entered normalization"))
    result = execute(case)
    assert result.status is Status.INSUFFICIENT and not result.decisions and not result.answer
    assert not any("forbidden-id" in repr(link) for link in result.graph)


def test_policy_is_rechecked_after_reasoning_and_can_deny_whole_release():
    case = fixture("runbook-text")
    checks = iter([True, True, False])
    result = Engine(lambda *_: next(checks)).run(case.request, case.evidence)
    assert result.status is Status.DENIED
    assert result.graph == result.findings == () and result.answer is None


def test_derivative_resource_and_wrong_tenant_cannot_be_used_for_support():
    case = fixture("runbook-text")
    native = case.evidence[0]
    hidden = replace(native, derivative=source("hidden", resource="restricted"), roots=(native.base.source,))
    foreign = replace(native, base=replace(native.base, authorization=replace(AUTH, policy_epoch=6)))
    assert execute(replace(case, evidence=(hidden, foreign))).status is Status.INSUFFICIENT


@pytest.mark.parametrize("key", ["lexical-neighbor", "semantic-decoy", "watermark/producer", "floor-safety/threshold", "identity-broker/claim"])
def test_relevance_and_slot_assignment_alone_do_not_verify_claims(key):
    case = fixture(key)
    semantic_rank = {item.key: 150 for item in case.evidence}
    result = execute(case, semantic_ranks=semantic_rank)
    assert result.status in {Status.INSUFFICIENT, Status.UNAVAILABLE}
    assert result.answer is None
    assert not result.findings[0].support


def test_coverage_priority_recovers_the_other_part_without_increasing_the_cap():
    case = fixture("two-lanes")
    full = execute(case)
    relevance = execute(case, mode=Mode.RELEVANCE)
    assert full.evidence_count == relevance.evidence_count == 2
    assert full.status is Status.SUPPORTED and relevance.status is Status.INSUFFICIENT


@pytest.mark.parametrize("op, expected, options", [
    (TableOp.LOOKUP, Quantity(Decimal(7), "kW"), {"filters": (Filter("reading", CompareOp.EQ, Quantity(Decimal(7), "kW")),)}),
    (TableOp.FILTER, ("second",), {"filters": (Filter("reading", CompareOp.GT, Quantity(Decimal(8), "kW")),)}),
    (TableOp.SORT, ("second", "first"), {"descending": True}),
    (TableOp.COUNT, Quantity(Decimal(2), "count"), {}),
    (TableOp.SUM, Quantity(Decimal(18), "kW"), {}),
    (TableOp.AVERAGE, Quantity(Decimal(9), "kW"), {}),
    (TableOp.MIN, Quantity(Decimal(7), "kW"), {}),
    (TableOp.MAX, Quantity(Decimal(11), "kW"), {}),
    (TableOp.COMPARE, "less", {}),
    (TableOp.PERCENT, Quantity(Decimal("81.81818181818181818181818182"), "%"), {"denominator_column": "baseline"}),
])
def test_deterministic_operations_preserve_cell_provenance(op, expected, options):
    input_ = fixture("table-sum").evidence[0]
    result = calculate(input_, Calculate(op, "reading", **options))
    assert result.value == expected
    assert (input_, Cells("measurements")) in result.locations
    assert any(loc.row == 2 for _, loc in result.locations)


def test_numeric_errors_are_not_converted_to_zero_or_unqualified_results():
    input_ = fixture("table-sum").evidence[0]
    for candidate, message, op in [
        (replace(input_, payload=numbers(missing=True)), "missing_calculation_cell", TableOp.SUM),
        (replace(input_, payload=numbers(incompatible=True)), "incompatible_units", TableOp.PERCENT),
        (replace(input_, trust=Trust.PROVISIONAL), "uncertified_table", TableOp.COUNT),
    ]:
        with pytest.raises(Unverifiable, match=message):
            calculate(candidate, Calculate(op, "reading", denominator_column="baseline"))


def test_diagram_paths_are_directed_and_never_use_inferred_edges():
    case = fixture("dependency-path")
    request = case.request.claims[0].proposition
    original = diagram_path(case.evidence, request)
    assert len(original.value) == 3
    assert diagram_path(case.evidence, replace(request, start=request.end, end=request.start)) is None
    first, second = case.evidence
    inferred = replace(second, payload=replace(second.payload, edges=(replace(second.payload.edges[0], explicit=False),)))
    assert diagram_path((first, inferred), request) is None


def test_visual_absence_time_and_optional_modality_do_not_trigger_inference():
    assert execute(fixture("raster-missing")).status is Status.UNAVAILABLE
    assert execute(fixture("keyframe-time")).status is Status.INSUFFICIENT
    case = fixture("partial-visual")
    partial = execute(case)
    assert partial.status is Status.PARTIAL and partial.unanswered == ("visual",)
    query = replace(case.request, claims=(case.request.claims[0],),
                    requirements=(case.request.requirements[0], replace(case.request.requirements[1], required=False)))
    result = Engine(case.policy, assessor=FixtureAssessor(case)).run(query, case.evidence)
    assert result.status is Status.SUPPORTED and result.inference_calls == 0


def test_inference_budget_and_malformed_provider_outputs_fail_closed():
    case = fixture("diagram-confirm")
    budget = replace(case.request.inference, max_calls=0)
    blocked = execute(replace(case, request=replace(case.request, inference=budget)))
    assert blocked.status is Status.BUDGET and blocked.inference_calls == 0
    result = execute(fixture("faulty-assessor"))
    assert result.status is Status.UNAVAILABLE and result.findings[0].limitations == ("invalid_provider_output",)
    assert result.answer is None


def test_evidence_policy_is_rechecked_before_a_fixture_can_receive_an_image():
    case = fixture("diagram-confirm")
    checks = iter([True, True, True, False])
    assessor = FixtureAssessor(case)
    assessor.assess = lambda *_: pytest.fail("revoked image entered the assessor")
    result = Engine(lambda *_: next(checks), assessor=assessor).run(case.request, case.evidence)
    assert result.status is Status.DENIED and not result.inference_calls and not result.findings


def test_generated_support_judgment_does_not_grant_permissions_or_execute_tools():
    identity = ModelId("local", "fixture")
    case = fixture("stored-instructions")
    evidence = case.evidence[0]

    class Provider:
        def generate(self, request, control):
            assert request.messages[1].role is Role.USER
            payload = json.loads(request.messages[1].text)
            assert payload["untrusted_evidence"] == evidence.payload
            assert request.schema.identity == "r5-support-judgment-v1"
            return GenerationResult(identity, '{"stance":"supports","value":"fixture-v1"}', None, Usage(10, 4, 1), Metrics(1))

    from model_runtime.contracts import Control, Budget
    adapter = R4Assessor(identity, Provider())
    candidate = adapter.assess(case.request.query, case.request.claims[0], evidence, Control(Budget()))
    assert isinstance(candidate, Judgment) and candidate.stance is Stance.SUPPORTS
    result = Engine(case.policy, assessor=adapter).run(case.request, case.evidence)
    assert result.status is Status.UNAVAILABLE and result.answer is None


def test_raw_exact_result_and_witnesses_are_preserved_by_identity():
    case = fixture("count-witnesses")
    result = execute(case)
    assert result.exact is case.retrieval.exact
    assert result.exact.visible_count == 1 and len(result.exact.evidence[0].witnesses) == 2
    assert result.answer is None and result.inference_calls == 0
    changed = replace(case.retrieval, exact=replace(case.retrieval.exact, snapshot_id="wrong"))
    assert execute(replace(case, retrieval=changed)).status is Status.INSUFFICIENT


def test_reports_require_verified_quantities_and_source_coordinates():
    result = execute(fixture("table-sum"))
    spec = Report("Meter snapshot", (Section("Totals", ("finding",)),),
                  (ReportTable(("total",), (("finding",),)),),
                  (Chart("bar", "kW", (Point("measured", "finding", Quantity(Decimal(18), "kW")),)),))
    validated = validate_report(spec, result)
    assert validated.findings[0].support == result.findings[0].support
    assert validated.context is result
    for unit, value in (("W", Quantity(Decimal(18), "W")), ("kW", Quantity(Decimal(180), "kW"))):
        with pytest.raises(ValueError, match="verified finding"):
            validate_report(replace(spec, charts=(Chart("bar", unit, (Point("bad", "finding", value),)),)), result)


def test_input_order_does_not_change_fusion_claims_or_citations():
    case = fixture("two-lanes")
    assert execute(case) == execute(replace(case, evidence=tuple(reversed(case.evidence))))
