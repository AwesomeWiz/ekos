"""Replay trusted AT01 grants into a fresh local Antony authority per checkpoint."""

from tide.model import EvaluationFailure, Principal
from tide.policy import ReadRule, TenantPolicy
from tide.resolver import EvidenceResolver


def acquire(packet):
    rules = packet["policy"]
    if rules is None:
        return EvaluationFailure("unavailable")
    principal = Principal(packet["tenant"], packet["principal_id"])
    acl = frozenset(ReadRule(resource, principal.principal_id, False, allow)
                    for allow, field in ((True, "read_grants"), (False, "read_denies"))
                    for resource in rules[field])
    resolver = EvidenceResolver(principal.tenant)
    # Advance a fresh local authority to this neutral fixture's policy checkpoint.
    for epoch in range(packet["policy_epoch"] - 1):
        resolver.replace_policy(epoch, None)
    resolver.replace_policy(packet["policy_epoch"] - 1, TenantPolicy(principal.tenant, frozenset(), acl))
    pin = resolver.pin(principal)
    return pin.context, lambda context, resource: pin.authorize(context, frozenset({resource}), frozenset())
