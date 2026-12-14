"""Hand-labelled decisions for the draft C-08 v2 policy model (D4.2a).

Every expected decision below is written from the proposal text
(antony-phase-2@43fe798, "Proposed C-08 packet extension for review") or from
TIDE v1.0 §6.2, never from an implementation. Cases marked PROVISIONAL follow
the unratified proposal; cases marked ORACLE-READING follow a narrow reading the
proposal does not settle, listed in the ``tide_oracle.policy_v2`` docstring.
"""

import ast
import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

from tide_oracle.acl import Decision
from tide_oracle.errors import OracleInputError
from tide_oracle.identity import Principal
from tide_oracle.policy_v2 import (DRAFT_REVISION, Coverage, PinnedPolicyV2, decide, loads, parse_policy_view,
                                   resource_coverage, rule_decision)

TENANT, OTHER_TENANT = "t:alpha", "t:beta"
ALICE, BOB = "user:alice", "user:bob"
DEV, OPS = "role:dev", "role:ops"
R1, R2 = "acl:r1", "acl:r2"
NOW = "2026-12-01T12:00:00+00:00"


def never(_scope):
    return False


def always(_scope):
    return True


def scope(*resources, scope_id="scope:1", available=True, coverage="complete", source="src:jira"):
    return {"source_instance": source, "scope_id": scope_id, "resource_ids": list(resources), "available": available,
            "coverage": coverage, "observed_at": "2026-12-01T11:00:00+00:00", "expires_at": "2026-12-02T00:00:00Z"}


def member(role, principal=ALICE, tenant=TENANT):
    return {"tenant_id": tenant, "principal_id": principal, "role_id": role}


def rule(effect, subject, resource=R1, kind="user", tenant=TENANT, action="read"):
    return {"tenant_id": tenant, "resource_id": resource, "subject_kind": kind, "subject_id": subject,
            "action": action, "effect": effect}


def view(rules=(), memberships=(), scopes=None, principal=ALICE, tenant=TENANT, **overrides):
    raw = {"schema_version": DRAFT_REVISION, "tenant_id": tenant, "principal_id": principal,
           "lineage_id": "lineage:1", "policy_epoch": 7, "action": "read", "memberships": list(memberships),
           "rules": list(rules), "scopes": [scope(R1, R2)] if scopes is None else list(scopes),
           "authorization_at": NOW}
    raw.update(overrides)
    return raw


def judge(raw, resource=R1, expired=never):
    parsed = parse_policy_view(raw)
    return decide(parsed, parsed.principal, resource, expired=expired)


# --------------------------------------------------------------------------- 1-6 grants, denies, roles

def test_1_direct_user_grant_allows():
    assert judge(view([rule("allow", ALICE)])) is Decision.ALLOW


def test_1_a_grant_applies_only_to_its_own_resource():
    assert judge(view([rule("allow", ALICE)]), R2) is Decision.DENY


def test_2_direct_user_deny_denies():
    assert judge(view([rule("deny", ALICE)])) is Decision.DENY


def test_2_direct_deny_beats_direct_allow():
    assert judge(view([rule("allow", ALICE), rule("deny", ALICE)])) is Decision.DENY


def test_3_role_grant_through_a_membership_allows():
    assert judge(view([rule("allow", DEV, kind="role")], [member(DEV)])) is Decision.ALLOW


def test_3_role_grant_without_the_membership_is_not_applicable():
    assert judge(view([rule("allow", DEV, kind="role")], [member(OPS)])) is Decision.DENY
    assert judge(view([rule("allow", DEV, kind="role")], [member(DEV, principal=BOB)])) is Decision.DENY


def test_4_role_deny_through_a_membership_denies():
    assert judge(view([rule("deny", DEV, kind="role")], [member(DEV)])) is Decision.DENY


def test_5_direct_allow_plus_role_deny_is_deny_provisional():
    """PROVISIONAL: "An applicable deny dominates all applicable grants" (unratified C-08 v2 proposal)."""
    raw = view([rule("allow", ALICE), rule("deny", OPS, kind="role")], [member(OPS)])
    assert judge(raw) is Decision.DENY


def test_6_direct_deny_plus_role_allow_is_deny():
    raw = view([rule("deny", ALICE), rule("allow", DEV, kind="role")], [member(DEV)])
    assert judge(raw) is Decision.DENY


def test_6_a_deny_through_one_role_beats_an_allow_through_another_provisional():
    raw = view([rule("allow", DEV, kind="role"), rule("deny", OPS, kind="role")], [member(DEV), member(OPS)])
    assert judge(raw) is Decision.DENY


def test_a_user_rule_never_matches_a_role_of_the_same_name_and_vice_versa():
    # subject_kind is part of the subject: a user rule naming "role:dev" is not a role rule.
    assert judge(view([rule("allow", DEV, kind="user")], [member(DEV)])) is Decision.DENY
    assert judge(view([rule("allow", ALICE, kind="role")])) is Decision.DENY


def test_no_role_hierarchy_or_inheritance_is_inferred():
    # A role id that looks like a parent or child of a held role confers nothing.
    for granted in ("role:dev:admin", "role", "role:de", "role:dev/"):
        assert judge(view([rule("allow", granted, kind="role")], [member(DEV)])) is Decision.DENY
    # Two memberships give the union of the two roles' rules, nothing more.
    raw = view([rule("allow", DEV, kind="role", resource=R1)], [member(DEV), member(OPS)])
    assert (judge(raw, R1), judge(raw, R2)) == (Decision.ALLOW, Decision.DENY)


# --------------------------------------------------------------------------- 7 default deny

@pytest.mark.parametrize("rules, memberships", [
    ((), ()),
    ((rule("allow", ALICE, resource=R2),), ()),
    ((rule("allow", BOB),), ()),
    ((rule("allow", DEV, kind="role"),), ()),
    ((rule("deny", BOB),), ()),
    ((), (member(DEV),)),
], ids=["no-rules", "other-resource", "other-user", "unheld-role", "only-other-denies", "membership-only"])
def test_7_absence_of_an_applicable_grant_under_certified_authority_is_deny(rules, memberships):
    assert judge(view(rules, memberships)) is Decision.DENY


def test_7_missing_permission_is_never_an_implicit_allow_even_without_rules_or_scopes():
    assert judge(view(scopes=[])) is Decision.INDETERMINATE
    assert rule_decision(parse_policy_view(view(scopes=[])), R1) is Decision.DENY


# --------------------------------------------------------------------------- 8 tenant isolation

def test_8_a_foreign_tenant_grant_never_applies():
    assert judge(view([rule("allow", ALICE, tenant=OTHER_TENANT)])) is Decision.DENY


def test_8_a_foreign_tenant_deny_never_applies():
    assert judge(view([rule("allow", ALICE), rule("deny", ALICE, tenant=OTHER_TENANT)])) is Decision.ALLOW


def test_8_a_foreign_tenant_membership_confers_no_role():
    raw = view([rule("allow", DEV, kind="role")], [member(DEV, tenant=OTHER_TENANT)])
    assert judge(raw) is Decision.DENY


def test_8_a_principal_of_another_tenant_cannot_use_the_view():
    parsed = parse_policy_view(view([rule("allow", ALICE)]))
    for stranger in (Principal(OTHER_TENANT, ALICE), Principal(TENANT, BOB)):
        with pytest.raises(ValueError, match="different principal"):
            decide(parsed, stranger, R1, expired=never)


# --------------------------------------------------------------------------- byte-distinct identifiers

@pytest.mark.parametrize("held, named", [
    ("user:alice", "user:Alice"),
    ("café", "café"),  # NFC vs NFD
    ("acl:r1", "acl:r1 "),  # trailing space is part of the opaque bytes
    ("ａ", "a"),  # fullwidth vs ASCII
], ids=["case", "nfc-nfd", "trailing-space", "width"])
def test_opaque_identifiers_are_compared_byte_for_byte(held, named):
    assert judge(view([rule("allow", named)], principal=held)) is Decision.DENY
    assert judge(view([rule("allow", held)], principal=held)) is Decision.ALLOW
    assert judge(view([rule("allow", ALICE, resource=named)], scopes=[scope(held, named)]), held) is Decision.DENY
    raw = view([rule("allow", named, kind="role")], [member(held)])
    assert judge(raw) is Decision.DENY
    assert parse_policy_view(view(principal=held)).principal_id == held  # preserved exactly


def test_byte_distinct_identifiers_are_not_duplicates():
    parsed = parse_policy_view(view([rule("allow", "user:alice"), rule("allow", "user:Alice")]))
    assert len(parsed.rules) == 2


# --------------------------------------------------------------------------- 9 duplicates

def test_9_duplicate_rules_are_rejected():
    with pytest.raises(OracleInputError, match="duplicate rule"):
        parse_policy_view(view([rule("allow", ALICE), rule("allow", ALICE)]))


def test_9_duplicate_memberships_are_rejected():
    with pytest.raises(OracleInputError, match="duplicate membership"):
        parse_policy_view(view(memberships=[member(DEV), member(DEV)]))


def test_9_an_allow_and_a_deny_for_one_subject_are_distinct_rules_not_duplicates():
    assert judge(view([rule("allow", ALICE), rule("deny", ALICE)])) is Decision.DENY


def test_9_duplicate_resource_ids_in_a_scope_are_rejected():
    with pytest.raises(OracleInputError, match="duplicate resource id"):
        parse_policy_view(view(scopes=[scope(R1, R1)]))


def test_9_two_scopes_with_one_identity_are_ambiguous_and_rejected():
    with pytest.raises(OracleInputError, match="duplicate scope"):
        parse_policy_view(view(scopes=[scope(R1), scope(R2)]))
    parse_policy_view(view(scopes=[scope(R1), scope(R2, source="src:github")]))  # distinct identities are fine


@pytest.mark.parametrize("text", [
    '{"a": 1, "a": 1}',
    '{"outer": {"x": true, "x": false}}',
    '[{"tenant_id": "t", "tenant_id": "t"}]',
])
def test_9_duplicate_json_keys_are_rejected(text):
    with pytest.raises(OracleInputError, match="duplicate JSON object key"):
        loads(text)


def test_9_a_view_round_trips_through_strict_json():
    raw = view([rule("allow", ALICE)], [member(DEV)])
    assert parse_policy_view(loads(json.dumps(raw))) == parse_policy_view(raw)


def test_9_non_finite_numbers_are_rejected():
    for text in ('{"policy_epoch": NaN}', '{"policy_epoch": Infinity}', '{"policy_epoch": -Infinity}'):
        with pytest.raises(OracleInputError, match="non-finite"):
            loads(text)


# --------------------------------------------------------------------------- 10 malformed types

def _bad(path, value):
    """A view with ``value`` placed at ``path`` (a key, or ``container.index.key``)."""
    raw = view([rule("allow", ALICE)], [member(DEV)])
    parts = path.split(".")
    target = raw
    for part in parts[:-1]:
        target = target[int(part)] if part.isdigit() else target[part]
    target[parts[-1]] = value
    return raw


@pytest.mark.parametrize("path, value", [
    ("policy_epoch", True), ("policy_epoch", False), ("policy_epoch", -1), ("policy_epoch", 1.0),
    ("policy_epoch", "7"), ("policy_epoch", None),
    ("tenant_id", True), ("tenant_id", 1), ("tenant_id", ""), ("principal_id", None), ("lineage_id", ["x"]),
    ("lineage_id", "\ud800"),  # a lone surrogate is not UTF-8
    ("schema_version", 2), ("schema_version", "c08-policy-v1"), ("schema_version", "C08-POLICY-V2"),
    ("schema_version", True),
    ("action", "write"), ("action", True),
    ("memberships", {}), ("rules", None), ("scopes", "x"),
    ("rules.0.effect", "grant"), ("rules.0.effect", True), ("rules.0.subject_kind", "group"),
    ("rules.0.action", "write"), ("rules.0.subject_id", 0), ("rules.0.resource_id", False),
    ("memberships.0.role_id", True), ("memberships.0.tenant_id", ""),
    ("scopes.0.available", 1), ("scopes.0.available", "true"), ("scopes.0.available", None),
    ("scopes.0.coverage", "partial"), ("scopes.0.coverage", False), ("scopes.0.resource_ids", "acl:r1"),
    ("scopes.0.resource_ids", [True]), ("scopes.0.scope_id", 3),
    ("scopes.0.observed_at", "2026-12-01T11:00:00"), ("scopes.0.observed_at", "2026-12-01T11:00:00+01:00"),
    ("scopes.0.expires_at", 1764547200), ("scopes.0.expires_at", "tomorrow"), ("scopes.0.expires_at", "2026-12-02"),
    ("authorization_at", "2026-12-01T12:00:00-05:00"), ("authorization_at", True), ("authorization_at", ""),
])
def test_10_malformed_values_are_rejected(path, value):
    with pytest.raises(OracleInputError):
        parse_policy_view(_bad(path, value))


@pytest.mark.parametrize("target", ["view", "membership", "rule", "scope"])
def test_10_missing_and_unknown_keys_are_rejected(target):
    pick = {"view": lambda r: r, "membership": lambda r: r["memberships"][0], "rule": lambda r: r["rules"][0],
            "scope": lambda r: r["scopes"][0]}[target]
    missing, unknown = view([rule("allow", ALICE)], [member(DEV)]), view([rule("allow", ALICE)], [member(DEV)])
    for key in sorted(pick(missing)):
        trimmed = copy.deepcopy(missing)
        del pick(trimmed)[key]
        with pytest.raises(OracleInputError, match="missing required key"):
            parse_policy_view(trimmed)
    pick(unknown)["inherits"] = []
    with pytest.raises(OracleInputError, match="unknown key"):
        parse_policy_view(unknown)


def test_10_resource_bindings_and_transition_fields_are_not_accepted_in_the_policy_view():
    # Bindings belong to facts and transitions are undefined: neither is silently accepted here.
    for extra in ("resource_bindings", "previous_policy_epoch", "grant_delta", "role_parents"):
        with pytest.raises(OracleInputError, match="unknown key"):
            parse_policy_view(view(**{extra: []}))


def test_10_utc_z_and_zero_offset_are_both_accepted_as_utc():
    for stamp in ("2026-12-01T12:00:00Z", "2026-12-01T12:00:00+00:00", "2026-12-01T12:00:00.123456+00:00"):
        assert parse_policy_view(view(authorization_at=stamp)).authorization_at.utcoffset().total_seconds() == 0


def test_10_error_messages_do_not_echo_identifiers():
    with pytest.raises(OracleInputError) as caught:
        parse_policy_view(view([rule("allow", "user:secret-name"), rule("allow", "user:secret-name")]))
    assert "secret-name" not in str(caught.value)


# --------------------------------------------------------------------------- 11 coverage

def test_11_complete_available_unexpired_coverage_is_certified():
    parsed = parse_policy_view(view())
    assert resource_coverage(parsed, R1, never) is Coverage.CERTIFIED


@pytest.mark.parametrize("rules", [(), (rule("allow", ALICE),), (rule("deny", ALICE),)], ids=["none", "allow", "deny"])
@pytest.mark.parametrize("scopes, expired", [
    ([scope(R1, coverage="unknown")], never),
    ([scope(R1, available=False)], never),
    ([scope(R1)], always),
    ([scope(R1), scope(R1, scope_id="scope:2", coverage="unknown")], never),
    ([scope(R2)], never),
    ([], never),
], ids=["unknown", "unavailable", "expired", "one-of-two-unknown", "unlisted", "no-scopes"])
def test_11_uncertified_or_unlisted_coverage_is_indeterminate_whatever_the_rules_say(rules, scopes, expired):
    """Proposal: "Unknown, unavailable or expired relevant coverage means indeterminate". ORACLE-READING: a
    resource no scope lists has no certified authority, and coverage is judged before rules (also over a deny)."""
    assert judge(view(rules, scopes=scopes), R1, expired) is Decision.INDETERMINATE


def test_11_coverage_of_an_unrelated_resource_does_not_affect_this_one():
    raw = view([rule("allow", ALICE)], scopes=[scope(R1), scope(R2, scope_id="scope:2", coverage="unknown")])
    assert (judge(raw, R1), judge(raw, R2)) == (Decision.ALLOW, Decision.INDETERMINATE)


def test_11_the_expiry_judgment_is_explicit_and_has_no_default():
    parsed = parse_policy_view(view([rule("allow", ALICE)]))
    with pytest.raises(TypeError):
        decide(parsed, parsed.principal, R1)  # type: ignore[call-arg]
    with pytest.raises(TypeError, match="must return a bool"):
        decide(parsed, parsed.principal, R1, expired=lambda s: None)
    expired_only_scope_1 = parse_policy_view(view([rule("allow", ALICE)], scopes=[scope(R1), scope(R2, scope_id="2")]))
    by_id = lambda s: s.scope_id == "scope:1"  # noqa: E731
    assert decide(expired_only_scope_1, expired_only_scope_1.principal, R1, expired=by_id) is Decision.INDETERMINATE


def test_11_the_v1_shaped_adapter_binds_the_expiry_judgment():
    parsed = parse_policy_view(view([rule("allow", ALICE)]))
    assert PinnedPolicyV2(parsed, never).decide(parsed.principal, R1) is Decision.ALLOW
    assert PinnedPolicyV2(parsed, always).decide(parsed.principal, R1) is Decision.INDETERMINATE


def test_lineage_epoch_and_authorization_time_are_carried_but_never_judged():
    """No reference lineage or epoch exists (unresolved); the model must not invent an acceptance rule."""
    base = judge(view([rule("allow", ALICE)]))
    for overrides in ({"lineage_id": "lineage:other"}, {"policy_epoch": 0}, {"policy_epoch": 10**30},
                      {"authorization_at": "1970-01-01T00:00:00Z"}):
        assert judge(view([rule("allow", ALICE)], **overrides)) is base


# --------------------------------------------------------------------------- 12 independence

ORACLE_ROOT = Path(__file__).resolve().parents[1]
MODULE = ORACLE_ROOT / "tide_oracle" / "policy_v2.py"
PRODUCTION_ROOTS = {"tide", "backend", "at01_harness", "authz", "authorization", "a3", "b0", "a2", "app", "api"}


def test_12_policy_v2_imports_only_the_standard_library_and_oracle_modules():
    tree = ast.parse(MODULE.read_text(encoding="utf-8"))
    absolute, relative = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            absolute.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            (relative if node.level else absolute).add(node.module.split(".")[0])
    assert absolute <= set(sys.stdlib_module_names)
    assert relative == {"acl", "errors", "identity", "temporal"}  # temporal: P-04 instant text (D4.2b)
    assert not (absolute | relative) & PRODUCTION_ROOTS


def test_12_policy_v2_loads_no_production_module(tmp_path):
    probe = (
        "import json, sys\n"
        f"sys.path.insert(0, {str(ORACLE_ROOT)!r})\n"
        "import tide_oracle.policy_v2\n"
        "roots = {name.split('.')[0] for name in sys.modules}\n"
        "print(json.dumps(sorted(roots - {'tide_oracle', '__main__'} - set(sys.stdlib_module_names))))\n"
    )
    completed = subprocess.run([sys.executable, "-I", "-c", probe], capture_output=True, cwd=tmp_path, timeout=60,
                               check=False)
    assert completed.returncode == 0, completed.stderr.decode()
    assert json.loads(completed.stdout) == []


def test_12_the_v1_evaluation_path_does_not_load_policy_v2(tmp_path):
    probe = (
        "import json, sys\n"
        f"sys.path.insert(0, {str(ORACLE_ROOT)!r})\n"
        "import tide_oracle.cli, tide_oracle.evaluate, tide_oracle.compiler, tide_oracle.invalidation\n"
        "print(json.dumps('tide_oracle.policy_v2' in sys.modules))\n"
    )
    completed = subprocess.run([sys.executable, "-I", "-c", probe], capture_output=True, cwd=tmp_path, timeout=60,
                               check=False)
    assert completed.returncode == 0, completed.stderr.decode()
    assert json.loads(completed.stdout) is False
