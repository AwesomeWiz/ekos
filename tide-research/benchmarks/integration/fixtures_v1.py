"""Adapters over the prior frozen experimental inputs."""

from collections.abc import Callable
from dataclasses import dataclass, replace

from adaptive_planner.contracts import Batch, Status
from adaptive_planner.planner import Planner, Registry
from adaptive_planner.synthetic import FreshFixture
from agent_runtime.contracts import Cancellation, Usage
from benchmarks.enterprise.fixtures_v1 import exact_sources, impact_case, investigation_case, task
from benchmarks.evidence_support.fixtures_v1 import cases_v1, r3_cases
from enterprise_workflows.registry import WorkflowId
from enterprise_workflows.tools import DocumentBatch, _binding
from intelligence.entry import Exact, Investigation, Lane, Ports, Question, execute


READ_LEASE = Usage(cpu_ms=16, retrievals=1, evidence_items=32, evidence_bytes=32000)


@dataclass(frozen=True)
class Case:
    task: object
    inputs: Exact | Question | Investigation
    ports: Ports
    cancel: Cancellation | None = None

    def run(self):
        return execute(self.task, self.inputs, self.ports, cancel=self.cancel)


def ports(policy):
    return Ports(policy, lambda authority: authority.policy_epoch, lambda _: True)


def exact_case(key):
    from adaptive_planner.contracts import Cost
    from adaptive_planner.synthetic import FixturePolicy

    task_ = task(f"exact-{key}")
    sources, facts = exact_sources(task_)
    read = next(source for source in sources if source.key == key)
    policy = FixturePolicy(task_.authority, task_.scope, frozenset(fact.key for fact in facts))
    planner = Planner(Registry([FreshFixture(read.reader, Cost(8, 10))]), policy)
    return Case(task_, Exact(Lane(read.query, planner, READ_LEASE)), ports(policy))


def question_case(name):
    previous = next(item for item in (*cases_v1(), *r3_cases()) if item.case_id == name)
    query = previous.request.query
    auth = query.authorization
    task_ = replace(task(name, point=query.point, scope=query.scope, auth=auth),
                    modalities=frozenset(need.modality for need in query.needs),
                    question=query.question, allow_partial=previous.request.partial_allowed)
    groups = {}
    for artifact in previous.evidence:
        groups.setdefault(artifact.base.point, []).append(artifact)
    lanes = []
    for index, (point, artifacts) in enumerate(groups.items()):
        batch = DocumentBatch(f"evidence-{index}", tuple(artifacts))
        bound, planner, lookup = _binding(replace(task_, point=point), batch, previous.policy)
        lanes.append(Lane(bound, planner, READ_LEASE, tuple(lookup.values())))
    return Case(task_, Question(previous.request, tuple(lanes)), ports(previous.policy))


def workflow_case(name):
    previous = impact_case(name) if name == "diamond" else investigation_case(name)
    return Case(previous.task, Investigation(WorkflowId(previous.workflow), previous.inputs), ports(previous.policy))


def after_read(case, callback: Callable, *, unavailable=False, omit=None):
    """Change the fixture at the retrieval boundary, with no production adapters."""
    exact = isinstance(case.inputs, Exact)
    first = case.inputs.read if exact else case.inputs.reads[0]
    old = next(iter(first.planner.registry.strategies.values()))
    if exact:
        def reader(query):
            result = old.reader(query)
            callback()
            return result

        strategy = replace(old, reader=reader)
    else:
        def script(query, targets, attempt):
            result = old.script(query, targets, attempt)
            callback()
            if unavailable:
                return Batch(failure=Status.UNAVAILABLE)
            if omit is not None:
                return Batch(tuple(e for e in result.evidence if e.evidence_id != omit))
            return result

        strategy = replace(old, script=script)
    lane = replace(first, planner=Planner(Registry([strategy]), case.ports.policy))
    inputs = Exact(lane) if exact else replace(case.inputs, reads=(lane, *case.inputs.reads[1:]))
    return replace(case, inputs=inputs)
