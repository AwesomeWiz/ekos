"""Shared test helpers for D4.3 M3 (hypotheses and metamorphic properties). Test-only; hand-written.

Worlds reuse the D4.1 seeded v1 worlds (``test_authz_properties_v1._world``):
their v1 grants and denies become direct user rules, and one complete scope
lists every resource the packet mentions plus ``ELSEWHERE`` (a resource no fact
needs). Some worlds also hold a coverage gap (``scope:gap``, coverage unknown)
or a separately listed lease scope (``scope:lease``) for expiry transitions.
"""

import copy
import random

from builders import p14_interpretation_a
from builders_v2 import bindings_raw, data_packet, never, resources_of, rule, scope, user_rules, view_raw
from test_authz_properties_v1 import _world
from tide_oracle.bindings_v2 import parse_resource_bindings
from tide_oracle.compiler_v2 import compile_packet_v2
from tide_oracle.policy_v2 import decide, parse_policy_view
from tide_oracle.transitions_v2 import ChangeKind, TransitionInput, assess_policy_transition

ELSEWHERE = "acl:elsewhere"
MEMBERSHIP = ("open_high_priority", "count_open_high_priority")
PURE = {"grant": ChangeKind.GRANT, "revoke": ChangeKind.REVOKE, "loss": ChangeKind.COVERAGE_LOSS,
        "restore": ChangeKind.COVERAGE_RESTORE}


def always(_scope):
    return True


def lease_expired(item):
    return item.scope_id == "scope:lease"


def bindings(packet_dict):
    return parse_resource_bindings(bindings_raw(packet_dict), packet_dict["tenant"])


def compile_view(packet_dict, raw, *, expired=never):
    view = parse_policy_view(raw)
    return compile_packet_v2(data_packet(packet_dict, view.policy_epoch), view, bindings(packet_dict), expired=expired)


def evidence_key(compiled):
    """Everything a compilation says, except the two stamps that only name the policy epoch (and the size, whose
    byte count includes them)."""
    data = copy.deepcopy(compiled.evidence.to_dict())
    if data["bundle"] is not None:
        del data["bundle"]["epochs"]["policy"], data["bundle"]["context"]["policy_epoch"], data["bundle"]["size"]
    return data


def status(compiled):
    return compiled.evidence.status.value


def assess(packet_dict, before_raw, after_raw, transition=TransitionInput(never, never), *, scope_name="packet"):
    before = parse_policy_view(before_raw)
    compiled = compile_view(packet_dict, before_raw, expired=transition.expired_before)
    return assess_policy_transition(compiled, data_packet(packet_dict, before.policy_epoch), bindings(packet_dict),
                                    before, parse_policy_view(after_raw), transition, scope=scope_name)


def readings(template, packet_dict):
    """P-14 stays unresolved: membership worlds are checked under interpretation B (the oracle's provisional
    default, the unmodified packet) and interpretation A (``builders.p14_interpretation_a``), independently."""
    if template in MEMBERSHIP:
        return [("B", packet_dict), ("A", p14_interpretation_a(packet_dict))]
    return [("-", packet_dict)]


def seeded_world(template, seed, suite):
    _, packet_dict = _world(template, seed)
    rng = random.Random(f"{suite}/{template}/{seed}")
    everything = [*resources_of(packet_dict), ELSEWHERE]
    gap = rng.sample(everything, rng.randrange(1, 3)) if rng.random() < 0.35 else []
    scopes = [scope([r for r in everything if r not in gap])]
    if gap:
        scopes.append(scope(gap, "scope:gap", coverage="unknown"))
    return packet_dict, rng, view_raw(packet_dict, rules=user_rules(packet_dict), scopes=scopes)


def decisions(raw, expired=never):
    view = parse_policy_view(raw)
    return {resource: decide(view, view.principal, resource, expired=expired)
            for item in view.scopes for resource in item.resource_ids}


def pure_transition(raw, packet_dict, rng, kind):
    """A candidate transition of one kind (epoch advanced). The caller keeps it only if ``diff_views`` reports
    exactly that kind of change: purity is judged on decisions, never on the edit that produced them."""
    after = copy.deepcopy(raw)
    after["policy_epoch"] += 1
    decided = decisions(raw)
    tenant, principal = packet_dict["tenant"], packet_dict["principal_id"]
    allowed = {item["resource_id"] for item in raw["rules"] if item["effect"] == "allow"}
    denied = {item["resource_id"] for item in raw["rules"] if item["effect"] == "deny"}
    gapped = {r for item in raw["scopes"] if item["scope_id"] == "scope:gap" for r in item["resource_ids"]}
    certified = sorted(r for r, decision in decided.items() if decision.value != "indeterminate")
    if kind == "grant":
        pool = sorted(r for r, decision in decided.items() if decision.value == "deny")
        if not pool:
            return None
        for resource in rng.sample(pool, min(len(pool), rng.randrange(1, 4))):
            after["rules"] = [x for x in after["rules"] if not (x["resource_id"] == resource and x["effect"] == "deny")]
            if resource not in allowed:
                after["rules"].append(rule("allow", resource, principal, tenant=tenant))
    elif kind == "revoke":
        pool = sorted(r for r, decision in decided.items() if decision.value == "allow")
        if not pool:
            return None
        for resource in rng.sample(pool, min(len(pool), rng.randrange(1, 4))):
            if rng.random() < 0.5:
                after["rules"] = [x for x in after["rules"] if x["resource_id"] != resource]
            elif resource not in denied:
                after["rules"].append(rule("deny", resource, principal, tenant=tenant))
    elif kind == "loss":
        lost = set(rng.sample(certified, min(len(certified), rng.randrange(1, 3))))
        everything = sorted(set(certified) | gapped)
        after["scopes"] = [scope([r for r in everything if r not in lost | gapped]),
                           scope(sorted(lost | gapped), "scope:gap", coverage="unknown")]
    else:
        if not gapped:
            return None
        after["scopes"] = [scope(sorted(set(certified) | gapped))]
    return after
