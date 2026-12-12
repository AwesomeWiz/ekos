"""Independent authorization over the packet's pinned policy view.

Rules implemented (TIDE §6.2/§11 and proposed contract C-06):

* Default deny: a resource is readable only if explicitly granted.
* Explicit deny precedence: a denied resource is unreadable even when granted.
* Every required resource of a fact must be readable: the fact's own resource,
  its primary source version's resource, any additional resources, and every
  additional source version's resource.
* Combining decisions for one fact: any definitive DENY excludes the fact;
  otherwise any INDETERMINATE decision makes the read unavailable (C-06: "A
  required indeterminate decision yields unavailable unless another required
  decision definitively excludes the atom").
* Tenant equality is enforced by visibility (fact tenant vs principal tenant).

AT01 packet v1 expresses policy as principal-level grant and deny lists only. It
cannot express roles or indeterminate decisions; INDETERMINATE exists so callers
and future packet versions can represent policy outages without a code change.
"""

from dataclasses import dataclass
from enum import Enum

from .identity import Principal
from .schema import FactRecord, Packet


class Decision(Enum):
    ALLOW = "allow"
    DENY = "deny"
    INDETERMINATE = "indeterminate"


@dataclass(frozen=True, slots=True)
class PinnedPolicy:
    """A policy view pinned to one principal and one policy epoch."""

    principal: Principal
    policy_epoch: int
    read_grants: frozenset[str]
    read_denies: frozenset[str]

    def decide(self, principal: Principal, resource: str) -> Decision:
        if principal != self.principal:
            # The view was pinned for a different principal; using it would be a programming error.
            raise ValueError("policy view is pinned to a different principal")
        if resource in self.read_denies:
            return Decision.DENY
        if resource in self.read_grants:
            return Decision.ALLOW
        return Decision.DENY


def pin_policy(packet: Packet) -> PinnedPolicy | None:
    """Return the packet's pinned policy view, or None when no view is available."""
    if packet.policy is None:
        return None
    return PinnedPolicy(packet.principal, packet.policy_epoch, packet.policy.read_grants, packet.policy.read_denies)


def required_resources(fact: FactRecord) -> frozenset[str]:
    return frozenset((
        fact.resource_id,
        fact.source.resource_id,
        *fact.additional_resources,
        *(source.resource_id for source in fact.additional_sources),
    ))


def combine(decisions: list[Decision] | tuple[Decision, ...]) -> Decision:
    """Combine required per-resource decisions. An empty requirement set is denied (default deny)."""
    if not decisions or Decision.DENY in decisions:
        return Decision.DENY
    if Decision.INDETERMINATE in decisions:
        return Decision.INDETERMINATE
    return Decision.ALLOW


def fact_decision(policy: PinnedPolicy, principal: Principal, fact: FactRecord) -> Decision:
    return combine([policy.decide(principal, resource) for resource in sorted(required_resources(fact))])
