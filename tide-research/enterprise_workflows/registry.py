"""Versioned workflow bindings. R6 owns execution and all tool admission."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import StrEnum
from types import MappingProxyType

from adaptive_planner.contracts import Policy
from agent_runtime.contracts import Failure, Plan, Stop, Task
from agent_runtime.planning import Registry as Tools
from agent_runtime.runtime import Runtime


class Workflow(StrEnum):
    IMPACT = "engineering_impact"
    INCIDENT = "incident_investigation"
    RESEARCH = "enterprise_research"
    PROJECT = "project_intelligence"


@dataclass(frozen=True, slots=True)
class WorkflowId:
    name: Workflow
    version: int = 1


@dataclass(frozen=True, slots=True)
class Prepared:
    tools: Tools
    plan: Plan


@dataclass(frozen=True, slots=True)
class Definition:
    identity: WorkflowId
    input_type: type
    capabilities: frozenset[str]
    permissions: frozenset[str]
    evidence_requirements: tuple[str, ...]
    partial_allowed: bool
    completion_criteria: str
    compile: Callable[[Task, object, Policy], Prepared]


class Registry:
    def __init__(self, definitions: tuple[Definition, ...]):
        entries = {}
        for definition in definitions:
            identity = definition.identity
            if (identity in entries or not isinstance(identity.name, Workflow)
                    or type(identity.version) is not int or identity.version < 1):
                raise ValueError("Invalid or duplicate workflow definition.")
            entries[identity] = definition
        self.definitions = MappingProxyType(entries)

    def prepare(self, identity: WorkflowId, task: Task, inputs, policy) -> Prepared:
        if not isinstance(identity, WorkflowId) or type(identity.version) is not int:
            raise ValueError("Invalid workflow identity.")
        definition = self.definitions.get(identity)
        if definition is None or type(inputs) is not definition.input_type:
            raise ValueError("Unknown workflow version or incompatible input.")
        if task.allow_partial and not definition.partial_allowed:
            raise ValueError("The workflow does not support partial release.")
        return definition.compile(task, inputs, policy)

    def run(self, identity, task, inputs, policy, epoch, *, cancel=None, dispatch=None, local_model=False):
        prepared = self.prepare(identity, task, inputs, policy)
        runtime = Runtime(prepared.tools, policy, epoch, dispatch=dispatch)
        definition = self.definitions[identity]
        task = replace(task, limits=replace(task.limits, plans=min(task.limits.plans, 1)))

        def propose(*_):
            if local_model or not definition.capabilities <= task.capabilities:
                raise Stop(Failure.CAPABILITY)
            if not definition.permissions <= task.permissions:
                raise Stop(Failure.DENIED)
            return prepared.plan

        return runtime.run(task, propose, cancel=cancel), runtime
