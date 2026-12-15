"""Policy transitions (D4.3 M1): hand-labelled ``diff_views`` cases.

Expected values are written by hand. Violations come only from rules TIDE v1.0
establishes (monotonic epochs, §11; a policy change increments the epoch, §8.2).
Membership, scope, lineage and expiry changes are observations or explicit
inputs, never violations.
"""

import ast
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from builders import PRINCIPAL, TENANT
from builders_v2 import AUTHORIZATION_AT, membership, never, rule, scope
from tide_oracle.acl import Decision
from tide_oracle.policy_v2 import DRAFT_REVISION, AuthorityMismatch, AuthorityPin, parse_policy_view
from tide_oracle.transitions_v2 import (ChangeKind, Consistency, ResourceChange, TransitionInput, diff_views,
                                        policy_resources)

ALLOW, DENY, INDET = Decision.ALLOW, Decision.DENY, Decision.INDETERMINATE
R1, R2, R3 = "acl:r1", "acl:r2", "acl:r3"
READER, AUDITOR = "role:reader", "role:auditor"
LINEAGE = "lineage:test"
PLAIN = TransitionInput(never, never)


def _view(rules=(), memberships=(), scopes=None, *, epoch=10, lineage=LINEAGE, authorization_at=AUTHORIZATION_AT,
          principal=PRINCIPAL, tenant=TENANT):
    return parse_policy_view({
        "schema_version": DRAFT_REVISION, "tenant_id": tenant, "principal_id": principal, "lineage_id": lineage,
        "policy_epoch": epoch, "action": "read", "memberships": list(memberships), "rules": list(rules),
        "scopes": [scope([R1, R2, R3])] if scopes is None else list(scopes), "authorization_at": authorization_at})


BASE_RULES = [rule("allow", R1), rule("allow", R2)]  # R3 listed but not granted: DENY
BASE = _view(BASE_RULES)


def _diff(after, before=BASE, transition=PLAIN, **kwargs):
    return diff_views(before, after, transition, **kwargs)


def _changes(report):
    return [(c.resource_id, c.before, c.after, c.kind) for c in report.changes]


# --------------------------------------------------------------------------- unchanged

def test_an_identical_transition_reports_nothing():
    report = _diff(_view(BASE_RULES))
    assert (report.consistency, report.violations, report.observations, report.changes, report.fences) == (
        Consistency.CONSISTENT, (), (), (), ())
    assert report.decisions_unchanged and not report.epoch_fence_moved
    assert not report.structural.authority_content_changed


def test_an_epoch_only_change_moves_only_the_epoch_fence():
    report = _diff(_view(BASE_RULES, epoch=11))
    assert (report.consistency, report.fences, report.changes, report.observations) == (
        Consistency.CONSISTENT, ("policy_epoch",), (), ())
    assert report.epoch_fence_moved and report.decisions_unchanged


def test_an_epoch_jump_larger_than_one_is_consistent():
    assert _diff(_view(BASE_RULES, epoch=500)).consistency is Consistency.CONSISTENT


# --------------------------------------------------------------------------- grants

def test_adding_a_grant_on_a_denied_listed_resource_is_a_grant():
    report = _diff(_view(BASE_RULES + [rule("allow", R3)], epoch=11))
    assert _changes(report) == [(R3, DENY, ALLOW, ChangeKind.GRANT)]
    assert report.structural.rules_added == (parse_policy_view_rule("allow", R3),)
    assert (report.consistency, report.fences) == (Consistency.CONSISTENT, ("policy_epoch",))


def test_adding_a_grant_under_an_applicable_deny_changes_no_decision_provisional():
    before = _view(BASE_RULES + [rule("deny", R3)])
    report = _diff(_view(BASE_RULES + [rule("deny", R3), rule("allow", R3)], epoch=11), before)
    assert report.changes == () and len(report.structural.rules_added) == 1


def test_adding_a_grant_under_unknown_coverage_changes_no_decision():
    scopes = [scope([R1, R2]), scope([R3], "scope:gap", coverage="unknown")]
    report = _diff(_view(BASE_RULES + [rule("allow", R3)], scopes=scopes, epoch=11), _view(BASE_RULES, scopes=scopes))
    assert report.changes == ()


def test_adding_a_grant_on_a_resource_no_scope_lists_changes_no_decision():
    report = _diff(_view(BASE_RULES + [rule("allow", "acl:nowhere")], epoch=11))
    assert report.changes == () and "acl:nowhere" in policy_resources(BASE, _view(BASE_RULES + [
        rule("allow", "acl:nowhere")]))


def test_a_grant_through_a_newly_held_role_is_a_grant():
    report = _diff(_view(BASE_RULES + [rule("allow", R3, READER, kind="role")], [membership(READER)], epoch=11))
    assert _changes(report) == [(R3, DENY, ALLOW, ChangeKind.GRANT)]
    assert len(report.structural.memberships_added) == 1


def test_dropping_a_denying_role_acts_as_a_grant():
    before = _view(BASE_RULES + [rule("allow", R3), rule("deny", R3, AUDITOR, kind="role")], [membership(AUDITOR)])
    after = _view(BASE_RULES + [rule("allow", R3), rule("deny", R3, AUDITOR, kind="role")], epoch=11)
    assert _changes(_diff(after, before)) == [(R3, DENY, ALLOW, ChangeKind.GRANT)]


# --------------------------------------------------------------------------- revocations

def test_removing_a_grant_is_a_revoke():
    assert _changes(_diff(_view([rule("allow", R1)], epoch=11))) == [(R2, ALLOW, DENY, ChangeKind.REVOKE)]


def test_removing_a_grant_while_a_role_grant_remains_changes_no_decision():
    before = _view(BASE_RULES + [rule("allow", R2, READER, kind="role")], [membership(READER)])
    after = _view([rule("allow", R1), rule("allow", R2, READER, kind="role")], [membership(READER)], epoch=11)
    assert _diff(after, before).changes == ()


def test_a_role_deny_added_over_a_direct_allow_is_a_revoke_provisional():
    after = _view(BASE_RULES + [rule("deny", R1, AUDITOR, kind="role")], [membership(AUDITOR)], epoch=11)
    assert _changes(_diff(after)) == [(R1, ALLOW, DENY, ChangeKind.REVOKE)]


# --------------------------------------------------------------------------- replacements

def test_an_equivalent_rewrite_from_user_to_role_rules_changes_no_decision():
    after = _view([rule("allow", R1, READER, kind="role"), rule("allow", R2, READER, kind="role")],
                  [membership(READER)], epoch=11)
    report = _diff(after)
    assert report.changes == ()
    assert (len(report.structural.rules_added), len(report.structural.rules_removed)) == (2, 2)


def test_moving_a_grant_to_another_resource_is_a_revoke_and_a_grant():
    report = _diff(_view([rule("allow", R1), rule("allow", R3)], epoch=11))
    assert _changes(report) == [(R2, ALLOW, DENY, ChangeKind.REVOKE), (R3, DENY, ALLOW, ChangeKind.GRANT)]


# --------------------------------------------------------------------------- coverage scopes and expiry

@pytest.mark.parametrize("failure", [{"coverage": "unknown"}, {"available": False}])
def test_coverage_loss_of_a_granted_and_a_denied_resource(failure):
    scopes = [scope([R1]), scope([R2, R3], "scope:gap", **failure)]
    report = _diff(_view(BASE_RULES, scopes=scopes, epoch=11))
    assert _changes(report) == [(R2, ALLOW, INDET, ChangeKind.COVERAGE_LOSS),
                                (R3, DENY, INDET, ChangeKind.COVERAGE_LOSS)]
    assert report.structural.scopes_added == (("src:policy", "scope:gap"),)
    assert report.structural.scopes_changed == (("src:policy", "scope:all"),)


def test_coverage_restore_including_a_newly_listed_resource():
    before = _view(BASE_RULES, scopes=[scope([R1]), scope([R2], "scope:gap", coverage="unknown")])
    report = _diff(_view(BASE_RULES, epoch=11), before)
    assert _changes(report) == [(R2, INDET, ALLOW, ChangeKind.COVERAGE_RESTORE),
                                (R3, INDET, DENY, ChangeKind.COVERAGE_RESTORE)]
    assert report.structural.scopes_removed == (("src:policy", "scope:gap"),)


def test_an_expiry_judgment_alone_changes_decisions_without_any_structural_change():
    report = _diff(_view(BASE_RULES), transition=TransitionInput(never, lambda s: True))
    assert [c.kind for c in report.changes] == [ChangeKind.COVERAGE_LOSS] * 3
    assert report.fences == () and not report.structural.authority_content_changed


@pytest.mark.parametrize("reading, lost", [
    (lambda s: datetime.fromisoformat(AUTHORIZATION_AT) >= s.expires_at, True),
    (lambda s: datetime.fromisoformat(AUTHORIZATION_AT) > s.expires_at, False),
], ids=["inclusive", "exclusive"])
def test_an_expiry_moved_to_the_request_time_depends_on_the_unresolved_reading(reading, lost):
    after = _view(BASE_RULES, scopes=[scope([R1, R2, R3], expires_at=AUTHORIZATION_AT)], epoch=11)
    report = _diff(after, transition=TransitionInput(never, reading))
    assert bool(report.changes) is lost
    assert report.structural.scopes_changed == (("src:policy", "scope:all"),)


# --------------------------------------------------------------------------- epoch rules (established only)

def test_rules_changed_without_an_epoch_advance_is_inconsistent():
    report = _diff(_view(BASE_RULES + [rule("allow", R3)]))
    assert (report.consistency, report.violations) == (Consistency.INCONSISTENT,
                                                       ("rules_changed_without_epoch_advance",))
    assert _changes(report) == [(R3, DENY, ALLOW, ChangeKind.GRANT)]  # still reported in full


def test_a_rule_change_for_another_subject_of_the_tenant_also_needs_an_epoch_advance():
    report = _diff(_view(BASE_RULES + [rule("allow", R3, "p:someone-else")]))
    assert report.violations == ("rules_changed_without_epoch_advance",) and report.changes == ()


def test_an_epoch_regression_is_inconsistent():
    report = _diff(_view(BASE_RULES, epoch=9))
    assert (report.consistency, report.violations, report.fences) == (
        Consistency.INCONSISTENT, ("epoch_regression",), ("policy_epoch",))


def test_an_epoch_regression_with_changed_rules_reports_both_violations():
    report = _diff(_view([rule("allow", R1)], epoch=3))
    assert report.violations == ("epoch_regression", "rules_changed_without_epoch_advance")


def test_membership_changes_at_one_epoch_are_only_an_observation():
    report = _diff(_view(BASE_RULES, [membership(READER)]))
    assert (report.consistency, report.violations, report.observations) == (
        Consistency.CONSISTENT, (), ("memberships_changed_without_epoch_advance",))


def test_scope_changes_at_one_epoch_are_only_an_observation():
    report = _diff(_view(BASE_RULES, scopes=[scope([R1, R2, R3], expires_at="2026-12-03T00:00:00Z")]))
    assert (report.consistency, report.observations) == (
        Consistency.CONSISTENT, ("scopes_changed_without_epoch_advance",))


def test_records_of_another_tenant_are_only_an_observation():
    report = _diff(_view(BASE_RULES + [rule("allow", R1, tenant="t:beta")], [membership(READER, tenant="t:beta")]))
    assert (report.consistency, report.violations, report.observations, report.changes) == (
        Consistency.CONSISTENT, (), ("other_tenant_records_changed",), ())


def test_a_changed_request_time_is_only_an_observation_and_moves_no_fence():
    report = _diff(_view(BASE_RULES, authorization_at="2026-12-01T13:00:00Z"))
    assert (report.consistency, report.observations, report.fences) == (
        Consistency.CONSISTENT, ("authorization_time_changed",), ())


# --------------------------------------------------------------------------- B2 in D4.3: fences that actually moved

def test_b2_same_epoch_content_change_reports_policy_view_not_policy_epoch():
    """D4.2b's standalone ``assess_policy_v2`` reports ``policy_epoch`` here (finding B2); it is unchanged.
    D4.3 reports only stamps that moved."""
    assert _diff(_view(BASE_RULES, [membership(READER)])).fences == ("policy_view",)
    assert _diff(_view(BASE_RULES + [rule("allow", R3)])).fences == ("policy_view",)
    assert _diff(_view(BASE_RULES + [rule("allow", R3)], epoch=11)).fences == ("policy_epoch",)


# --------------------------------------------------------------------------- lineage and pins

def test_a_lineage_change_is_never_ordered_or_judged():
    report = _diff(_view([rule("allow", R1)], epoch=1, lineage="lineage:restored"))
    assert (report.consistency, report.violations, report.fences) == (
        Consistency.LINEAGE_CHANGED, (), ("policy_lineage", "policy_epoch"))
    assert _changes(report) == [(R2, ALLOW, DENY, ChangeKind.REVOKE)]
    same_epoch = _diff(_view(BASE_RULES, lineage="lineage:restored"))
    assert same_epoch.fences == ("policy_lineage",)


def test_authority_pins_are_checked_on_both_sides():
    after = _view(BASE_RULES, epoch=11)
    good = TransitionInput(never, never, AuthorityPin(LINEAGE, 10), AuthorityPin(LINEAGE, 11))
    assert _diff(after, transition=good).consistency is Consistency.CONSISTENT
    for pins, kind in (((AuthorityPin(LINEAGE, 11), None), "epoch"), ((None, AuthorityPin(LINEAGE, 10)), "epoch"),
                       ((AuthorityPin("lineage:x", 10), None), "lineage"),
                       ((None, AuthorityPin("lineage:x", 11)), "lineage")):
        with pytest.raises(AuthorityMismatch) as caught:
            _diff(after, transition=TransitionInput(never, never, *pins))
        assert caught.value.kind == kind


# --------------------------------------------------------------------------- misuse and incomplete input

def test_views_of_two_principals_or_tenants_are_refused():
    for other in (_view(BASE_RULES, principal="p:other"), _view(BASE_RULES, tenant="t:beta")):
        with pytest.raises(ValueError, match="one principal"):
            _diff(other)


def test_expiry_judgments_are_required_and_must_be_callable():
    with pytest.raises(TypeError):
        TransitionInput(never)  # type: ignore[call-arg]
    with pytest.raises(TypeError, match="callables"):
        TransitionInput(never, None)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="AuthorityPin"):
        TransitionInput(never, never, ("lineage", 1))  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="must return a bool"):
        _diff(_view(BASE_RULES), transition=TransitionInput(never, lambda s: None))
    with pytest.raises(TypeError, match="TransitionInput"):
        diff_views(BASE, BASE, (never, never))  # type: ignore[arg-type]


def test_a_resource_restriction_limits_the_comparison():
    after = _view([rule("allow", R1), rule("allow", R3)], epoch=11)
    assert _changes(_diff(after, resources=frozenset({R3}))) == [(R3, DENY, ALLOW, ChangeKind.GRANT)]
    assert _diff(after, resources=frozenset()).changes == ()
    with pytest.raises(TypeError, match="strings"):
        _diff(after, resources=frozenset({1}))


def test_identifiers_stay_byte_distinct():
    report = _diff(_view(BASE_RULES + [rule("allow", "acl:R3")], epoch=11))
    assert report.changes == ()  # "acl:R3" is not R3 and no scope lists it


# --------------------------------------------------------------------------- determinism and symmetry (single cases)

def test_the_report_is_deterministic_and_immutable():
    after = _view([rule("allow", R1), rule("allow", R3)], [membership(READER)], epoch=11)
    first, second = _diff(after), diff_views(_view(BASE_RULES), _view([rule("allow", R3), rule("allow", R1)],
                                                                       [membership(READER)], epoch=11), PLAIN)
    assert first == second and hash(first.changes) == hash(second.changes)
    with pytest.raises(AttributeError):
        first.consistency = Consistency.INCONSISTENT  # type: ignore[misc]


def test_reversing_a_transition_swaps_each_change():
    after = _view([rule("allow", R1), rule("allow", R3)], scopes=[scope([R1, R3]), scope([R2], "s2",
                                                                  coverage="unknown")], epoch=11)
    forward, backward = _diff(after), diff_views(after, BASE, PLAIN)
    swap = {ChangeKind.GRANT: ChangeKind.REVOKE, ChangeKind.REVOKE: ChangeKind.GRANT,
            ChangeKind.COVERAGE_LOSS: ChangeKind.COVERAGE_RESTORE,
            ChangeKind.COVERAGE_RESTORE: ChangeKind.COVERAGE_LOSS}
    assert [(c.resource_id, c.after, c.before, swap[c.kind]) for c in forward.changes] == _changes(backward)
    assert (forward.consistency, backward.consistency) == (Consistency.CONSISTENT, Consistency.INCONSISTENT)


# --------------------------------------------------------------------------- independence

ORACLE_ROOT = Path(__file__).resolve().parents[1]
MODULE = ORACLE_ROOT / "tide_oracle" / "transitions_v2.py"


def test_transitions_import_only_the_standard_library_and_oracle_modules():
    tree = ast.parse(MODULE.read_text(encoding="utf-8"))
    absolute = {alias.name.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.Import)
                for alias in node.names}
    absolute |= {node.module.split(".")[0] for node in ast.walk(tree)
                 if isinstance(node, ast.ImportFrom) and not node.level}
    relative = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.level}
    assert absolute <= set(sys.stdlib_module_names)
    assert relative == {"acl", "bindings_v2", "canonical", "compiler", "compiler_v2", "invalidation",
                        "invalidation_v2", "materialize", "policy_v2", "schema"}


def test_no_other_oracle_module_imports_transitions(tmp_path):
    for path in sorted((ORACLE_ROOT / "tide_oracle").rglob("*.py")):
        if path != MODULE:
            assert "transitions_v2" not in path.read_text(encoding="utf-8"), path
    probe = (
        "import json, sys\n"
        f"sys.path.insert(0, {str(ORACLE_ROOT)!r})\n"
        "import tide_oracle.transitions_v2\n"
        "roots = {name.split('.')[0] for name in sys.modules}\n"
        "print(json.dumps(sorted(roots - {'tide_oracle', '__main__'} - set(sys.stdlib_module_names))))\n"
    )
    completed = subprocess.run([sys.executable, "-I", "-c", probe], capture_output=True, cwd=tmp_path, timeout=60,
                               check=False)
    assert completed.returncode == 0, completed.stderr.decode()
    assert json.loads(completed.stdout) == []


def parse_policy_view_rule(effect, resource):
    """The parsed form of a builder rule (for structural assertions)."""
    return _view([rule(effect, resource)]).rules[0]
