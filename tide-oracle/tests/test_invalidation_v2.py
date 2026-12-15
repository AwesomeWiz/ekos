"""Policy-view change assessment (D4.2b): hand-labelled cases and a confirmation property.

Every ``unaffected`` verdict is confirmed against a fresh independent v2
evaluation and compilation under the later view: same status, same payload,
same rows and witnesses. ``reevaluate`` is always safe and needs no
confirmation; its non-vacuity is counted.
"""

import copy
import random

import pytest

from builders import owner, scenario
from builders_v2 import (bindings_raw, data_packet, membership, never, resources_of, rule, scope, v2_inputs,
                         view_raw)
from test_authz_properties_v1 import SEEDS, TEMPLATES, _world
from test_evaluate_v2_properties import _through_roles
from tide_oracle.bindings_v2 import parse_resource_bindings
from tide_oracle.compiler_v2 import compile_packet_v2
from tide_oracle.invalidation import Verdict
from tide_oracle.invalidation_v2 import assess_policy_v2
from tide_oracle.policy_v2 import parse_policy_view

SUITE = "tide-oracle-invalidation-v2-draft"
READER, AUDITOR = "role:reader", "role:auditor"
WORLD = scenario("service_owners", [owner("o1", "user:alice"), owner("o2", "user:bob")],
                 extra_facts=[owner("o3", "user:carol")])  # o3 exists but is never granted below


def _base_raw(**overrides):
    granted = [r for r in resources_of(WORLD) if "o3" not in r]
    settings = {"rules": [rule("allow", r, READER, kind="role") for r in granted]
                + [rule("deny", "acl:o2", AUDITOR, kind="role")],
                "memberships": [membership(READER), membership(AUDITOR)]}
    settings.update(overrides)
    return view_raw(WORLD, **settings)


def _compile(raw, packet_dict=WORLD):
    view = parse_policy_view(raw)
    bindings = parse_resource_bindings(bindings_raw(packet_dict), packet_dict["tenant"])
    packet = data_packet(packet_dict, view.policy_epoch)
    return compile_packet_v2(packet, view, bindings, expired=never).evidence, view


def _assess(before_raw, after_raw, expired_after=never):
    compiled, before = _compile(before_raw)
    assert compiled.bundle is not None
    return assess_policy_v2(compiled.bundle, before, parse_policy_view(after_raw),
                            expired_before=never, expired_after=expired_after)


def _confirm_unaffected(before_raw, after_raw, packet_dict=WORLD, expired_after=never):
    """Fresh evaluation under the later view reproduces the bundle's answer and evidence."""
    before, _ = _compile(before_raw, packet_dict)
    view = parse_policy_view(after_raw)
    bindings = parse_resource_bindings(bindings_raw(packet_dict), packet_dict["tenant"])
    fresh = compile_packet_v2(data_packet(packet_dict, view.policy_epoch), view, bindings, expired=expired_after)
    assert fresh.evidence.status == before.status
    assert fresh.evidence.bundle.payload == before.bundle.payload
    assert fresh.evidence.bundle.rows == before.bundle.rows


# --------------------------------------------------------------------------- hand-labelled

def test_an_identical_view_is_unaffected_and_moves_no_fence():
    impact = _assess(_base_raw(), _base_raw())
    assert (impact.verdict, impact.fences) == (Verdict.UNAFFECTED, ())


@pytest.mark.parametrize("change", [
    {"epoch": 11},
    {"authorization_at": "2026-12-01T13:00:00Z"},
    {"rules_extra": [rule("allow", "acl:o1", "p:reader", tenant="t:beta")]},  # foreign tenant
    {"rules_extra": [rule("deny", "acl:o1", "role:unheld", kind="role")]},  # role not held
    {"rules_extra": [rule("allow", "acl:nowhere")]},  # listed by no scope: INDETERMINATE before and after
    {"memberships_extra": [membership("role:unused")]},
], ids=["epoch", "authorization-time", "foreign-tenant-rule", "unheld-role-rule", "unscoped-resource", "idle-role"])
def test_changes_that_alter_no_decision_are_unaffected_but_move_the_policy_fence(change):
    after = _base_raw()
    if "epoch" in change:
        after["policy_epoch"] = change["epoch"]
    if "authorization_at" in change:
        after["authorization_at"] = change["authorization_at"]
    after["rules"] += change.get("rules_extra", [])
    after["memberships"] += change.get("memberships_extra", [])
    impact = _assess(_base_raw(), after)
    assert (impact.verdict, impact.fences) == (Verdict.UNAFFECTED, ("policy_epoch",))
    _confirm_unaffected(_base_raw(), after)


def test_a_changed_lineage_always_reevaluates():
    impact = _assess(_base_raw(), _base_raw(lineage="lineage:restored"))
    assert (impact.verdict, impact.reasons, impact.fences) == (
        Verdict.REEVALUATE, ("authority_lineage_changed",), ("policy_epoch", "policy_lineage"))


def test_losing_the_granting_role_reevaluates():
    impact = _assess(_base_raw(), _base_raw(memberships=[membership(AUDITOR)]))
    assert (impact.verdict, impact.reasons) == (Verdict.REEVALUATE, ("decision_allow_to_deny",))


def test_losing_a_denying_role_acts_as_a_grant_and_reevaluates():
    impact = _assess(_base_raw(), _base_raw(memberships=[membership(READER)]))
    assert (impact.verdict, impact.reasons) == (Verdict.REEVALUATE, ("decision_deny_to_allow",))


def test_a_grant_on_a_never_visible_candidate_reevaluates():
    after = _base_raw()
    after["rules"] += [rule("allow", r) for r in resources_of(WORLD) if "o3" in r]
    assert _assess(_base_raw(), after).verdict is Verdict.REEVALUATE


@pytest.mark.parametrize("state", [{"coverage": "unknown"}, {"available": False}])
def test_coverage_loss_reevaluates(state):
    rest = [r for r in resources_of(WORLD) if r != "acl:o1"]
    after = _base_raw(scopes=[scope(rest), scope(["acl:o1"], "scope:gap", **state)])
    impact = _assess(_base_raw(), after)
    assert (impact.verdict, impact.reasons) == (Verdict.REEVALUATE, ("decision_coverage_changed",))


def test_an_expiry_judgment_alone_can_reevaluate_with_no_view_change():
    impact = _assess(_base_raw(), _base_raw(), expired_after=lambda s: True)
    assert (impact.verdict, impact.fences) == (Verdict.REEVALUATE, ())


def test_mismatched_inputs_are_refused():
    compiled, before = _compile(_base_raw())
    other_principal = parse_policy_view({**_base_raw(), "principal_id": "p:other"})
    with pytest.raises(ValueError, match="one principal"):
        assess_policy_v2(compiled.bundle, before, other_principal, expired_before=never, expired_after=never)
    with pytest.raises(ValueError, match="another tenant or principal"):
        assess_policy_v2(compiled.bundle, other_principal, other_principal, expired_before=never, expired_after=never)
    later = parse_policy_view(_base_raw(epoch=99))
    with pytest.raises(ValueError, match="not compiled under"):
        assess_policy_v2(compiled.bundle, later, later, expired_before=never, expired_after=never)


# --------------------------------------------------------------------------- confirmation property

def _mutate(raw, packet_dict, rng):
    after = copy.deepcopy(raw)
    tenant, principal = raw["tenant_id"], raw["principal_id"]
    everything = resources_of(packet_dict)
    for _ in range(rng.randrange(1, 4)):
        kind = rng.randrange(11)
        if kind == 0:
            after["policy_epoch"] += rng.randrange(1, 4)
        elif kind == 1:
            after["rules"].append(rule("allow", rng.choice(everything), principal, tenant="t:beta"))
        elif kind == 2:
            after["rules"].append(rule(rng.choice(("allow", "deny")), rng.choice(everything), "role:unheld",
                                       kind="role", tenant=tenant))
        elif kind == 3:
            after["rules"].append(rule("allow", f"acl:unscoped:{rng.randrange(9)}", principal, tenant=tenant))
        elif kind == 4 and after["memberships"]:
            after["memberships"].pop(rng.randrange(len(after["memberships"])))
        elif kind == 5 and after["rules"]:
            victim = after["rules"][rng.randrange(len(after["rules"]))]
            victim["effect"] = "deny" if victim["effect"] == "allow" else "allow"
        elif kind == 6 and after["rules"]:
            after["rules"].pop(rng.randrange(len(after["rules"])))
        elif kind == 7:
            after["rules"].append(rule("deny", rng.choice(everything), principal, tenant=tenant))
        elif kind == 8:
            gap = rng.choice(everything)
            after["scopes"] = [scope([r for r in everything if r != gap]),
                               scope([gap], "scope:gap", coverage="unknown")]
        elif kind == 9:
            after["authorization_at"] = "2026-12-01T12:30:00Z"
        else:
            after["memberships"].append(membership("role:unused", principal, tenant=tenant))
    unique = {}
    for item in after["rules"]:
        unique.setdefault(tuple(sorted(item.items())), item)
    after["rules"] = list(unique.values())
    unique_members = {}
    for item in after["memberships"]:
        unique_members.setdefault(tuple(sorted(item.items())), item)
    after["memberships"] = list(unique_members.values())
    return after


def test_every_unaffected_verdict_is_confirmed_by_fresh_evaluation():
    verdicts = {Verdict.UNAFFECTED: 0, Verdict.REEVALUATE: 0}
    really_changed = 0
    for template in TEMPLATES:
        for seed in SEEDS:
            _, packet_dict = _world(template, seed)
            rng = random.Random(f"{SUITE}/{template}/{seed}")
            before_raw = view_raw(packet_dict, **_through_roles(packet_dict, rng))
            compiled, before = _compile(before_raw, packet_dict)
            if compiled.bundle is None:
                continue
            for _ in range(5):
                after_raw = _mutate(before_raw, packet_dict, rng)
                impact = assess_policy_v2(compiled.bundle, before, parse_policy_view(after_raw),
                                          expired_before=never, expired_after=never)
                assert impact.verdict in verdicts
                verdicts[impact.verdict] += 1
                if impact.verdict is Verdict.UNAFFECTED:
                    _confirm_unaffected(before_raw, after_raw, packet_dict)
                else:
                    after_view = parse_policy_view(after_raw)
                    bindings = parse_resource_bindings(bindings_raw(packet_dict), packet_dict["tenant"])
                    fresh = compile_packet_v2(data_packet(packet_dict, after_view.policy_epoch), after_view, bindings,
                                              expired=never).evidence
                    really_changed += (fresh.bundle is None or fresh.bundle.payload != compiled.bundle.payload
                                       or fresh.bundle.rows != compiled.bundle.rows)
    assert verdicts[Verdict.UNAFFECTED] > 100 and verdicts[Verdict.REEVALUATE] > 100
    assert really_changed > 50  # non-vacuity: many reevaluations do change the answer or its evidence
