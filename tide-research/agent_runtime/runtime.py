"""Sequential workflow scheduler, resource ledger, and authority checks."""

from dataclasses import asdict, dataclass, field
import hashlib
import json
import secrets
from time import monotonic
from types import MappingProxyType

from adaptive_planner.contracts import Outcome, Policy, Status as RetrievalStatus
from model_runtime.contracts import Cancellation
from multimodal_reasoning.contracts import Artifact, Cells, ClaimState, Diagram, Response, Status as ReasoningStatus, Table
from multimodal_reasoning.fusion import context_bytes, normalize
from multimodal_reasoning.report import ValidatedReport, validate_report
from tide.evaluator import ExactResult
from tide.issue_evaluator import IssueCountResult, IssueListResult, IssueResolverResult

from .contracts import (
    ApprovalDecision, ApprovalPort, ApprovalRequest, ApprovalStatus, Capability, DispatchPort, EpochPort, EvidenceBatch, Failure,
    Feedback, Kind, PlannerPort, PlanningTask, Ref, State, StepState, Stop, Task, TERMINAL, ToolRequest, ToolResult, Usage, Value,
)
from .planning import Registry, VALUE_TYPES, check_access, parse_plan, validate, validate_input

_TRANSITIONS = {
    State.CREATED: {State.PLANNING},
    State.PLANNING: {State.VALIDATING},
    State.VALIDATING: {State.READY},
    State.READY: {State.RUNNING},
    State.RUNNING: {State.WAITING, State.VERIFYING},
    State.WAITING: {State.RUNNING},
    State.VERIFYING: {State.PLANNING, State.COMPLETED, State.PARTIAL},
}
_RETRY = {Failure.UNAVAILABLE, Failure.TIMEOUT}
_REPLAN = _RETRY | {Failure.INSUFFICIENT, Failure.CONFLICT, Failure.DEPENDENCY}
_STOP_NOW = {Failure.DENIED, Failure.POLICY_UNAVAILABLE, Failure.EPOCH, Failure.SNAPSHOT,
             Failure.CANCELLED, Failure.BUDGET, Failure.APPROVAL, Failure.EFFECT}
_COMPLETABLE = {ReasoningStatus.SUPPORTED, ReasoningStatus.PARTIAL, ReasoningStatus.EXACT}
_REASONING_FAILURES = {
    ReasoningStatus.DENIED: Failure.DENIED, ReasoningStatus.AUTH_UNAVAILABLE: Failure.POLICY_UNAVAILABLE,
    ReasoningStatus.UNAVAILABLE: Failure.UNAVAILABLE, ReasoningStatus.CONFLICT: Failure.CONFLICT,
    ReasoningStatus.BUDGET: Failure.BUDGET, ReasoningStatus.INSUFFICIENT: Failure.INSUFFICIENT,
    ReasoningStatus.UNSUPPORTED: Failure.RESPONSE,
}


def _digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class Event:
    state: State
    revision: int
    ordinal: int | None = None  # Untrusted proposal aliases never enter the audit projection.
    tool: str | None = None
    version: int | None = None
    outcome: StepState | None = None
    failure: Failure | None = None
    elapsed_ms: int | None = None
    reserved: Usage | None = None
    charged: Usage | None = None
    estimated: bool = False
    evidence_count: int = 0
    retry: int = 0


@dataclass(frozen=True, slots=True)
class Result:
    workflow_id: str
    state: State
    failure: Failure | None
    value: Value | None = field(default=None, repr=False)
    exact_inputs: tuple[Outcome, ...] = field(default=(), repr=False)
    trace: tuple[Event, ...] = ()
    release: str = "withheld"


@dataclass(frozen=True, slots=True)
class _Entry:
    kind: Kind
    state: StepState
    value: Value | None = field(default=None, repr=False)
    artifacts: tuple = field(default=(), repr=False)
    exact: tuple[Outcome, ...] = field(default=(), repr=False)
    fingerprint: str = field(default="", repr=False)
    failure: Failure | None = None


class _Record:
    def __init__(self, task: Task, clock, cancel: Cancellation):
        self.task, self.clock, self.cancel = task, clock, cancel
        self.deadline = clock() + task.limits.wall_ms / 1000
        self.state = State.CREATED
        self.plans = self.steps = self.calls = self.retries = 0
        self.reserved = Usage()
        self.spent = Usage()
        self.results: dict[str, _Entry] = {}
        self.seen: set[str] = set()
        self.approvals: set[str] = set()
        self.policy_reference = secrets.token_hex(12)
        self.trace = [Event(State.CREATED, 0)]

    def checkpoint(self):
        if self.cancel.cancelled:
            raise Stop(Failure.CANCELLED)
        if self.clock() >= self.deadline:
            raise Stop(Failure.BUDGET)

    def transition(self, state: State):
        if self.state in TERMINAL or state not in _TRANSITIONS.get(self.state, set()) | {
            State.FAILED, State.ABSTAINED, State.CANCELLED, State.BUDGET,
        }:
            raise ValueError("Invalid workflow transition.")
        self.state = state
        self.trace.append(Event(state, self.plans))

    def reserve(self, allocation: Usage):
        self.checkpoint()
        if self.calls >= self.task.limits.calls or not (self.spent + self.reserved + allocation).fits(self.task.limits.resources):
            raise Stop(Failure.BUDGET)
        self.calls += 1
        self.reserved = allocation

    def settle(self, usage: Usage):
        # Exclusive sequential lease. An overreport is recorded and blocks further work.
        allocation = self.reserved
        self.reserved = Usage()
        self.spent += usage
        return usage.fits(allocation) and self.spent.fits(self.task.limits.resources)


class Store:
    """Retains in-memory entries and exports a redacted audit checkpoint, without resume."""

    def __init__(self):
        self._records = {}

    def _create(self, task: Task, clock, cancel) -> _Record:
        if task.workflow_id in self._records:
            raise ValueError("A workflow identity can only be started once.")
        record = _Record(task, clock, cancel)
        self._records[task.workflow_id] = record
        return record

    def checkpoint(self, workflow_id: str) -> dict:
        r = self._records[workflow_id]
        room = Usage(*(max(0, limit - spent - reserved) for limit, spent, reserved in
                       zip(r.task.limits.resources.units, r.spent.units, r.reserved.units, strict=True)))
        return {
            "version": 1, "workflow": workflow_id, "state": r.state.value, "policy_epoch": r.task.authority.policy_epoch,
            "policy_reference": r.policy_reference,
            "plans": r.plans, "steps": r.steps, "calls": r.calls, "retries": r.retries,
            "remaining": asdict(room), "charged": asdict(r.spent),
            "records": [{"state": entry.state.value, "kind": entry.kind.value,
                         "failure": entry.failure.value if entry.failure else None,
                         "evidence_count": len(entry.artifacts), "exact_count": len(entry.exact)}
                        for entry in r.results.values()],
            "trace": [asdict(event) for event in r.trace],
        }


class ToolContext:
    """Scoped authorization and nested accounting for a single reserved call."""

    def __init__(self, task, checkpoint, authorize, allocation, remaining_ms, cancel, evidence):
        self.task, self.checkpoint, self.authorize = task, checkpoint, authorize
        self.allocation, self.remaining_ms, self.cancel = allocation, remaining_ms, cancel
        self.evidence = evidence
        self._nested = Usage()

    @property
    def nested(self):
        return self._nested

    def charge_nested(self, charge: Usage):
        self.checkpoint()
        proposed = self._nested + charge
        if not proposed.fits(self.allocation):
            raise Stop(Failure.BUDGET)
        self._nested = proposed


def _atoms(outcome):
    exact = outcome.exact
    if outcome.status is not RetrievalStatus.EXACT or type(exact) not in (
        ExactResult, IssueListResult, IssueCountResult, IssueResolverResult,
    ) or outcome.evidence:
        raise Stop(Failure.RESPONSE)
    rows = exact.evidence if isinstance(exact, IssueCountResult) else exact.rows
    return tuple(atom for row in rows for witness in row.witnesses
                 for atom in (witness if isinstance(exact, IssueResolverResult) else (witness,)))


def _merge(entries):
    artifacts, exact = {}, []
    for entry in entries:
        for artifact in entry.artifacts:
            if artifacts.setdefault(artifact.key, artifact) != artifact:
                raise Stop(Failure.RESPONSE)
        for outcome in entry.exact:
            if all(outcome is not prior for prior in exact):
                exact.append(outcome)
    return tuple(artifacts.values()), tuple(exact)


class Runtime:
    def __init__(
        self, registry: Registry, policy: Policy, epoch: EpochPort, *,
        approvals: ApprovalPort | None = None, dispatch: DispatchPort | None = None, clock=monotonic,
    ):
        self.registry, self.policy, self.epoch = registry, policy, epoch
        self.approvals, self.dispatch, self.clock = approvals, dispatch, clock
        self.store = Store()

    def _authorize(self, record: _Record, resources, facts=frozenset()):
        record.checkpoint()
        context = record.task.authority
        if not resources <= record.task.scope or any(fact.tenant != context.principal.tenant for fact in facts):
            raise Stop(Failure.DENIED)
        try:
            current = self.epoch(context)
        except Exception:
            raise Stop(Failure.POLICY_UNAVAILABLE) from None
        if type(current) is not int:
            raise Stop(Failure.POLICY_UNAVAILABLE)
        if current != context.policy_epoch:
            raise Stop(Failure.EPOCH)
        try:
            allowed = self.policy(context, resources, facts)
        except Exception:
            raise Stop(Failure.POLICY_UNAVAILABLE) from None
        if allowed is False:
            raise Stop(Failure.DENIED)
        if allowed is not True:
            raise Stop(Failure.POLICY_UNAVAILABLE)
        record.checkpoint()

    def _evidence_policy(self, record: _Record, entry: _Entry, scope: frozenset):
        resources, facts = set(), set()
        for item in entry.artifacts:
            if not isinstance(item, Artifact):
                raise Stop(Failure.RESPONSE)
            if item.base.authorization != record.task.authority:
                raise Stop(Failure.DENIED)
            if record.task.point is not None and item.base.point != record.task.point:
                raise Stop(Failure.SNAPSHOT)
            resources.update(source.resource_id for source in item.sources)
            facts.update(item.base.dependencies)
        for outcome in entry.exact:
            atoms = _atoms(outcome)
            exact = outcome.exact
            if exact.authorization != record.task.authority:
                raise Stop(Failure.DENIED)
            if record.task.point is not None and exact.point != record.task.point:
                raise Stop(Failure.SNAPSHOT)
            for atom in atoms:
                resources.update(source.resource_id for source in (atom.source, *atom.additional_sources))
                facts.add(atom.fact)
        if not resources <= scope:
            raise Stop(Failure.DENIED)
        self._authorize(record, frozenset(resources) | scope, frozenset(facts))

    def _approval(self, record, descriptor, action, ordinal, parameters):
        approver = descriptor.approver
        if approver is None:
            return
        if approver.tenant != record.task.authority.principal.tenant:
            raise Stop(Failure.APPROVAL)
        record.transition(State.WAITING)
        request = ApprovalRequest(
            secrets.token_hex(16), descriptor.identity,
            _digest((record.task.workflow_id, record.task.agent_id, asdict(record.task.authority),
                     sorted(descriptor.scope), record.task.point, record.plans, ordinal, action)),
            record.task.authority, approver, min(record.deadline, self.clock() + 30), parameters,
        )
        try:
            decision = self.approvals(request) if self.approvals else None
        except Exception:
            raise Stop(Failure.APPROVAL) from None
        record.checkpoint()
        if (not isinstance(decision, ApprovalDecision) or decision.request_id != request.request_id
                or decision.request_id in record.approvals or decision.binding != request.binding
                or decision.approver != approver or self.clock() >= request.expires_at):
            raise Stop(Failure.APPROVAL)
        record.approvals.add(decision.request_id)
        if decision.status is ApprovalStatus.CANCELLED:
            raise Stop(Failure.CANCELLED)
        if decision.status is not ApprovalStatus.APPROVED:
            raise Stop(Failure.APPROVAL)
        record.transition(State.RUNNING)

    def _admit(self, record, descriptor, value, inherited):
        kind, scope = descriptor.output, descriptor.scope
        if type(value) is not VALUE_TYPES[kind]:
            raise Stop(Failure.RESPONSE)
        artifacts = value.artifacts if kind is Kind.EVIDENCE else ()
        exact = (value,) if kind is Kind.EXACT else ()
        if len(artifacts) > 64:
            raise Stop(Failure.BUDGET)
        # Authorize before interpreting any producer payload.
        own = _Entry(kind, StepState.SUCCESS, value, artifacts, exact)
        self._evidence_policy(record, own, scope)
        for item in artifacts:
            if item.base.need.modality not in descriptor.modalities:
                raise Stop(Failure.RESPONSE)
            try:
                normalize(item)
            except Exception:
                raise Stop(Failure.RESPONSE) from None
        inputs, witnesses = _merge((*inherited, own))
        status = StepState.SUCCESS
        if kind in {Kind.VERIFIED, Kind.REPORT}:
            assessment = value.context if kind is Kind.REPORT else value
            self._check_assessment(record, assessment, inputs, witnesses)
            if kind is Kind.REPORT:
                if not any(entry.kind is Kind.VERIFIED and entry.value is assessment for entry in inherited):
                    raise Stop(Failure.RESPONSE)
                try:
                    if validate_report(value.report, assessment) != value:
                        raise ValueError
                except Exception:
                    raise Stop(Failure.RESPONSE) from None
            status = StepState.SUCCESS if assessment.status in _COMPLETABLE - {ReasoningStatus.PARTIAL} else StepState.PARTIAL
        entry = _Entry(kind, status, value, inputs, witnesses)
        self._evidence_policy(record, entry, scope)
        return entry

    @staticmethod
    def _check_assessment(record, assessment, inputs, witnesses):
        if type(assessment) is not Response or assessment.authorization != record.task.authority:
            raise Stop(Failure.DENIED)
        if record.task.point != assessment.point:
            raise Stop(Failure.SNAPSHOT)
        if assessment.exact is not None and not any(assessment.exact is outcome.exact for outcome in witnesses):
            raise Stop(Failure.RESPONSE)
        if assessment.status in {ReasoningStatus.DENIED, ReasoningStatus.AUTH_UNAVAILABLE, ReasoningStatus.BUDGET}:
            raise Stop(_REASONING_FAILURES[assessment.status])
        by_key = {item.key: item for item in inputs}
        for finding in assessment.findings:
            for citation in finding.support + finding.contradictions:
                item = by_key.get(citation.evidence_key)
                if (item is None or citation.source != item.base.source or citation.point != item.base.point
                        or not Runtime._locator(item, citation.locator)):
                    raise Stop(Failure.RESPONSE)
            if finding.value is not None and (finding.state not in {ClaimState.DIRECT, ClaimState.DERIVED} or not finding.support):
                raise Stop(Failure.RESPONSE)
            if finding.value is not None and finding.contradictions:
                raise Stop(Failure.RESPONSE)
        if assessment.status is ReasoningStatus.SUPPORTED and (
            assessment.unanswered or not assessment.findings or any(f.value is None for f in assessment.findings)
        ):
            raise Stop(Failure.RESPONSE)
        if assessment.status is ReasoningStatus.PARTIAL and (
            not assessment.unanswered or not any(f.value is not None for f in assessment.findings)
        ):
            raise Stop(Failure.RESPONSE)
        if assessment.status is ReasoningStatus.EXACT and assessment.exact is None:
            raise Stop(Failure.RESPONSE)
        if assessment.status not in _COMPLETABLE and (assessment.answer or any(f.value is not None for f in assessment.findings)):
            raise Stop(Failure.RESPONSE)

    @staticmethod
    def _locator(item, location):
        if location == item.locator:
            return True
        payload = item.payload
        if isinstance(payload, Table) and isinstance(location, Cells) and isinstance(item.locator, Cells):
            return (location.sheet == payload.sheet and (location.row is None or any(
                row.source_row == location.row for row in payload.rows
            )) and (location.column is None or any(col.name == location.column for col in payload.columns)))
        if isinstance(payload, Diagram):
            return (any(loc == location for _, loc in payload.nodes)
                    or any(edge.explicit and edge.locator == location for edge in payload.edges))
        return False

    @staticmethod
    def _volume(value):
        if isinstance(value, EvidenceBatch):
            return Usage(evidence_items=len(value.artifacts),
                         evidence_bytes=sum(context_bytes(item) + len(repr(item.key).encode()) + 128 for item in value.artifacts))
        if isinstance(value, Outcome):
            atoms = _atoms(value)
            return Usage(evidence_items=len(atoms), evidence_bytes=sum(len(repr(atom).encode()) for atom in atoms))
        return Usage()  # Responses and reports refer to charged source evidence.

    def _attempt(self, record, request, inherited, action, ordinal, retry, parameters):
        registered = self.registry.resolve(request.tool)
        descriptor = registered.descriptor
        check_access(record.task, descriptor)
        if descriptor.approver and (
            record.calls >= record.task.limits.calls
            or not (record.spent + descriptor.reservation).fits(record.task.limits.resources)
        ):
            raise Stop(Failure.BUDGET)
        artifacts, exact = _merge(inherited)
        inbound = _Entry(descriptor.output, StepState.SUCCESS, artifacts=artifacts, exact=exact)
        self._evidence_policy(record, inbound, descriptor.scope)
        self._approval(record, descriptor, action, ordinal, parameters)
        if descriptor.approver:
            self._evidence_policy(record, inbound, descriptor.scope)
        record.reserve(descriptor.reservation)
        start = self.clock()
        deadline = min(record.deadline, start + descriptor.timeout_ms / 1000)

        def checkpoint():
            record.checkpoint()
            if self.clock() >= deadline:
                raise Stop(Failure.TIMEOUT)

        def authorize(resources, facts=frozenset()):
            if not resources <= descriptor.scope:
                raise Stop(Failure.DENIED)
            checkpoint()
            self._authorize(record, resources, facts)

        context = ToolContext(record.task, checkpoint, authorize, descriptor.reservation,
                              lambda: max(0, int((deadline - self.clock()) * 1000)), record.cancel, artifacts)
        tool_result = None
        entry = _Entry(descriptor.output, StepState.FAILED)
        observed = None
        volume = Usage()
        try:
            tool_result = registered.handler(context, request.arguments)
            if (not isinstance(tool_result, ToolResult) or type(tool_result.partial) is not bool
                    or (tool_result.used is not None and not isinstance(tool_result.used, Usage))):
                raise Stop(Failure.RESPONSE)
            observed = tool_result.used
            checkpoint()
            if tool_result.failure is not None:
                if not isinstance(tool_result.failure, Failure) or tool_result.value is not None:
                    raise Stop(Failure.RESPONSE)
                raise Stop(tool_result.failure)
            entry = self._admit(record, descriptor, tool_result.value, inherited)
            volume = self._volume(entry.value)
            if tool_result.partial and entry.state is StepState.SUCCESS:
                if descriptor.output is not Kind.EVIDENCE:
                    raise Stop(Failure.RESPONSE)
                entry = _Entry(entry.kind, StepState.PARTIAL, entry.value, entry.artifacts, entry.exact)
            checkpoint()
        except Stop as error:
            entry = _Entry(descriptor.output, StepState.FAILED, failure=error.failure)
        except Exception:
            entry = _Entry(descriptor.output, StepState.FAILED, failure=Failure.INTERNAL)
        minimum = context.nested + volume
        charged = (observed + minimum) if observed is not None else Usage(*(
            max(reserved, lower) for reserved, lower in zip(descriptor.reservation.units, minimum.units, strict=True)
        ))
        if not record.settle(charged):
            entry = _Entry(descriptor.output, StepState.FAILED, failure=Failure.BUDGET)
        record.trace.append(Event(
            record.state, record.plans, ordinal, descriptor.identity.name, descriptor.identity.version, entry.state,
            entry.failure, max(0, round((self.clock() - start) * 1000)), descriptor.reservation, charged,
            observed is None, volume.evidence_items, retry,
        ))
        return _Entry(entry.kind, entry.state, entry.value, entry.artifacts, entry.exact, action, entry.failure)

    def _run_plan(self, record, order):
        for step, registered in order:
            record.checkpoint()
            descriptor = registered.descriptor
            if any(record.results[parent].state is not StepState.SUCCESS for parent in step.requires):
                record.results[step.step_id] = _Entry(descriptor.output, StepState.SKIPPED, failure=Failure.DEPENDENCY)
                record.trace.append(Event(record.state, record.plans, len(record.results), outcome=StepState.SKIPPED,
                                          failure=Failure.DEPENDENCY))
                continue
            if step.condition is not None and record.results[step.condition.step].state is not step.condition.when:
                record.results[step.step_id] = _Entry(descriptor.output, StepState.SKIPPED, failure=Failure.CONDITION)
                record.trace.append(Event(record.state, record.plans, len(record.results), outcome=StepState.SKIPPED,
                                          failure=Failure.CONDITION))
                continue
            inherited = tuple(record.results[name] for name in step.requires)
            if step.condition is not None and step.condition.step not in step.requires:
                inherited += (record.results[step.condition.step],)
            if descriptor.capability is Capability.VERIFY:
                inherited = tuple(record.results.values())
            inputs = {key: record.results[value.step].value if isinstance(value, Ref) else value for key, value in step.arguments}
            validate_input(descriptor, inputs)
            request = ToolRequest(descriptor.identity, MappingProxyType(inputs))
            binding = tuple((key, ("ref", record.results[value.step].fingerprint) if isinstance(value, Ref) else ("literal", value))
                            for key, value in sorted(step.arguments))
            action = _digest((asdict(descriptor.identity), binding))
            if action in record.seen:
                raise Stop(Failure.NO_PROGRESS)
            if record.steps >= record.task.limits.steps:
                raise Stop(Failure.BUDGET)
            record.seen.add(action)
            record.steps += 1
            ordinal = len(record.results) + 1
            for retry in range(descriptor.retries + 1):
                if retry:
                    if record.retries >= record.task.limits.retries:
                        break
                    record.retries += 1
                entry = self._attempt(record, request, inherited, action, ordinal, retry, binding)
                if entry.failure not in _RETRY:
                    break
            record.results[step.step_id] = entry
            if entry.failure in _STOP_NOW:
                raise Stop(entry.failure)

    def _finish(self, record, entry):
        self._evidence_policy(record, entry, record.task.scope)
        value = entry.value
        if isinstance(value, (Response, ValidatedReport)):
            gathered, _ = _merge(tuple(record.results.values()))
            if {item.key for item in gathered} - {item.key for item in entry.artifacts}:
                raise Stop(Failure.INSUFFICIENT)
        if isinstance(value, Outcome) and record.task.exact_query is not None:
            bound = record.task.exact_query.exact
            exact = value.exact
            if (bound is None or exact.query != bound.query or exact.snapshot_id != bound.snapshot_id
                    or getattr(exact, "mapping", None) != bound.mapping):
                raise Stop(Failure.SNAPSHOT)
        abstains = isinstance(value, Response) and value.status not in _COMPLETABLE
        if not abstains and entry.state is StepState.PARTIAL and not record.task.allow_partial:
            raise Stop(Failure.INSUFFICIENT)
        if self.dispatch is not None:
            try:
                accepted = self.dispatch(record.task, value)
            except Exception:
                raise Stop(Failure.DISPATCH_UNAVAILABLE) from None
            if accepted is False:
                raise Stop(Failure.DISPATCH)
            if accepted is not True:
                raise Stop(Failure.DISPATCH_UNAVAILABLE)
            # A fixture callback verifies the handoff contract without granting production release.
            self._evidence_policy(record, entry, record.task.scope)
        if abstains:
            record.transition(State.ABSTAINED)
            return Result(record.task.workflow_id, record.state, _REASONING_FAILURES.get(value.status, Failure.INSUFFICIENT),
                          value, entry.exact, tuple(record.trace), "internal_only")
        record.transition(State.PARTIAL if entry.state is StepState.PARTIAL else State.COMPLETED)
        return Result(record.task.workflow_id, record.state, None, value, entry.exact, tuple(record.trace), "internal_only")

    def run(self, task: Task, planner: PlannerPort, *, cancel: Cancellation | None = None) -> Result:
        record = self.store._create(task, self.clock, cancel or Cancellation())
        planning_task = PlanningTask(task.question, task.allow_partial, task.exact_query is not None)
        feedback = None
        try:
            self._authorize(record, task.scope, frozenset())
            while True:
                record.checkpoint()
                if record.plans >= task.limits.plans:
                    raise Stop(Failure.BUDGET)
                record.plans += 1
                record.transition(State.PLANNING)
                proposed = planner(planning_task, feedback)
                record.checkpoint()
                record.transition(State.VALIDATING)
                if isinstance(proposed, bytes):
                    proposed = parse_plan(proposed)
                order, estimate = validate(proposed, self.registry, task, {k: entry.kind for k, entry in record.results.items()})
                if (len(order) + record.steps > task.limits.steps or len(order) + record.calls > task.limits.calls
                        or not (record.spent + estimate).fits(task.limits.resources)):
                    raise Stop(Failure.BUDGET)
                record.transition(State.READY)
                record.transition(State.RUNNING)
                before = record.calls
                self._run_plan(record, order)
                record.transition(State.VERIFYING)
                final = record.results[proposed.final]
                reason = final.failure
                if isinstance(final.value, Response):
                    reason = _REASONING_FAILURES.get(final.value.status)
                    if final.value.status is ReasoningStatus.PARTIAL:
                        reason = Failure.INSUFFICIENT
                if record.calls == before and feedback is not None:
                    raise Stop(Failure.NO_PROGRESS)
                if reason in _REPLAN and record.plans < task.limits.plans:
                    feedback = Feedback(record.plans, reason, tuple((id_, r.state) for id_, r in record.results.items()))
                    continue
                if final.value is None:
                    raise Stop(reason or Failure.INSUFFICIENT)
                return self._finish(record, final)
        except Stop as error:
            failure = error.failure
        except Exception:
            failure = Failure.INTERNAL
        state = {Failure.CANCELLED: State.CANCELLED, Failure.BUDGET: State.BUDGET,
                 Failure.INSUFFICIENT: State.ABSTAINED, Failure.CONFLICT: State.ABSTAINED,
                 Failure.NO_PROGRESS: State.ABSTAINED, Failure.APPROVAL: State.ABSTAINED}.get(failure, State.FAILED)
        if record.state not in TERMINAL:
            record.transition(state)
        record.trace.append(Event(record.state, record.plans, failure=failure))
        return Result(task.workflow_id, record.state, failure, trace=tuple(record.trace))
