from dataclasses import asdict, replace
from decimal import Decimal
import json

import pytest

from agent_runtime.contracts import ApprovalDecision, ApprovalStatus, Cancellation, Failure, State
from benchmarks.integration.__main__ import CASES, execute
from benchmarks.integration.fixtures_v1 import after_read, exact_case, question_case, workflow_case
from benchmarks.integration.model_fixture import LEASE, run_draft
from intelligence.entry import Exact, Mode
from multimodal_reasoning.contracts import Media, Quantity
from tide.model import Principal


@pytest.mark.parametrize("build,name,state,category", CASES, ids=[row[1] for row in CASES])
def test_integrated_fixture_outcomes(build, name, state, category):
    execution = build(name).run()
    result = execution.result
    assert (result.state.value, result.failure.value if result.failure else None) == (state, category)
    if result.value is not None:
        assert result.release == "internal_only"
    else:
        assert result.release == "withheld" and not result.exact_inputs


def test_exact_roundtrip_keeps_alternative_and_conjunctive_witnesses_and_membership():
    exact = {key: exact_case(key).run().result.value.exact for key in ("owners", "list", "count", "resolvers")}
    assert len(exact["owners"].rows[0].witnesses) == 2
    assert exact["list"].rows == exact["count"].evidence and exact["count"].visible_count == 1
    assert exact["list"].mapping == exact["count"].mapping
    assert exact["list"].snapshot_id == exact["count"].snapshot_id
    native = exact["resolvers"]
    body = json.loads(json.dumps(asdict(native), default=lambda value: value.isoformat()))
    alternatives = body["rows"][0]["witnesses"]
    assert len(alternatives) == 2 and all(len(proof) == 4 for proof in alternatives)
    assert alternatives[0][2]["fact"] != alternatives[1][2]["fact"]
    assert alternatives[0][2]["source"] != alternatives[1][2]["source"]
    assert body["point"]["known_epoch"] == native.point.known_epoch
    assert body["authorization"]["policy_epoch"] == native.authorization.policy_epoch


def test_real_historical_lane_points_remain_distinct_in_the_verified_answer():
    case = question_case("historic-delta")
    execution = case.run()
    finding = execution.result.value.findings[0]
    assert finding.value == Quantity(Decimal(3), "kW")
    assert tuple(c.point for c in finding.support) == tuple(lane.query.point for lane in case.inputs.reads)
    assert tuple(c.source.version for c in finding.support) == ("v1", "v2")
    assert execution.audit["charged"]["retrievals"] == 2


def test_comparative_lane_cannot_substitute_another_valid_time():
    case = question_case("historic-delta")
    first, second = case.inputs.reads
    changed = replace(first, query=replace(first.query, point=second.query.point))
    case = replace(case, inputs=replace(case.inputs, reads=(changed, second)))
    outcome = case.run()
    assert outcome.result.failure is Failure.SNAPSHOT and outcome.audit["calls"] == 0


def test_verified_report_preserves_exact_inputs_and_uses_same_response():
    execution = workflow_case("project-report").run()
    assert len(execution.result.exact_inputs) == 4
    assert execution.report.report.context is execution.result.value
    assert execution.report.report.report.charts
    transcript = question_case("audio-interval").run().result.value.findings[0].support[0]
    assert isinstance(transcript.locator, Media)
    assert (transcript.locator.start_ms, transcript.locator.end_ms) == (33000, 41000)


def test_declared_counterevidence_cannot_disappear_between_retrieval_and_verification():
    case = question_case("rollback-order")
    normal = case.run()
    assert len(normal.result.value.findings[0].contradictions) == 2
    omitted = after_read(case, lambda: None, omit="memo").run()
    assert omitted.result.value is None and omitted.result.release == "withheld" and omitted.audit["calls"] == 1
    assert any(event.failure is Failure.INSUFFICIENT for event in omitted.result.trace)


def test_cross_tenant_query_and_revoked_source_provenance_are_withheld():
    case = exact_case("owners")
    query = case.inputs.read.query
    authority = replace(query.authorization, principal=Principal("other-tenant", "reader"))
    invalid = Exact(replace(case.inputs.read, query=replace(query, authorization=authority)))
    blocked = replace(case, inputs=invalid).run()
    assert blocked.result.failure is Failure.DENIED and blocked.audit["calls"] == 0
    denied = question_case("revocation-scope").run()
    assert denied.result.failure is Failure.DENIED and denied.result.value is None
    assert "forbidden-id" not in repr(denied.result) + json.dumps(denied.audit)


def test_revocation_during_retrieval_blocks_dependent_verification():
    case = question_case("runbook-text")
    pin = [case.task.authority.policy_epoch]
    case = replace(case, ports=replace(case.ports, epoch=lambda _: pin[0]))

    def revoke():
        pin[0] += 1

    cancelled = after_read(case, revoke).run()
    assert cancelled.result.failure is Failure.EPOCH and cancelled.result.value is None
    assert cancelled.audit["calls"] == 1


def test_approval_checks_current_policy_again_before_provider_call():
    case = exact_case("owners")
    pin = [case.task.authority.policy_epoch]
    approver = Principal(case.task.authority.principal.tenant, "fixture-approver")
    calls = []

    def approve(challenge):
        calls.append(challenge.operation)
        pin[0] += 1
        return ApprovalDecision(challenge.request_id, challenge.binding, approver, ApprovalStatus.APPROVED)

    case = replace(case, inputs=Exact(replace(case.inputs.read, approver=approver)),
                   ports=replace(case.ports, epoch=lambda _: pin[0], approvals=approve))
    outcome = case.run()
    assert len(calls) == 1 and outcome.audit["calls"] == 0
    assert outcome.result.failure is Failure.EPOCH and outcome.result.value is None


@pytest.mark.parametrize("relevant_update", [True, False])
def test_pinned_dependency_fence_distinguishes_relevant_correction_from_unrelated_update(relevant_update):
    case = exact_case("resolvers")
    revisions = {"bound": 1, "unrelated": 1}
    case = replace(case, ports=replace(case.ports, fence=lambda task: task.point == case.task.point and revisions["bound"] == 1))

    def advance():
        revisions["bound" if relevant_update else "unrelated"] += 1

    outcome = after_read(case, advance).run()
    if relevant_update:
        assert outcome.result.failure is Failure.SNAPSHOT and not outcome.result.exact_inputs
    else:
        assert outcome.result.value.exact.point == case.task.point and len(outcome.result.value.exact.rows[0].witnesses) == 2


def test_policy_change_immediately_before_handoff_withholds_exact_result():
    case = exact_case("list")
    calls = 0
    pin = case.task.authority.policy_epoch

    def check(_):
        nonlocal calls, pin
        calls += 1
        if calls == 3:
            pin += 1
        return True

    result = replace(case, ports=replace(case.ports, epoch=lambda _: pin, fence=check)).run().result
    assert result.failure is Failure.EPOCH and result.value is None and not result.exact_inputs


def test_resource_denial_at_internal_handoff_withholds_ranked_response():
    case = question_case("runbook-text")
    allowed = True
    count = 0

    def check(_):
        nonlocal allowed, count
        count += 1
        if count == 5:
            allowed = False
        return True

    def policy(*arguments):
        return allowed and case.ports.policy(*arguments)

    outcome = replace(case, ports=replace(case.ports, policy=policy, fence=check)).run()
    assert outcome.result.failure is Failure.DENIED and outcome.result.value is None
    assert outcome.audit["calls"] == 2


def test_unsafe_image_payload_is_rejected_at_integrated_evidence_admission():
    case = question_case("raster-missing")
    (lane,) = case.inputs.reads
    (artifact,) = lane.artifacts
    malformed = replace(artifact, payload=replace(artifact.payload, png=b"invalid image bytes"))
    lane = replace(lane, artifacts=(malformed,))
    outcome = replace(case, inputs=replace(case.inputs, reads=(lane,))).run()
    assert outcome.result.value is None and outcome.audit["calls"] == 1
    assert any(event.failure is Failure.RESPONSE for event in outcome.result.trace)


def test_model_repair_and_ranked_retrieval_share_the_parent_ledger():
    outcome, calls = run_draft(('{"candidate":1}', '{"candidate":"fixture unverified"}'))
    assert outcome.result.value.findings[0].value == "rev-7"
    usage = outcome.audit["charged"]
    assert calls == usage["inferences"] == 2 and usage["input_tokens"] == 60 and usage["output_tokens"] == 8
    assert usage["retrievals"] == 1 and usage["context_bytes"] > 0
    assert "fixture unverified" not in repr(outcome.result) + json.dumps(outcome.audit)


def test_failed_model_call_cannot_start_an_unreserved_repair():
    outcome, calls = run_draft(('{"candidate":1}', '{"candidate":"unused"}'), lease=replace(LEASE, inferences=1))
    assert calls == outcome.audit["charged"]["inferences"] == 1
    assert outcome.result.value is None and outcome.result.failure is Failure.RESPONSE


def test_model_reservation_is_admitted_before_any_pipeline_tool_runs():
    def cap(case):
        limits = replace(case.task.limits, resources=replace(case.task.limits.resources, inferences=1))
        return replace(case, task=replace(case.task, limits=limits))

    outcome, calls = run_draft(('{"candidate":"unused"}',), configure=cap)
    assert calls == outcome.audit["calls"] == 0
    assert outcome.result.state is State.BUDGET


def test_revocation_during_buffered_inference_invalidates_the_whole_draft():
    epoch = [None]

    def configure(case):
        epoch[0] = case.task.authority.policy_epoch
        return replace(case, ports=replace(case.ports, epoch=lambda _: epoch[0]))

    def revoke():
        epoch[0] += 1

    outcome, calls = run_draft(('{"candidate":"buffered private draft"}',), configure=configure, callback=revoke)
    assert outcome.result.failure is Failure.EPOCH and outcome.result.value is None
    assert calls == outcome.audit["charged"]["inferences"] == 1
    assert "buffered private draft" not in repr(outcome.result) + json.dumps(outcome.audit)


def test_cancellation_and_missing_team_mode_terminate_without_reading():
    case = question_case("runbook-text")
    token = Cancellation()
    token.cancel()
    cancelled = replace(case, cancel=token).run()
    assert cancelled.result.state is State.CANCELLED and cancelled.audit["calls"] == 0
    blocked = replace(case, ports=replace(case.ports, mode=Mode.TEAM)).run()
    assert blocked.result.failure is Failure.CAPABILITY and blocked.audit["calls"] == 0


def test_frozen_revocation_controls_and_fixture_output_are_sanitized(tmp_path):
    artifact = tmp_path / "report.json"
    report = execute(artifact)
    assert report["counts"]["integrated"] == report["counts"]["matched"]
    assert report["counts"]["revocation"] == report["counts"]["revocation_matched"]
    body = artifact.read_text(encoding="utf-8")
    for private in ("buffered private draft", "commit-proof-", "witness-a", "research-tenant", "fixture unverified"):
        assert private not in body
