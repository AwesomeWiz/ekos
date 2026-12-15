"""Property suite for the draft C-08 v2 policy model (D4.2a).

Suite identity: ``tide-oracle-policy-v2-draft``. Generation is fully determined by
the seeds. Expected decisions come from ``_expected`` below, written from the
proposal text over the raw JSON-shaped input (it never calls the parsed model),
or from the oracle's existing v1 ACL for the compatibility property.

Properties:

* V1 reference agreement: on random views (several tenants, principals, roles,
  case/normalization look-alikes, mixed coverage) every decision equals the
  independent reference.
* V2 deny dominance (PROVISIONAL) and default deny: under certified coverage an
  applicable deny always gives DENY, and ALLOW needs an applicable allow.
* V3 monotonicity: adding an applicable deny never yields ALLOW; adding an allow
  only ever turns a rule-default DENY into ALLOW.
* V4 non-interference: rules and memberships of another tenant or principal
  never change a decision.
* V5 permutation invariance: array order and object key order never matter.
* V6 coverage: making any listing scope unavailable, unknown or expired gives
  INDETERMINATE for exactly the resources it lists.
* V7 v1 compatibility: a v2 view holding only user rules equivalent to a v1
  policy, with every resource certified, decides every resource as v1 does and
  yields byte-identical template outcomes and traces on the D4.1 authz worlds.
"""

import copy
import json
import random

import pytest

from builders import grants_for
from test_authz_properties_v1 import SEEDS as AUTHZ_SEEDS, TEMPLATES, _world
from tide_oracle.acl import Decision, pin_policy, required_resources
from tide_oracle.materialize import materialize
from tide_oracle.policy_v2 import DRAFT_REVISION, PinnedPolicyV2, applicable_rules, decide, parse_policy_view
from tide_oracle.schema import parse_packet
from tide_oracle.templates import membership, resolvers, service_owners

SUITE = "tide-oracle-policy-v2-draft"
SEEDS = range(1, 301)
TENANTS = ("t:alpha", "t:beta")
PRINCIPALS = ("user:alice", "user:Alice", "user:bob", "café", "café")
ROLES = ("role:dev", "role:Dev", "role:ops", "role:dev:admin")
RESOURCES = ("acl:r1", "acl:r2", "acl:R1", "acl:r3 ", "acl:é", "acl:é")
EVALUATORS = {"service_owners": service_owners.evaluate, "open_high_priority": membership.evaluate_list,
              "count_open_high_priority": membership.evaluate_count, "issue_resolvers": resolvers.evaluate}


# --------------------------------------------------------------------------- independent reference

def _expected(raw, resource, expired_ids):
    """The decision written from the proposal text, over raw input."""
    listing = [s for s in raw["scopes"] if resource in s["resource_ids"]]
    if not listing or any(not s["available"] or s["coverage"] != "complete"
                          or (s["source_instance"], s["scope_id"]) in expired_ids for s in listing):
        return Decision.INDETERMINATE
    tenant, principal = raw["tenant_id"], raw["principal_id"]
    roles = {m["role_id"] for m in raw["memberships"] if (m["tenant_id"], m["principal_id"]) == (tenant, principal)}
    effects = {r["effect"] for r in raw["rules"]
               if r["tenant_id"] == tenant and r["resource_id"] == resource and r["action"] == "read"
               and ((r["subject_kind"], r["subject_id"]) == ("user", principal)
                    or (r["subject_kind"] == "role" and r["subject_id"] in roles))}
    if "deny" in effects:
        return Decision.DENY
    return Decision.ALLOW if "allow" in effects else Decision.DENY


def _expiry(expired_ids):
    return lambda s: (s.source_instance, s.scope_id) in expired_ids


def _decisions(raw, expired_ids=frozenset()):
    parsed = parse_policy_view(raw)
    return {r: decide(parsed, parsed.principal, r, expired=_expiry(expired_ids)) for r in RESOURCES}


# --------------------------------------------------------------------------- generation

def _unique(items):
    seen, kept = set(), []
    for item in items:
        key = json.dumps(item, sort_keys=True)
        if key not in seen:
            seen.add(key)
            kept.append(item)
    return kept


def _random_rule(rng, tenant):
    kind = rng.choice(("user", "role"))
    return {"tenant_id": tenant if rng.random() < 0.8 else rng.choice(TENANTS), "resource_id": rng.choice(RESOURCES),
            "subject_kind": kind, "subject_id": rng.choice(PRINCIPALS if kind == "user" else ROLES),
            "action": "read", "effect": rng.choice(("allow", "deny"))}


def _random_view(seed):
    rng = random.Random(f"{SUITE}/{seed}")
    tenant, principal = rng.choice(TENANTS), rng.choice(PRINCIPALS)
    memberships = _unique({"tenant_id": tenant if rng.random() < 0.8 else rng.choice(TENANTS),
                           "principal_id": principal if rng.random() < 0.7 else rng.choice(PRINCIPALS),
                           "role_id": rng.choice(ROLES)} for _ in range(rng.randrange(0, 5)))
    rules = _unique(_random_rule(rng, tenant) for _ in range(rng.randrange(0, 12)))
    scopes = []
    for n in range(rng.randrange(0, 4)):
        listed = rng.sample(RESOURCES, rng.randrange(1, len(RESOURCES) + 1))
        scopes.append({"source_instance": rng.choice(("src:jira", "src:github")), "scope_id": f"scope:{n}",
                       "resource_ids": listed, "available": rng.random() < 0.85,
                       "coverage": "complete" if rng.random() < 0.8 else "unknown",
                       "observed_at": "2026-12-01T11:00:00Z", "expires_at": "2026-12-02T00:00:00Z"})
    expired = frozenset((s["source_instance"], s["scope_id"]) for s in scopes if rng.random() < 0.1)
    raw = {"schema_version": DRAFT_REVISION, "tenant_id": tenant, "principal_id": principal,
           "lineage_id": "lineage:1", "policy_epoch": rng.randrange(0, 50), "action": "read",
           "memberships": memberships, "rules": rules, "scopes": scopes, "authorization_at": "2026-12-01T12:00:00Z"}
    return rng, raw, expired


@pytest.fixture(scope="module")
def views():
    return [_random_view(seed) for seed in SEEDS]


def _certified(raw):
    """The same view with one complete, available scope listing every resource."""
    certified = copy.deepcopy(raw)
    certified["scopes"] = [{"source_instance": "src:all", "scope_id": "scope:all", "resource_ids": list(RESOURCES),
                            "available": True, "coverage": "complete", "observed_at": "2026-12-01T11:00:00Z",
                            "expires_at": "2026-12-02T00:00:00Z"}]
    return certified


# --------------------------------------------------------------------------- properties

def test_v1_every_decision_matches_the_independent_reference(views):
    seen = set()
    for _, raw, expired in views:
        for resource, decision in _decisions(raw, expired).items():
            assert decision is _expected(raw, resource, expired), (raw, resource)
            seen.add(decision)
    assert seen == set(Decision)  # non-vacuity: all three outcomes occur


def test_v2_deny_dominance_and_default_deny_under_certified_coverage(views):
    dominated = 0
    for _, raw, _ in views:
        certified = _certified(raw)
        parsed = parse_policy_view(certified)
        for resource, decision in _decisions(certified).items():
            assert decision is not Decision.INDETERMINATE
            effects = {r.effect for r in applicable_rules(parsed, resource)}
            if "deny" in effects:
                assert decision is Decision.DENY
                dominated += "allow" in effects
            assert (decision is Decision.ALLOW) == (effects == {"allow"})
    assert dominated  # some deny actually overrode an allow


def test_v3_adding_rules_is_monotone_in_the_expected_direction(views):
    for rng, raw, expired in views:
        before = _decisions(raw, expired)
        resource = rng.choice(RESOURCES)
        subject = rng.choice((("user", raw["principal_id"]),
                              *(("role", m["role_id"]) for m in raw["memberships"]
                                if (m["tenant_id"], m["principal_id"]) == (raw["tenant_id"], raw["principal_id"]))))
        for effect in ("deny", "allow"):
            added = copy.deepcopy(raw)
            extra = {"tenant_id": raw["tenant_id"], "resource_id": resource, "subject_kind": subject[0],
                     "subject_id": subject[1], "action": "read", "effect": effect}
            added["rules"] = _unique([*added["rules"], extra])
            after = _decisions(added, expired)
            for other in RESOURCES:
                if other != resource:
                    assert after[other] is before[other]
            if effect == "deny":
                assert after[resource] is not Decision.ALLOW
                assert before[resource] is not Decision.DENY or after[resource] is Decision.DENY
            elif after[resource] is not before[resource]:
                assert (before[resource], after[resource]) == (Decision.DENY, Decision.ALLOW)


def test_v4_foreign_tenant_and_other_principal_records_never_matter(views):
    for rng, raw, expired in views:
        before = _decisions(raw, expired)
        other_tenant = next(t for t in TENANTS if t != raw["tenant_id"])
        others = [p for p in PRINCIPALS if p != raw["principal_id"]]
        noisy = copy.deepcopy(raw)
        for _ in range(6):
            foreign = _random_rule(rng, other_tenant)
            foreign["tenant_id"] = other_tenant
            noisy["rules"].append(foreign)
            noisy["rules"].append({**_random_rule(rng, raw["tenant_id"]), "tenant_id": raw["tenant_id"],
                                   "subject_kind": "user", "subject_id": rng.choice(others)})
            noisy["memberships"].append({"tenant_id": other_tenant, "principal_id": raw["principal_id"],
                                         "role_id": rng.choice(ROLES)})
            noisy["memberships"].append({"tenant_id": raw["tenant_id"], "principal_id": rng.choice(others),
                                         "role_id": rng.choice(ROLES)})
        noisy["rules"], noisy["memberships"] = _unique(noisy["rules"]), _unique(noisy["memberships"])
        assert _decisions(noisy, expired) == before


def test_v5_order_of_arrays_and_keys_never_matters(views):
    for rng, raw, expired in views:
        shuffled = copy.deepcopy(raw)
        for key in ("memberships", "rules", "scopes"):
            rng.shuffle(shuffled[key])
        for item in shuffled["scopes"]:
            rng.shuffle(item["resource_ids"])
        reordered = json.loads(json.dumps(shuffled, sort_keys=True))
        assert parse_policy_view(reordered) == parse_policy_view(raw)
        assert _decisions(reordered, expired) == _decisions(raw, expired)


@pytest.mark.parametrize("failure", ["unavailable", "unknown", "expired"])
def test_v6_an_uncertified_listing_scope_makes_exactly_its_resources_indeterminate(views, failure):
    exercised = 0
    for rng, raw, _ in views:
        certified = _certified(raw)
        listed = set(rng.sample(RESOURCES, rng.randrange(1, len(RESOURCES))))
        certified["scopes"].append({"source_instance": "src:extra", "scope_id": "scope:x",
                                    "resource_ids": sorted(listed),
                                    "available": failure != "unavailable",
                                    "coverage": "unknown" if failure == "unknown" else "complete",
                                    "observed_at": "2026-12-01T11:00:00Z", "expires_at": "2026-12-02T00:00:00Z"})
        expired = frozenset({("src:extra", "scope:x")}) if failure == "expired" else frozenset()
        before, after = _decisions(_certified(raw)), _decisions(certified, expired)
        for resource in RESOURCES:
            expected = Decision.INDETERMINATE if resource in listed else before[resource]
            assert after[resource] is expected
        exercised += any(before[r] is Decision.ALLOW for r in listed)
    assert exercised  # some ALLOW was withdrawn to INDETERMINATE


# --------------------------------------------------------------------------- V7 v1 compatibility

def _v2_equivalent(packet, extra_resources=()):
    """A v2 view with only user rules equivalent to the packet's v1 policy, every resource certified."""
    v1 = packet.policy
    universe = sorted(set(v1.read_grants) | set(v1.read_denies) | set(extra_resources))
    rules = [{"tenant_id": packet.principal.tenant, "resource_id": r, "subject_kind": "user",
              "subject_id": packet.principal.principal_id, "action": "read", "effect": effect}
             for effect, resources in (("allow", v1.read_grants), ("deny", v1.read_denies)) for r in sorted(resources)]
    raw = {"schema_version": DRAFT_REVISION, "tenant_id": packet.principal.tenant,
           "principal_id": packet.principal.principal_id, "lineage_id": "lineage:compat",
           "policy_epoch": packet.policy_epoch, "action": "read", "memberships": [], "rules": rules,
           "scopes": [{"source_instance": "src:compat", "scope_id": "scope:all", "resource_ids": universe,
                       "available": True, "coverage": "complete", "observed_at": "2026-01-01T00:00:00Z",
                       "expires_at": "2027-01-01T00:00:00Z"}] if universe else [],
           "authorization_at": "2026-06-01T00:00:00Z"}
    return PinnedPolicyV2(parse_policy_view(raw), lambda _scope: False)


def _compat_worlds():
    for template in TEMPLATES:
        for seed in AUTHZ_SEEDS:
            _, packet_dict = _world(template, seed)
            yield template, seed, packet_dict


def test_v7_user_only_v2_policy_decides_every_resource_as_v1():
    compared = {Decision.ALLOW: 0, Decision.DENY: 0}
    for _, _, packet_dict in _compat_worlds():
        packet = parse_packet(packet_dict)
        needed = {r for fact in materialize(packet) for r in required_resources(fact)} | {"acl:never-mentioned"}
        v1, v2 = pin_policy(packet), _v2_equivalent(packet, needed)
        for resource in sorted(needed | set(v1.read_grants) | set(v1.read_denies)):
            decision = v2.decide(packet.principal, resource)
            assert decision is v1.decide(packet.principal, resource), resource
            compared[decision] += 1
    assert all(compared.values())


def test_v7_user_only_v2_policy_gives_identical_template_outcomes_and_traces():
    statuses = set()
    for template, seed, packet_dict in _compat_worlds():
        packet = parse_packet(packet_dict)
        facts = materialize(packet)
        needed = {r for fact in facts for r in required_resources(fact)}
        v1 = EVALUATORS[template](packet, facts, pin_policy(packet))
        v2 = EVALUATORS[template](packet, facts, _v2_equivalent(packet, needed))
        assert v2 == v1, (template, seed)
        statuses.add(type(v1[0]).__name__)
    assert len(statuses) > 1  # non-vacuity: more than one outcome kind compared


def test_v7_compatibility_needs_certified_coverage():
    """Without a scope listing a resource, v2 abstains (INDETERMINATE) where v1 denies: not equivalent by design."""
    _, packet_dict = _world("service_owners", 1)
    packet = parse_packet(packet_dict)
    fact_resource = sorted(grants_for(packet_dict["facts"][0]))[0]
    uncovered = _v2_equivalent(packet)
    view = uncovered.view
    stripped = PinnedPolicyV2(parse_policy_view({
        "schema_version": DRAFT_REVISION, "tenant_id": view.tenant_id, "principal_id": view.principal_id,
        "lineage_id": view.lineage_id, "policy_epoch": view.policy_epoch, "action": "read", "memberships": [],
        "rules": [{"tenant_id": r.tenant_id, "resource_id": r.resource_id, "subject_kind": r.subject_kind,
                   "subject_id": r.subject_id, "action": r.action, "effect": r.effect} for r in view.rules],
        "scopes": [], "authorization_at": "2026-06-01T00:00:00Z"}), lambda _scope: False)
    assert pin_policy(packet).decide(packet.principal, fact_resource) is Decision.ALLOW
    assert stripped.decide(packet.principal, fact_resource) is Decision.INDETERMINATE
