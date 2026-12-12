"""Route typed requests through the existing bounded execution and verification ports."""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from enum import StrEnum

from adaptive_planner.contracts import Policy, Query
from adaptive_planner.planner import Planner
from agent_runtime.contracts import (
    ApprovalPort, Argument, Cancellation, Capability, EpochPort, EvidenceBatch, Failure, Kind, Plan, Step,
    Stop, Task, ToolId, ToolResult, Usage,
)
from agent_runtime.planning import Registry
from agent_runtime.runtime import Result, Runtime, ToolContext
from agent_runtime.tools import Retrieval, Verify
from enterprise_workflows.registry import Prepared, WorkflowId
from enterprise_workflows.tools import tool
from enterprise_workflows.workflows import WORKFLOWS, WorkflowSummary, summarize
from multimodal_reasoning.contracts import Artifact, Request
from multimodal_reasoning.pipeline import Engine
from tide.model import Principal

from .inference import DraftReview, review_draft


class Mode(StrEnum):
    FIXTURE = "controlled_fixtures"
    LOCAL = "authorized_local"
    TEAM = "team_integration"


@dataclass(frozen=True, slots=True)
class Ports:
    policy: Policy
    epoch: EpochPort
    # A trusted adapter checks the relevant pinned data/coverage dependencies.
    fence: Callable[[Task], bool | None]
    approvals: ApprovalPort | None = None
    mode: Mode = Mode.FIXTURE

    def check(self, task):
        try:
            accepted = self.fence(task)
        except Exception:
            raise Stop(Failure.UNAVAILABLE) from None
        if accepted is False:
            raise Stop(Failure.SNAPSHOT)
        if accepted is not True:
            raise Stop(Failure.UNAVAILABLE)


@dataclass(frozen=True, slots=True)
class Lane:
    query: Query = field(repr=False)
    planner: Planner | Callable[[ToolContext], Planner] = field(repr=False)
    lease: Usage
    artifacts: tuple[Artifact, ...] = field(default=(), repr=False)
    required_ids: frozenset[str] | None = field(default=None, repr=False)
    approver: Principal | None = field(default=None, repr=False)
    model_backed: bool = False


@dataclass(frozen=True, slots=True)
class Exact:
    read: Lane


@dataclass(frozen=True, slots=True)
class Question:
    reasoning: Request = field(repr=False)
    reads: tuple[Lane, ...]
    verification_lease: Usage = Usage(context_bytes=32_000)
    draft: DraftReview | None = field(default=None, repr=False)


@dataclass(frozen=True, slots=True)
class Investigation:
    identity: WorkflowId
    inputs: object = field(repr=False)


@dataclass(frozen=True, slots=True)
class Execution:
    mode: Mode
    result: Result
    audit: dict = field(repr=False)
    report: WorkflowSummary | None = field(default=None, repr=False)


def _scope(task, query):
    if query.authorization != task.authority or not query.scope <= task.scope:
        raise Stop(Failure.DENIED)


def _reader(lane, task, name, *, comparative=False):
    identity = ToolId(name)
    kind = Kind.EXACT if lane.query.requires_exact else Kind.EVIDENCE
    catalog = {item.base.evidence_id: item for item in lane.artifacts}
    required = catalog.keys() if lane.required_ids is None else lane.required_ids
    if len(catalog) != len(lane.artifacts) or not required <= catalog.keys():
        raise Stop(Failure.INVALID)

    def read(context, args):
        context.authorize(lane.query.scope)
        planner = lane.planner if isinstance(lane.planner, Planner) else lane.planner(context)
        retrieve = Retrieval({"lane": (lane.query, planner, catalog)})
        left = Usage(*(cap - spent for cap, spent in zip(context.allocation.units, context.nested.units, strict=True)))
        # A comparative lane changes only its point. It shares authorization, cancellation and remaining lease.
        bound = replace(context.task, point=lane.query.point) if comparative else context.task
        child = ToolContext(bound, context.checkpoint, context.authorize, left,
                            context.remaining_ms, context.cancel, context.evidence)
        try:
            result = retrieve(child, args)
        finally:
            context.charge_nested(child.nested)
        if isinstance(result.value, EvidenceBatch):
            received = {item.base.evidence_id for item in result.value.artifacts}
            if not required <= received:
                return ToolResult(failure=Failure.INSUFFICIENT, used=result.used)
        return result

    registered = tool(task, identity, (Argument("key", Kind.KEY, frozenset({"lane"})),),
                      kind, read, modalities=frozenset(need.modality for need in lane.query.needs), reservation=lane.lease)
    descriptor = registered.descriptor
    model_right = {"model"} if lane.model_backed else set()
    registered = replace(registered, descriptor=replace(
        descriptor, approver=lane.approver, permissions=descriptor.permissions | model_right,
        required_capabilities=descriptor.required_capabilities | model_right,
    ))
    return registered, Step(name, identity, (("key", "lane"),))


def _prepare_question(task, inputs, ports):
    request = inputs.reasoning
    _scope(task, request.query)
    if request.query.requires_exact or not inputs.reads or len(inputs.reads) > 8:
        raise Stop(Failure.INVALID)
    if request.query.point != task.point:
        raise Stop(Failure.SNAPSHOT)
    requirements = {req.need: req.point if req.point is not None else task.point for req in request.requirements}
    if (len(requirements) != len(request.requirements) or set(requirements) != request.query.needs
            or len({claim.claim_id for claim in request.claims}) != len(request.claims)):
        raise Stop(Failure.INVALID)
    reads, steps = [], []
    for index, lane in enumerate(inputs.reads):
        query = lane.query
        _scope(task, query)
        if query.requires_exact or not query.needs or not query.needs <= requirements.keys():
            raise Stop(Failure.INVALID)
        if any(requirements[need] != query.point for need in query.needs) or (
            task.point is not None and query.point != task.point
        ):
            raise Stop(Failure.SNAPSHOT)
        registered, step = _reader(lane, task, f"read_{index}", comparative=query.point != task.point)
        reads.append(registered)
        steps.append(step)
    if set(requirements) != set().union(*(lane.query.needs for lane in inputs.reads)):
        raise Stop(Failure.INVALID)

    verify = Verify({"answer": request}, Engine(ports.policy))

    def verify_answer(context, _):
        if inputs.draft is None:
            return verify(context, {"key": "answer"})
        result = review_draft(context, inputs.draft, ports.check)
        if result.failure is not None:
            return result
        # Draft text is never evidence. Every requested claim still goes through R5.
        answer = verify(context, {"key": "answer"})
        return replace(answer, used=result.used)

    identity = ToolId("verify_answer")
    reservation = inputs.verification_lease
    if inputs.draft is not None:
        reservation += inputs.draft.lease
    registered = tool(task, identity, (), Kind.VERIFIED, verify_answer,
                      capability=Capability.VERIFY, reservation=reservation)
    if inputs.draft is not None:
        descriptor = registered.descriptor
        registered = replace(registered, descriptor=replace(
            descriptor, permissions=descriptor.permissions | {"model"},
            required_capabilities=descriptor.required_capabilities | {"model"},
        ))
    return Prepared(Registry((*reads, registered)),
                    Plan((*steps, Step("verify_answer", identity, (), tuple(step.step_id for step in steps))), "verify_answer"))


def _prepare(task, inputs, ports):
    if isinstance(inputs, Exact):
        lane = inputs.read
        _scope(task, lane.query)
        if not lane.query.requires_exact or lane.query.exact is None or lane.artifacts or lane.query != task.exact_query:
            raise Stop(Failure.INVALID)
        if lane.query.point is None or lane.query.point != task.point:
            raise Stop(Failure.SNAPSHOT)
        registered, step = _reader(lane, task, "fresh_exact")
        return Prepared(Registry((registered,)), Plan((step,), step.step_id))
    if task.exact_query is not None:
        raise Stop(Failure.INVALID)
    if isinstance(inputs, Question):
        return _prepare_question(task, inputs, ports)
    if isinstance(inputs, Investigation):
        try:
            definition = WORKFLOWS.definitions.get(inputs.identity)
            if definition is None:
                raise Stop(Failure.INVALID)
            if not definition.capabilities <= task.capabilities:
                raise Stop(Failure.CAPABILITY)
            if not definition.permissions <= task.permissions:
                raise Stop(Failure.DENIED)
            return WORKFLOWS.prepare(inputs.identity, task, inputs.inputs, ports.policy)
        except ValueError:
            raise Stop(Failure.INVALID) from None
    raise Stop(Failure.CAPABILITY)


def _guard(registered, ports):
    def handle(context, args):
        ports.check(context.task)
        result = registered.handler(context, args)
        try:
            ports.check(context.task)
        except Stop as error:
            return ToolResult(used=result.used if isinstance(result, ToolResult) else None, failure=error.failure)
        return result

    return replace(registered, handler=handle)


def execute(task: Task, inputs: Exact | Question | Investigation, ports: Ports, *,
            cancel: Cancellation | None = None) -> Execution:
    """Run one trusted request in a new internal-only research execution."""
    plan = None
    failure = None
    try:
        if ports.mode not in {Mode.FIXTURE, Mode.LOCAL} or not isinstance(ports.mode, Mode):
            raise Stop(Failure.CAPABILITY)
        if ports.mode is Mode.LOCAL and (
            not isinstance(inputs, Question) or (inputs.draft is None and not any(lane.model_backed for lane in inputs.reads))
        ):
            raise Stop(Failure.CAPABILITY)
        if isinstance(inputs, Exact) and task.exact_query is None:
            _scope(task, inputs.read.query)
            if inputs.read.query.point != task.point:
                raise Stop(Failure.SNAPSHOT)
            task = replace(task, exact_query=inputs.read.query)
        prepared = _prepare(task, inputs, ports)
        tools = Registry(tuple(_guard(item, ports) for item in prepared.tools.tools.values()))
        plan = prepared.plan
    except (Stop, ValueError) as error:
        tools = Registry(())
        failure = error.failure if isinstance(error, Stop) else Failure.INVALID

    def propose(*_):
        if failure is not None:
            raise Stop(failure)
        return plan

    def handoff(authorized_task, _value):
        try:
            ports.check(authorized_task)
        except Stop as error:
            return False if error.failure is Failure.SNAPSHOT else None
        return True

    runtime = Runtime(tools, ports.policy, ports.epoch, approvals=ports.approvals, dispatch=handoff)
    task = replace(task, limits=replace(task.limits, plans=min(task.limits.plans, 1)))
    result = runtime.run(task, propose, cancel=cancel)
    report = summarize(result, inputs.identity.name) if isinstance(inputs, Investigation) and result.value is not None else None
    return Execution(ports.mode, result, runtime.store.checkpoint(task.workflow_id), report)
