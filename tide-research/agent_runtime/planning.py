"""The trusted registry and finite plan validation."""

from collections.abc import Callable
from dataclasses import dataclass
import heapq
import re
from types import MappingProxyType

from adaptive_planner.contracts import Outcome
from model_runtime.validation import strict_json
from multimodal_reasoning.contracts import Response
from multimodal_reasoning.report import ValidatedReport

from .contracts import (
    Capability, Condition, Descriptor, Effect, EvidenceBatch, Failure, Kind, Plan, Ref, Step, StepState,
    Stop, Task, ToolId, ToolResult, Usage,
)

_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}\Z")
_SELECTOR = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")
VALUE_TYPES = {
    Kind.EVIDENCE: EvidenceBatch, Kind.EXACT: Outcome, Kind.VERIFIED: Response, Kind.REPORT: ValidatedReport,
}
FINAL_KINDS = {Kind.EXACT, Kind.VERIFIED, Kind.REPORT}


def _named(value) -> bool:
    return isinstance(value, str) and bool(_NAME.fullmatch(value))


def _selector(value) -> bool:
    return isinstance(value, str) and bool(_SELECTOR.fullmatch(value))


@dataclass(frozen=True, slots=True)
class Registered:
    descriptor: Descriptor
    handler: Callable[..., ToolResult]


class Registry:
    def __init__(self, tools: tuple[Registered, ...]):
        entries = {}
        for tool in tools:
            d = tool.descriptor
            args = {spec.name for spec in d.inputs}
            if (not _named(d.identity.name) or type(d.identity.version) is not int or d.identity.version < 1
                    or d.identity in entries or len(args) != len(d.inputs) or len(args) > 16
                    or type(d.timeout_ms) is not int or not 1 <= d.timeout_ms <= 60_000
                    or type(d.retries) is not int or not 0 <= d.retries <= 3 or not isinstance(d.effect, Effect)
                    or not isinstance(d.output, Kind) or d.output not in VALUE_TYPES
                    or not isinstance(d.capability, Capability) or not isinstance(d.reservation, Usage)
                    or not callable(tool.handler)
                    or d.output is Kind.VERIFIED and d.capability is not Capability.VERIFY
                    or d.output is Kind.REPORT and d.capability is not Capability.REPORT):
                raise ValueError("Invalid or duplicate registered tool.")
            for spec in d.inputs:
                if (not _named(spec.name) or not isinstance(spec.kind, Kind)
                        or (spec.kind is Kind.KEY) != bool(spec.selectors)
                        or any(not _selector(value) for value in spec.selectors)):
                    raise ValueError("Invalid argument declaration.")
            entries[d.identity] = tool
        self.tools = MappingProxyType(entries)

    def resolve(self, key: ToolId) -> Registered:
        if not isinstance(key, ToolId) or not _named(key.name) or type(key.version) is not int or key.version < 1:
            raise Stop(Failure.INVALID_PLAN)
        tool = self.tools.get(key)
        if tool is None:
            raise Stop(Failure.UNKNOWN_TOOL)
        return tool


def parse_plan(payload: bytes) -> Plan:
    """Versioned JSON proposals contain only identifiers, scalars and whole-result refs."""
    try:
        if not isinstance(payload, bytes) or len(payload) > 32_768:
            raise ValueError
        data = strict_json(payload)
        if type(data) is not dict or set(data) != {"version", "steps", "final"} or type(data["steps"]) is not list:
            raise ValueError
        if type(data["version"]) is not int or data["version"] != 1 or not _named(data["final"]) or len(data["steps"]) > 64:
            raise ValueError
        steps = []
        for record in data["steps"]:
            required = {"id", "tool", "args"}
            if type(record) is not dict or not required <= set(record) <= required | {"requires", "condition"}:
                raise ValueError
            tool = record["tool"]
            if (type(tool) is not dict or set(tool) != {"name", "version"} or not _named(tool["name"])
                    or type(tool["version"]) is not int or tool["version"] < 1 or not _named(record["id"])):
                raise ValueError
            arguments = record["args"]
            if type(arguments) is not dict or len(arguments) > 16 or any(not _named(key) for key in arguments):
                raise ValueError
            bound = []
            for key, value in sorted(arguments.items()):
                if isinstance(value, dict) and set(value) == {"ref"} and _named(value["ref"]):
                    value = Ref(value["ref"])
                elif type(value) not in (str, int, bool) or (isinstance(value, str) and not _selector(value)):
                    raise ValueError
                bound.append((key, value))
            depends = record.get("requires", [])
            if type(depends) is not list or len(depends) > 64 or any(not _named(alias) for alias in depends):
                raise ValueError
            test = record.get("condition")
            if test is not None:
                if type(test) is not dict or set(test) != {"step", "when"} or not _named(test["step"]):
                    raise ValueError
                test = Condition(test["step"], StepState(test["when"]))
            steps.append(Step(record["id"], ToolId(**tool), tuple(bound), tuple(depends), test))
        return Plan(tuple(steps), data["final"], data["version"])
    except (ValueError, TypeError, RecursionError):
        raise Stop(Failure.INVALID_PLAN) from None


def check_access(task: Task, descriptor: Descriptor) -> None:
    if descriptor.effect is not Effect.READ:
        raise Stop(Failure.EFFECT)
    if not descriptor.permissions <= task.permissions or not descriptor.scope <= task.scope:
        raise Stop(Failure.DENIED)
    if not descriptor.required_capabilities <= task.capabilities or not descriptor.modalities <= task.modalities:
        raise Stop(Failure.CAPABILITY)


def validate_input(descriptor: Descriptor, inputs: dict) -> None:
    if set(inputs) != {arg.name for arg in descriptor.inputs}:
        raise Stop(Failure.INVALID)
    for arg in descriptor.inputs:
        _validate_value(arg, inputs[arg.name])


def _validate_value(arg, value) -> None:
    if arg.kind is Kind.KEY:
        valid = _selector(value) and value in arg.selectors
    elif arg.kind is Kind.INT:
        valid = type(value) is int and -(10**9) <= value <= 10**9
    elif arg.kind is Kind.BOOL:
        valid = type(value) is bool
    else:
        valid = type(value) is VALUE_TYPES[arg.kind]
    if not valid:
        raise Stop(Failure.INVALID)


def validate(
    plan: Plan, registry: Registry, task: Task, prior: dict[str, Kind],
) -> tuple[tuple[Step, Registered], Usage]:
    if (not isinstance(plan, Plan) or type(plan.version) is not int or plan.version != 1 or not 0 < len(plan.steps) <= 64
            or any(not isinstance(step, Step) or not _named(step.step_id) for step in plan.steps)
            or not _named(plan.final)):
        raise Stop(Failure.INVALID_PLAN)
    steps = {step.step_id: step for step in plan.steps}
    if len(steps) != len(plan.steps) or prior.keys() & steps.keys() or plan.final not in steps:
        raise Stop(Failure.INVALID_PLAN)
    registered = {name: registry.resolve(step.tool) for name, step in steps.items()}
    kinds = {**prior, **{name: value.descriptor.output for name, value in registered.items()}}
    if kinds[plan.final] not in FINAL_KINDS or (task.exact_query is not None and kinds[plan.final] is not Kind.EXACT):
        raise Stop(Failure.INVALID_PLAN)
    dependencies = {}
    graph = {name: [] for name in steps}
    estimated = Usage()
    for name, step in steps.items():
        descriptor = registered[name].descriptor
        check_access(task, descriptor)
        if (len(step.requires) > 64 or len(set(step.requires)) != len(step.requires)
                or any(not _named(alias) or alias not in kinds for alias in step.requires)):
            raise Stop(Failure.INVALID_PLAN)
        dep = set(step.requires)
        if step.condition is not None:
            if (not isinstance(step.condition, Condition) or not _named(step.condition.step)
                    or step.condition.step not in kinds or not isinstance(step.condition.when, StepState)
                    or step.condition.step in dep and step.condition.when is not StepState.SUCCESS):
                raise Stop(Failure.INVALID_PLAN)
            dep.add(step.condition.step)
        args = dict(step.arguments)
        if len(args) != len(step.arguments) or set(args) != {arg.name for arg in descriptor.inputs}:
            raise Stop(Failure.INVALID)
        for arg in descriptor.inputs:
            value = args[arg.name]
            if isinstance(value, Ref):
                if value.step not in step.requires or kinds[value.step] is not arg.kind:
                    raise Stop(Failure.INVALID_PLAN)
            else:
                _validate_value(arg, value)
        next_deps = dep & steps.keys()
        dependencies[name] = len(next_deps)
        for parent in next_deps:
            graph[parent].append(name)
        estimated += descriptor.reservation
    # The terminal evidence handoff is a sink. Defer it behind every other ready step.
    ready = [(name == plan.final, name) for name, count in dependencies.items() if count == 0]
    heapq.heapify(ready)
    order = []
    while ready:
        _, key = heapq.heappop(ready)
        order.append((steps[key], registered[key]))
        for child in graph[key]:
            dependencies[child] -= 1
            if dependencies[child] == 0:
                heapq.heappush(ready, (child == plan.final, child))
    if len(order) != len(steps):
        raise Stop(Failure.CYCLE)
    if graph[plan.final]:
        raise Stop(Failure.INVALID_PLAN)
    return tuple(order), estimated
