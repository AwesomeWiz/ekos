"""Run against the pinned R8 research tree. All source and ACL inputs are fixtures."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event

import pytest

from adaptive_planner.contracts import Cost
from adaptive_planner.planner import Planner, Registry
from benchmarks.integration.fixtures_v1 import exact_case
from intelligence.entry import Exact
from tide.policy import ReadRule, TenantPolicy
from tide.r8 import PinnedExact, workflow_ports
from tide.resolver import EvidenceResolver


def wired_case(key):
    case = exact_case(key)
    task = case.task
    subject = task.authority.principal
    owner = EvidenceResolver(subject.tenant)
    lane = case.inputs.read
    view = next(iter(lane.planner.registry.strategies.values())).reader(lane.query)
    owner.replace_snapshots(0, (view,))
    policy = TenantPolicy(subject.tenant, frozenset(), frozenset(
        ReadRule(resource, subject.principal_id, False, True) for resource in task.scope))
    owner.replace_policy(0, policy)
    pin = owner.pin(subject)
    task = replace(task, authority=pin.context)
    ports = workflow_ports(pin, task)
    planner = Planner(Registry([PinnedExact(pin, Cost(8, 10))]), ports.policy)
    lane = replace(lane, query=replace(lane.query, authorization=pin.context), planner=planner)
    return replace(case, task=task, ports=ports, inputs=Exact(lane)), owner


@pytest.mark.parametrize("key", ["owners", "list", "count", "resolvers"])
def test_native_witnesses_through_real_scheduler(key):
    case, _ = wired_case(key)
    result = case.run().result
    expected = exact_case(key).run().result.value.exact
    assert result.release == "internal_only"
    assert result.value.exact == replace(expected, authorization=case.task.authority)


def test_concurrent_policy_withdrawal_during_exact_tool_execution():
    case, owner = wired_case("owners")
    started, resume = Event(), Event()
    lane = case.inputs.read
    def planner(context):
        started.set()
        assert resume.wait(5)
        return lane.planner

    case = replace(case, inputs=Exact(replace(lane, planner=planner)))
    with ThreadPoolExecutor() as pool:
        pending = pool.submit(case.run)
        assert started.wait(5)
        owner.replace_policy(1, None)
        resume.set()
        result = pending.result(timeout=5).result
    assert result.release == "withheld" and result.value is None and not result.exact_inputs
