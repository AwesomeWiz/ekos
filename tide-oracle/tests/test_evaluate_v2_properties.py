"""Property suite for in-process v2 evaluation (D4.2b).

Suite identity: ``tide-oracle-evaluate-v2-draft``. Worlds are the D4.1 authz
worlds (seeds 1-100 x four templates). Expectations are v1 evaluations of the
same data (already checked by hand-labelled anchors) or structural facts that
hold under every reading of the unresolved items.

* C1 compatibility: v1-equivalent v2 inputs give identical wire output, trace
  and evidence draft (opt-in: also every AT01 packet with a policy view).
* C2 role indirection: grants spread over random roles, denies split between
  direct and role rules, plus noise memberships and rules of other tenants,
  other principals and unheld roles, change nothing.
* C3 non-interference: assertions hidden by a role deny never change the public
  output (removal and addition); made readable, the same assertions do.
* C4 coverage: withdrawing coverage of any resources either leaves the answer
  unchanged or makes it unavailable; it never yields a different answer.
* C5 expiry: for nested sets of expired scopes the outcome is monotone (once
  unavailable, expiring more keeps it unavailable), under any expiry judgment.
"""

import copy
import json
import os
import random
from pathlib import Path

import pytest

from builders_v2 import (bindings_raw, data_packet, membership, never, resources_of, rule, run_v2, scope, user_rules,
                         v2_inputs)
from test_authz_properties_v1 import SEEDS, TEMPLATES, _hidden_threats, _world
from tide_oracle.bindings_v2 import parse_resource_bindings
from tide_oracle.compiler import compile_packet
from tide_oracle.compiler_v2 import compile_packet_v2
from tide_oracle.evaluate import evaluate_packet
from tide_oracle.evaluate_v2 import evaluate_packet_v2
from tide_oracle.policy_v2 import parse_policy_view
from tide_oracle.schema import parse_packet

SUITE = "tide-oracle-evaluate-v2-draft"
ROLES = ("role:a", "role:b", "role:c")
WITHHELD = json.dumps({"result": {"status": "unavailable"}, "context": None}, sort_keys=True)


@pytest.fixture(scope="module")
def worlds():
    return [(template, seed, _world(template, seed)[1]) for template in TEMPLATES for seed in SEEDS]


def _public(wire):
    return json.dumps(wire, sort_keys=True)


def _v2(packet_dict, expired=never, **view_overrides):
    packet, view, bindings = v2_inputs(packet_dict, **view_overrides)
    judgment = evaluate_packet_v2(packet, view, bindings, expired=expired)
    return judgment


def _compare_with_v1(packet_dict):
    v1 = evaluate_packet(parse_packet(packet_dict))
    v2 = _v2(packet_dict)
    assert v2.wire() == v1.wire()
    assert v2.trace == v1.trace
    packet, view, bindings = v2_inputs(packet_dict)
    assert (compile_packet_v2(packet, view, bindings, expired=never).evidence.to_dict()
            == compile_packet(parse_packet(packet_dict)).to_dict())
    return v1.wire()["result"]["status"]


# --------------------------------------------------------------------------- C1

def test_c1_v1_equivalent_inputs_are_byte_identical_on_every_authz_world(worlds):
    statuses = {_compare_with_v1(packet_dict) for _, _, packet_dict in worlds}
    assert statuses == {"exact", "insufficient_data", "unavailable"}


@pytest.mark.skipif(not os.environ.get("TIDE_AT01_PACKETS"), reason="set TIDE_AT01_PACKETS")
def test_c1_v1_equivalent_inputs_are_byte_identical_on_every_at01_packet():
    packets = json.loads(Path(os.environ["TIDE_AT01_PACKETS"]).read_text(encoding="utf-8"))
    compared = [_compare_with_v1(p) for p in packets if p["policy"] is not None]
    # v1 ``policy: null`` (no view, unavailable) has no v2 counterpart while the envelope is unresolved.
    assert len(compared) == len(packets) - sum(p["policy"] is None for p in packets) > 90


# --------------------------------------------------------------------------- C2

def _through_roles(packet_dict, rng):
    """The same v1 decisions expressed through roles, with noise that must not matter."""
    tenant, principal = packet_dict["tenant"], packet_dict["principal_id"]
    held = sorted(rng.sample(ROLES, rng.randrange(1, len(ROLES) + 1)))
    rules = []
    for resource in packet_dict["policy"]["read_grants"]:
        rules.append(rule("allow", resource, rng.choice(held), kind="role", tenant=tenant))
    for resource in packet_dict["policy"]["read_denies"]:
        rules.append(rng.choice((rule("deny", resource, principal, tenant=tenant),
                                 rule("deny", resource, rng.choice(held), kind="role", tenant=tenant))))
    unheld = [r for r in ROLES if r not in held] + ["role:unheld"]
    noise_resources = resources_of(packet_dict)
    for _ in range(4):
        resource = rng.choice(noise_resources)
        rules.append(rule("allow", resource, rng.choice(unheld), kind="role", tenant=tenant))
        rules.append(rule("allow", resource, principal, tenant="t:beta"))
        rules.append(rule("allow", resource, "p:someone-else", tenant=tenant))
    memberships = [membership(role, principal, tenant=tenant) for role in held]
    memberships += [membership(rng.choice(ROLES), principal, tenant="t:beta"),
                    membership(rng.choice(ROLES), "p:someone-else", tenant=tenant)]
    unique = {json.dumps(r, sort_keys=True): r for r in rules}
    return {"rules": list(unique.values()), "memberships": memberships}


def test_c2_role_indirection_and_noise_change_nothing(worlds):
    for template, seed, packet_dict in worlds:
        rng = random.Random(f"{SUITE}/c2/{template}/{seed}")
        assert _v2(packet_dict, **_through_roles(packet_dict, rng)).wire() == evaluate_packet(
            parse_packet(packet_dict)).wire(), (template, seed)


# --------------------------------------------------------------------------- C3

def _role_hidden(packet_dict, records):
    """Add ``records`` with every resource of theirs granted directly, and their fact resources denied by a held
    role. Nothing else in the world changes."""
    after = copy.deepcopy(packet_dict)
    after["facts"].extend(copy.deepcopy(records))
    added = set(resources_of({**packet_dict, "facts": records, "extra_facts": [], "events": [], "policy": None}))
    after["policy"]["read_grants"] = sorted(set(after["policy"]["read_grants"]) | added)
    return after, sorted({record["resource_id"] for record in records})


def _with_role_denies(packet_dict, denied_by_role):
    return {"rules": user_rules(packet_dict) + [rule("deny", r, "role:auditor", kind="role") for r in denied_by_role],
            "memberships": [membership("role:auditor")]}


def test_c3_assertions_hidden_by_a_role_deny_never_change_the_public_output(worlds):
    changed_when_readable = 0
    for template, seed, packet_dict in worlds:
        baseline = _public(_v2(packet_dict).wire())
        for _, records in _hidden_threats(template, packet_dict):
            after, denied = _role_hidden(packet_dict, records)
            hidden = _v2(after, **_with_role_denies(after, denied)).wire()
            assert _public(hidden) == baseline, (template, seed, records)
            # removal (H1): the same packet without the hidden records is the baseline itself
            changed_when_readable += _public(_v2(after).wire()) != baseline
    assert changed_when_readable  # non-vacuity: readable, the assertions do matter


# --------------------------------------------------------------------------- C4

def test_c4_withdrawing_coverage_never_changes_an_answer_only_withholds_it(worlds):
    outcomes = {"same": 0, "withheld": 0}
    for template, seed, packet_dict in worlds:
        rng = random.Random(f"{SUITE}/c4/{template}/{seed}")
        everything = resources_of(packet_dict)
        full = _public(_v2(packet_dict).wire())
        gap = set(rng.sample(everything, rng.randrange(1, min(4, len(everything)) + 1)))
        state = rng.choice(({"coverage": "unknown"}, {"available": False}, None))
        scopes = [scope(sorted(set(everything) - gap))]
        if state is not None:
            scopes.append(scope(sorted(gap), "scope:gap", **state))
        wire = _v2(packet_dict, scopes=scopes).wire()
        if _public(wire) == full:
            outcomes["same"] += 1
        else:
            assert wire == {"result": {"status": "unavailable"}, "context": None}, (template, seed, gap)
            outcomes["withheld"] += 1
    assert all(outcomes.values())


# --------------------------------------------------------------------------- C5

def test_c5_expiring_more_scopes_is_monotone(worlds):
    withheld = 0
    for template, seed, packet_dict in worlds[::3]:
        rng = random.Random(f"{SUITE}/c5/{template}/{seed}")
        everything = resources_of(packet_dict)
        scopes = [scope([resource], f"scope:{i}") for i, resource in enumerate(everything)]
        order = [s["scope_id"] for s in scopes]
        rng.shuffle(order)
        full = _public(_v2(packet_dict, scopes=scopes).wire())
        seen_withheld = False
        for cut in range(len(order) + 1):
            expired_ids = set(order[:cut])
            wire = _v2(packet_dict, scopes=scopes, expired=lambda s, e=expired_ids: s.scope_id in e).wire()
            assert _public(wire) in (full, WITHHELD), (template, seed, cut)
            withheld_now = _public(wire) != full
            assert withheld_now or not seen_withheld, (template, seed, cut)  # never un-withheld
            seen_withheld |= withheld_now
        withheld += seen_withheld
    assert withheld
