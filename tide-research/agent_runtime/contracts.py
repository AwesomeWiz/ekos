"""Trusted task context, untrusted proposals and locally validated tool results."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol

from adaptive_planner.contracts import Modality, Outcome, Query
from model_runtime.contracts import Cancellation
from multimodal_reasoning.contracts import Artifact, Response
from multimodal_reasoning.report import ValidatedReport
from tide.model import AuthorizationContext, Principal, SnapshotPoint, validate_identifier


class State(StrEnum):
    CREATED = "created"
    PLANNING = "planning"
    VALIDATING = "validating"
    READY = "ready"
    RUNNING = "running"
    WAITING = "waiting_for_approval"
    VERIFYING = "verifying"
    COMPLETED = "completed"
    PARTIAL = "partial"
    ABSTAINED = "abstained"
    FAILED = "failed"
    CANCELLED = "cancelled"
    BUDGET = "budget_exhausted"


TERMINAL = frozenset({State.COMPLETED, State.PARTIAL, State.ABSTAINED, State.FAILED, State.CANCELLED, State.BUDGET})


class Failure(StrEnum):
    INVALID = "invalid_request"
    INVALID_PLAN = "invalid_plan"
    CYCLE = "dependency_cycle"
    UNKNOWN_TOOL = "unknown_tool"
    CAPABILITY = "missing_capability"
    DENIED = "authorization_denied"
    POLICY_UNAVAILABLE = "policy_unavailable"
    EPOCH = "policy_epoch_mismatch"
    SNAPSHOT = "incompatible_snapshot"
    UNAVAILABLE = "provider_unavailable"
    TIMEOUT = "timeout"
    CANCELLED = "cancelled"
    RESPONSE = "invalid_provider_response"
    INSUFFICIENT = "insufficient_evidence"
    CONFLICT = "conflicting_evidence"
    BUDGET = "budget_exhausted"
    INTERNAL = "internal_failure"
    DEPENDENCY = "dependency_failed"
    CONDITION = "condition_not_met"
    NO_PROGRESS = "no_progress"
    APPROVAL = "approval_invalid"
    EFFECT = "read_only_required"
    DISPATCH = "dispatch_denied"
    DISPATCH_UNAVAILABLE = "dispatch_unavailable"


class Stop(Exception):
    def __init__(self, failure: Failure):
        self.failure = failure
        super().__init__(failure.value)


@dataclass(frozen=True, slots=True)
class Usage:
    cpu_ms: int = 0
    retrievals: int = 0
    inferences: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    evidence_items: int = 0
    evidence_bytes: int = 0
    context_bytes: int = 0

    def __post_init__(self):
        if any(type(value) is not int or value < 0 for value in self.units):
            raise ValueError("Usage values must be bounded nonnegative integers.")

    @property
    def units(self):
        return (self.cpu_ms, self.retrievals, self.inferences, self.input_tokens, self.output_tokens,
                self.evidence_items, self.evidence_bytes, self.context_bytes)

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(*(a + b for a, b in zip(self.units, other.units, strict=True)))

    def fits(self, other: "Usage") -> bool:
        return all(a <= b for a, b in zip(self.units, other.units, strict=True))


@dataclass(frozen=True, slots=True)
class Limits:
    resources: Usage
    wall_ms: int
    plans: int = 2
    steps: int = 12
    calls: int = 16
    retries: int = 3

    def __post_init__(self):
        if not isinstance(self.resources, Usage) or any(value > 10**9 for value in self.resources.units):
            raise ValueError("Resource limit is out of range.")
        for value, cap in ((self.wall_ms, 600_000), (self.plans, 4), (self.steps, 64), (self.calls, 128), (self.retries, 32)):
            if type(value) is not int or not 0 <= value <= cap:
                raise ValueError("Invalid workflow limit.")


@dataclass(frozen=True, slots=True)
class Task:
    workflow_id: str
    agent_id: str
    authority: AuthorizationContext
    scope: frozenset[str] = field(repr=False)
    permissions: frozenset[str]
    capabilities: frozenset[str]
    modalities: frozenset[Modality]
    limits: Limits
    question: str = field(default="", repr=False)
    point: SnapshotPoint | None = None
    allow_partial: bool = False
    exact_query: Query | None = field(default=None, repr=False)

    def __post_init__(self):
        validate_identifier(self.workflow_id)
        validate_identifier(self.agent_id)
        if len(self.workflow_id) > 64 or len(self.question) > 16384:
            raise ValueError("Task exceeds the supported size.")
        if self.exact_query is not None and (
            not self.exact_query.requires_exact or self.exact_query.authorization != self.authority
            or self.exact_query.point != self.point or not self.exact_query.scope <= self.scope
        ):
            raise ValueError("Invalid trusted exact binding.")


class Kind(StrEnum):
    KEY = "selector"
    INT = "integer"
    BOOL = "boolean"
    EVIDENCE = "evidence"
    EXACT = "exact"
    VERIFIED = "verified"
    REPORT = "report"


class Capability(StrEnum):
    READ = "read"
    VERIFY = "verify"
    REPORT = "report"


class Effect(StrEnum):
    READ = "read"
    WRITE = "write"


class StepState(StrEnum):
    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass(frozen=True, order=True, slots=True)
class ToolId:
    name: str
    version: int = 1


@dataclass(frozen=True, slots=True)
class Argument:
    name: str
    kind: Kind
    selectors: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class Descriptor:
    identity: ToolId
    inputs: tuple[Argument, ...]
    output: Kind
    capability: Capability
    required_capabilities: frozenset[str]
    permissions: frozenset[str]
    scope: frozenset[str] = field(repr=False)
    modalities: frozenset[Modality]
    reservation: Usage
    timeout_ms: int
    effect: Effect = Effect.READ
    retries: int = 0
    approver: Principal | None = field(default=None, repr=False)


@dataclass(frozen=True, slots=True)
class Ref:
    step: str


Scalar = str | int | bool


@dataclass(frozen=True, slots=True)
class Condition:
    step: str
    when: StepState


@dataclass(frozen=True, slots=True)
class Step:
    step_id: str
    tool: ToolId
    arguments: tuple[tuple[str, Scalar | Ref], ...] = field(repr=False)
    requires: tuple[str, ...] = ()
    condition: Condition | None = None


@dataclass(frozen=True, slots=True)
class Plan:
    steps: tuple[Step, ...]
    final: str
    version: int = 1


@dataclass(frozen=True, slots=True)
class Feedback:
    revision: int
    failure: Failure
    completed: tuple[tuple[str, StepState], ...]  # Internal proposal aliases only.


@dataclass(frozen=True, slots=True)
class PlanningTask:
    question: str = field(repr=False)
    allow_partial: bool
    requires_exact: bool


class PlannerPort(Protocol):
    def __call__(self, task: PlanningTask, feedback: Feedback | None) -> Plan | bytes: ...


@dataclass(frozen=True, slots=True)
class EvidenceBatch:
    artifacts: tuple[Artifact, ...] = field(repr=False)


Value = EvidenceBatch | Outcome | Response | ValidatedReport


@dataclass(frozen=True, slots=True)
class ToolRequest:
    tool: ToolId
    arguments: Mapping[str, Scalar | Value] = field(repr=False)


@dataclass(frozen=True, slots=True)
class ToolResult:
    value: Value | None = field(default=None, repr=False)
    used: Usage | None = None  # Exclusive own meter. Nested debits are tracked separately.
    failure: Failure | None = None
    partial: bool = False


@dataclass(frozen=True, slots=True)
class ApprovalRequest:
    request_id: str
    operation: ToolId
    binding: str = field(repr=False)
    authority: AuthorizationContext = field(repr=False)
    approver: Principal = field(repr=False)
    expires_at: float
    parameters: tuple[tuple[str, tuple[str, Scalar]], ...] = field(default=(), repr=False)


class ApprovalStatus(StrEnum):
    APPROVED = "approved"
    DENIED = "denied"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class ApprovalDecision:
    request_id: str
    binding: str = field(repr=False)
    approver: Principal = field(repr=False)
    status: ApprovalStatus


ApprovalPort = Callable[[ApprovalRequest], ApprovalDecision | None]
DispatchPort = Callable[[Task, Value], bool]  # Fixture handoff only.
EpochPort = Callable[[AuthorizationContext], int | None]
