from dataclasses import replace
import json

import pytest

from agent_runtime.contracts import (
    ApprovalDecision, ApprovalStatus, Cancellation, Condition, EvidenceBatch, Failure, Plan, PlanningTask, Ref, State,
    StepState, Stop, ToolResult, Usage,
)
from agent_runtime.planning import Registered, Registry, parse_plan
from agent_runtime.runtime import Runtime
from adaptive_planner.contracts import Modality
from benchmarks.agents.fixtures_v1 import READ, REPORT, VERIFY_ONE, investigation, project, step
from benchmarks.agents.scenarios_v1 import change_tool, scenario
from multimodal_reasoning.contracts import DiagramLocation
from multimodal_reasoning.report import validate_report
from tide.model import Principal


def runtime(demo, **options):
    return Runtime(demo.registry, demo.policy, lambda authority: authority.policy_epoch, **options)


def test_parse_plan_accepts_versioned_scalar_and_whole_result_refs():
    raw = b'{"version":1,"final":"answer","steps":[{"id":"links","tool":{"name":"retrieve","version":1},"args":{"key":"edges"}},{"id":"answer","tool":{"name":"verify_one","version":1},"args":{"key":"case","first":{"ref":"links"}},"requires":["links"]}]}'
    demo = investigation("dependency")
    plan = parse_plan(raw)
    assert ("first", Ref("links")) in plan.steps[1].arguments
    def propose(task, _):
        assert task == PlanningTask(demo.task.question, False, False)
        return raw

    result = runtime(demo).run(demo.task, propose)
    assert result.state is State.COMPLETED and result.release == "internal_only"


@pytest.mark.parametrize("payload", [
    b'{"version":1,"version":1,"steps":[],"final":"a"}',
    b'{"version":2,"steps":[],"final":"a"}',
    b'{"version":1,"steps":[{"id":"a","tool":{"name":"retrieve","version":1},"args":{"key":"https://example.invalid"}}],"final":"a"}',
    b'{"version":1,"steps":[{"id":"a","tool":{"name":"retrieve","version":1},"args":{"key":{"expression":"code"}}}],"final":"a"}',
    b'{"version":1,"steps":[],"final":"a","approval":"approved"}',
    b" " * 33000,
], ids=("duplicate-key", "future-version", "url-selector", "expression", "approval", "size-limit"))
def test_untrusted_plan_json_rejects_unbounded_or_executable_inputs(payload):
    with pytest.raises(Stop, match="invalid_plan"):
        parse_plan(payload)


def test_registry_rejects_duplicate_or_invalid_descriptors():
    demo = investigation("dependency")
    tool = demo.registry.resolve(READ)
    with pytest.raises(ValueError, match="duplicate"):
        Registry((tool, tool))
    with pytest.raises(ValueError, match="registered"):
        Registry((Registered(replace(tool.descriptor, timeout_ms=0), tool.handler),))


def test_scheduler_orders_ready_steps_and_rechecks_all_counterevidence():
    demo = investigation("conflict")
    original = demo.plan.steps
    plan = Plan(tuple(reversed(original)), "answer")
    first = runtime(demo).run(demo.task, lambda *_: plan)
    second = runtime(demo).run(demo.task, lambda *_: demo.plan)
    project_state = lambda outcome: [(e.tool, e.outcome) for e in outcome.trace if e.tool]
    assert project_state(first) == project_state(second)
    result, _ = scenario("ignore-counterevidence").run()
    assert result.state is State.ABSTAINED and result.failure is Failure.CONFLICT
    assert {c.evidence_key[4] for finding in result.value.findings for c in finding.contradictions} == {"memo", "runbook"}


def test_condition_can_skip_branch_without_invoking_its_tool():
    demo = investigation("knowledge")
    primary, verify, follow, finish = demo.plan.steps
    conditional = replace(follow, condition=Condition(verify.step_id, StepState.SUCCESS))
    plan = Plan((primary, verify, conditional, finish), finish.step_id)
    scheduler = runtime(demo)
    result = scheduler.run(demo.task, lambda *_: plan)
    assert result.state is State.FAILED and result.failure is Failure.DEPENDENCY
    assert scheduler.store.checkpoint(demo.task.workflow_id)["calls"] == 2
    assert [e.failure for e in result.trace if e.outcome is StepState.SKIPPED] == [Failure.CONDITION, Failure.DEPENDENCY]


def test_terminal_state_and_store_prevent_resuming_an_existing_workflow():
    demo = investigation("dependency")
    engine = runtime(demo)
    result = engine.run(demo.task, lambda *_: demo.plan)
    assert result.state is State.COMPLETED
    with pytest.raises(ValueError, match="only be started once"):
        engine.run(demo.task, lambda *_: demo.plan)
    record = engine.store._records[demo.task.workflow_id]
    with pytest.raises(ValueError, match="Invalid workflow transition"):
        record.transition(State.RUNNING)


def test_checkpoint_projection_contains_counts_but_excludes_source_and_proposal_text(caplog):
    demo = investigation("dependency")
    fake_alias = "PrivateProposalAlias"
    first, second = demo.plan.steps
    revised = Plan((replace(first, step_id=fake_alias), replace(
        second, requires=(fake_alias,), arguments=(("key", "case"), ("first", Ref(fake_alias))),
    )), "answer")
    engine = runtime(demo)
    result = engine.run(replace(demo.task, question="Private workflow prompt"), lambda *_: revised)
    assert result.state is State.COMPLETED
    checkpoint = json.dumps(engine.store.checkpoint(demo.task.workflow_id))
    assert "policy_reference" in checkpoint and '"evidence_count": 2' in checkpoint
    for private in (fake_alias, "Private workflow prompt", "edge-a", "edge-b", "fixture-tenant", "github:r5"):
        assert private not in checkpoint + repr(result) + caplog.text


def test_actual_budget_debits_failed_retry_and_nested_retrievals():
    case = scenario("timeout-retried")
    result, engine = case.run()
    cp = engine.store.checkpoint(case.demo.task.workflow_id)
    assert result.state is State.COMPLETED
    assert cp["calls"] == 3 and cp["retries"] == 1 and cp["charged"]["retrievals"] == 2
    assert any(e.failure is Failure.TIMEOUT and e.estimated for e in result.trace)
    assert all(e.charged.fits(e.reserved) for e in result.trace if e.charged)


def test_nested_budget_has_no_reset_and_stops_before_excess_work():
    demo = investigation("dependency")
    calls = []

    def nested(context, _):
        context.charge_nested(Usage(retrievals=1))
        calls.append("first")
        context.charge_nested(Usage(retrievals=1))
        calls.append("second")
        return ToolResult(EvidenceBatch(()))

    demo = change_tool(demo, handler=nested)
    result = runtime(demo).run(demo.task, lambda *_: demo.plan)
    assert result.state is State.BUDGET and calls == ["first"]


def test_timeout_with_late_success_withholds_result_and_preserves_reservation():
    demo = investigation("dependency")
    now = [1.0]
    original = demo.registry.resolve(READ).handler

    def late(context, args):
        value = original(context, args)
        now[0] += 0.6
        return value

    demo = change_tool(demo, handler=late)
    engine = runtime(demo, clock=lambda: now[0])
    result = engine.run(demo.task, lambda *_: demo.plan)
    assert result.failure is Failure.DEPENDENCY
    assert any(e.failure is Failure.TIMEOUT and e.charged.retrievals == 1 for e in result.trace)
    assert not result.value


def test_retry_does_not_repeat_deterministic_failure_or_denial():
    for failure, expected in ((Failure.INVALID, Failure.DEPENDENCY), (Failure.DENIED, Failure.DENIED)):
        demo = investigation("dependency")
        demo = change_tool(demo, descriptor={"retries": 3}, handler=lambda *_: ToolResult(failure=failure))
        engine = runtime(demo)
        result = engine.run(demo.task, lambda *_: demo.plan)
        cp = engine.store.checkpoint(demo.task.workflow_id)
        assert result.failure is expected and cp["retries"] == 0 and cp["calls"] == 1


def test_revocation_and_stale_epoch_prevent_dependent_execution():
    demo = investigation("dependency")
    state = {"epoch": demo.task.authority.policy_epoch}
    original = demo.registry.resolve(READ).handler

    def changed(context, args):
        result = original(context, args)
        state["epoch"] += 1
        return result

    demo = change_tool(demo, handler=changed)
    engine = Runtime(demo.registry, demo.policy, lambda _: state["epoch"])
    result = engine.run(demo.task, lambda *_: demo.plan)
    assert result.failure is Failure.EPOCH and engine.store.checkpoint(demo.task.workflow_id)["calls"] == 1


def test_authority_cannot_escape_scope_via_nested_tool_request():
    demo = investigation("dependency")

    def out_of_scope(context, _):
        context.authorize(frozenset({"private-canary"}))
        pytest.fail("nested access unexpectedly authorized")

    demo = change_tool(demo, handler=out_of_scope)
    outcome = runtime(demo).run(demo.task, lambda *_: demo.plan)
    assert outcome.failure is Failure.DENIED and "private-canary" not in repr(outcome)


def test_approval_expiry_modification_cancellation_and_replay():
    assert scenario("approval-altered").run()[0].failure is Failure.APPROVAL
    assert scenario("approval-replay").run()[0].failure is Failure.APPROVAL
    demo = investigation("dependency")
    supervisor = Principal(demo.task.authority.principal.tenant, "fixture-supervisor")
    demo = replace(change_tool(demo, descriptor={"approver": supervisor}),
                   task=replace(demo.task, limits=replace(demo.task.limits, wall_ms=60000)))
    now = [1.0]

    def expire(challenge):
        assert challenge.parameters == (("key", ("literal", "edges")),)
        now[0] = challenge.expires_at + 1
        return ApprovalDecision(challenge.request_id, challenge.binding, supervisor, ApprovalStatus.APPROVED)

    result = runtime(demo, clock=lambda: now[0], approvals=expire).run(demo.task, lambda *_: demo.plan)
    assert result.failure is Failure.APPROVAL and "[edges]" not in repr(result)
    cancelled = runtime(demo, approvals=lambda q: ApprovalDecision(
        q.request_id, q.binding, supervisor, ApprovalStatus.CANCELLED,
    )).run(demo.task, lambda *_: demo.plan)
    assert cancelled.state is State.CANCELLED


def test_exact_and_report_retain_complete_native_witnesses():
    demo = project(True)
    result = runtime(demo).run(demo.task, lambda *_: demo.plan)
    outcome = result.exact_inputs[0]
    assert result.value is outcome and len(outcome.exact.evidence[0].witnesses) == 2
    case = project()
    report = runtime(case).run(case.task, lambda *_: case.plan)
    assert report.state is State.COMPLETED and len(report.exact_inputs) == 2
    assert {finding.claim_id for finding in report.value.findings} == {"issue-count", "owner-count"}


def test_citations_cannot_fabricate_locations_for_authorized_source():
    demo = investigation("dependency")
    original = demo.registry.resolve(VERIFY_ONE).handler

    def changed(context, args):
        result = original(context, args)
        finding = result.value.findings[0]
        spoof = replace(finding.support[0], locator=DiagramLocation(12, "inaccessible-location"))
        return replace(result, value=replace(result.value, findings=(replace(finding, support=(spoof,)),)))

    altered = change_tool(demo, VERIFY_ONE, handler=changed)
    result = runtime(altered).run(altered.task, lambda *_: altered.plan)
    assert result.failure is Failure.RESPONSE and result.value is None


def test_admission_rejects_output_modality_outside_the_tool_descriptor():
    demo = investigation("dependency")
    altered = change_tool(demo, descriptor={"modalities": frozenset({Modality.TABLE})})
    task = replace(altered.task, modalities=altered.task.modalities | {Modality.TABLE})
    result = runtime(altered).run(task, lambda *_: altered.plan)
    assert result.failure is Failure.DEPENDENCY and result.value is None
    assert [event.failure for event in result.trace if event.tool == READ.name] == [Failure.RESPONSE]


def test_report_cannot_replace_the_verified_result():
    demo = project()
    original = demo.registry.resolve(REPORT).handler

    def substitute(context, args):
        report = original(context, args)
        copied = replace(report.value.context)
        return replace(report, value=validate_report(report.value.report, copied))

    demo = change_tool(demo, REPORT, handler=substitute)
    result = runtime(demo).run(demo.task, lambda *_: demo.plan)
    assert result.failure is Failure.RESPONSE and result.value is None


def test_dispatch_denial_suppresses_counterevidence():
    demo = investigation("conflict")
    result = runtime(demo, dispatch=lambda *_: False).run(demo.task, lambda *_: demo.plan)
    assert result.failure is Failure.DISPATCH and result.value is None


def test_cancellation_after_a_provider_returns_stops_all_dependent_calls():
    demo = investigation("dependency")
    cancel = Cancellation()
    original = demo.registry.resolve(READ).handler

    def cancelled(context, args):
        value = original(context, args)
        cancel.cancel()
        return value

    demo = change_tool(demo, handler=cancelled)
    result = runtime(demo).run(demo.task, lambda *_: demo.plan, cancel=cancel)
    assert result.state is State.CANCELLED and result.value is None
