"""Optional integration with Abhishikth's R8 packages, revision bedaa51."""

from dataclasses import dataclass

from adaptive_planner.contracts import Batch, Capability, Cost, Estimate, Intent, Reasoning, Route, Status
from intelligence.entry import Ports
from tide.model import EvaluationFailure
from tide.resolver import PinnedRead


def workflow_ports(pin: PinnedRead, task, *, approvals=None) -> Ports:
    """Bind one trusted workflow to its authority, initial capability ceiling and scope."""
    def policy(context, resources, facts):
        return pin.authorize(context, resources, facts, scope=task.scope)

    def fence(current):
        return (current.workflow_id == task.workflow_id and current.agent_id == task.agent_id
                and current.authority == task.authority and current.scope <= task.scope
                and current.permissions <= task.permissions and current.capabilities <= task.capabilities
                and pin.fence(current))

    return Ports(policy, pin.epoch, fence, approvals=approvals)


@dataclass(frozen=True, slots=True)
class PinnedExact:
    pin: PinnedRead
    allocation: Cost
    capability = Capability(Route.FRESH.value, Route.FRESH, frozenset(Intent),
                            reasoning=frozenset(Reasoning), historical=True)

    def estimate(self, query):
        return Estimate(self.allocation, 1000)

    def execute(self, query, targets, attempt):
        attempt.checkpoint()
        binding = query.exact
        if binding is None or query.authorization != self.pin.context:
            return Batch(failure=Status.UNAVAILABLE)
        result = self.pin.exact(binding.query, query.point, binding.snapshot_id, binding.mapping, scope=query.scope)
        attempt.checkpoint()
        if isinstance(result, EvaluationFailure):
            return Batch(failure=Status.MISSING if result.status == "insufficient_data" else Status.UNAVAILABLE)
        return Batch(exact=result)
