"""In-process v2 evaluation (D4.2b): hand-labelled matrix over all four templates.

Expected results are written by hand from the proposal text (deny dominance is
PROVISIONAL; coverage is judged before rules, an ORACLE-READING) and TIDE §6.2.
Nothing comes from B0, A2 or A3.
"""

import ast
import io
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from builders import (AUTHOR_1, COMMIT_A, ISSUE, JIRA_MAPPING, PRINCIPAL, SCOPE, TENANT, anchor, author, commit,
                      issue, link, owner, p14_interpretation_a, ref, result, run, scenario)
from builders_v2 import (AUTHORIZATION_AT, EXPIRES_AT, LINEAGE, data_packet, membership, never, resources_of,
                         result_v2, rule, run_v2, scope, v2_inputs, view_raw)
from tide_oracle.bindings_v2 import parse_resource_bindings
from tide_oracle.compiler import EvidenceLimits, compile_packet
from tide_oracle.compiler_v2 import compile_packet_v2
from tide_oracle.errors import OracleInputError
from tide_oracle.evaluate_v2 import evaluate_packet_v2
from tide_oracle.evidence import Completeness
from tide_oracle.policy_v2 import AuthorityMismatch, AuthorityPin, parse_policy_view
from tide_oracle.schema import parse_packet

READER, OPS = "role:reader", "role:ops"
OTHER_PROJECT = "jira:demo:project:200"


def _all_granted_by_role(packet_dict, role=READER, extra_rules=(), memberships=None):
    rules = [rule("allow", r, role, kind="role") for r in resources_of(packet_dict)] + list(extra_rules)
    return {"rules": rules, "memberships": [membership(role)] if memberships is None else memberships}


def _coverage_gap(packet_dict, resource, **failure):
    """The full scope minus ``resource``, plus a second scope listing it with the given failure."""
    rest = [r for r in resources_of(packet_dict) if r != resource]
    return [scope(rest), scope([resource], "scope:gap", **failure)] if failure else [scope(rest)]


# --------------------------------------------------------------------------- service_owners

O1, O2 = owner("o1", "user:alice"), owner("o2", "user:bob")
OWNERS = scenario("service_owners", [O1, O2])
BOTH_OWNERS = {"status": "exact", "rows": [{"owner_id": "user:alice", "witnesses": [ref(O1)]},
                                           {"owner_id": "user:bob", "witnesses": [ref(O2)]}]}
ALICE_ONLY = {"status": "exact", "rows": [{"owner_id": "user:alice", "witnesses": [ref(O1)]}]}
UNAVAILABLE = {"status": "unavailable"}


def test_owners_role_grant_reveals_both_rows():
    assert result_v2(OWNERS, **_all_granted_by_role(OWNERS)) == BOTH_OWNERS


def test_owners_role_deny_hides_one_row():
    deny = rule("deny", "acl:o2", OPS, kind="role")
    assert result_v2(OWNERS, **_all_granted_by_role(OWNERS, extra_rules=[deny],
                                                    memberships=[membership(READER), membership(OPS)])) == ALICE_ONLY


def test_owners_direct_allow_plus_role_deny_on_a_source_hides_the_row_provisional():
    rules = [rule("allow", r) for r in resources_of(OWNERS)] + [rule("deny", "src-acl:o2:1", OPS, kind="role")]
    assert result_v2(OWNERS, rules=rules, memberships=[membership(OPS)]) == ALICE_ONLY


def test_owners_direct_deny_beats_role_allow():
    extra = [rule("deny", "acl:o2")]
    assert result_v2(OWNERS, **_all_granted_by_role(OWNERS, extra_rules=extra)) == ALICE_ONLY


def test_owners_foreign_tenant_or_other_principal_membership_grants_nothing():
    for held in (membership(READER, tenant="t:beta"), membership(READER, "p:someone-else")):
        assert result_v2(OWNERS, **_all_granted_by_role(OWNERS, memberships=[held])) == {"status": "exact", "rows": []}


def test_owners_no_rule_is_default_deny_an_exact_empty_set():
    assert result_v2(OWNERS, rules=[]) == {"status": "exact", "rows": []}


@pytest.mark.parametrize("failure", [{"coverage": "unknown"}, {"available": False}, {}],
                         ids=["unknown", "unavailable", "unlisted"])
def test_owners_uncertified_coverage_of_a_candidate_makes_the_read_unavailable(failure):
    assert result_v2(OWNERS, scopes=_coverage_gap(OWNERS, "acl:o2", **failure)) == UNAVAILABLE


def test_owners_an_explicitly_expired_scope_makes_the_read_unavailable():
    assert result_v2(OWNERS, expired=lambda s: True) == UNAVAILABLE
    gap = _coverage_gap(OWNERS, "acl:o2", coverage="complete")
    assert result_v2(OWNERS, scopes=gap, expired=lambda s: s.scope_id == "scope:gap") == UNAVAILABLE


def test_owners_a_deny_under_unknown_coverage_is_still_unavailable_oracle_reading():
    rules = [rule("allow", "acl:o1"), rule("allow", "src-acl:o1:1"), rule("allow", "src-acl:o2:1"),
             rule("deny", "acl:o2")]
    assert result_v2(OWNERS, rules=rules, scopes=_coverage_gap(OWNERS, "acl:o2", coverage="unknown")) == UNAVAILABLE


def test_owners_a_certified_deny_on_another_required_resource_excludes_the_fact_despite_unknown_coverage():
    """Proposed C-06: an indeterminate decision gives unavailable "unless another required decision definitively
    excludes the atom". Here o2's source resource is certified and has no grant (default deny)."""
    rules = [rule("allow", "acl:o1"), rule("allow", "src-acl:o1:1"), rule("deny", "acl:o2")]
    assert result_v2(OWNERS, rules=rules, scopes=_coverage_gap(OWNERS, "acl:o2", coverage="unknown")) == ALICE_ONLY


def test_owners_coverage_of_a_non_candidate_does_not_matter():
    world = scenario("service_owners", [O1, O2, owner("x1", "user:zed", service="svc:other")])
    assert result_v2(world, scopes=_coverage_gap(world, "acl:x1", coverage="unknown")) == BOTH_OWNERS


@pytest.mark.parametrize("reading, expected", [
    (lambda s: datetime.fromisoformat(AUTHORIZATION_AT) >= s.expires_at, UNAVAILABLE),
    (lambda s: datetime.fromisoformat(AUTHORIZATION_AT) > s.expires_at, BOTH_OWNERS),
], ids=["inclusive-reading", "exclusive-reading"])
def test_owners_expiry_at_exactly_authorization_time_depends_on_an_unresolved_reading(reading, expected):
    """UNRESOLVED: the proposal names neither the comparison instant nor its inclusivity. Both candidate readings
    are exercised; the oracle chooses neither."""
    scopes = [scope(resources_of(OWNERS), expires_at=AUTHORIZATION_AT)]
    assert result_v2(OWNERS, scopes=scopes, expired=reading) == expected


# --------------------------------------------------------------------------- open_high_priority / count

I1, I2 = issue("i1", issue="jira:demo:issue:1"), issue("i2", issue="jira:demo:issue:2")


def _members(template):
    return scenario(template, [I1, I2])


def _membership_result(template, *records):
    rows = [{"issue_id": r["fields"]["issue_id"], "witnesses": [[ref(r)]]} for r in records]
    if template == "count_open_high_priority":
        return {"status": "exact", "visible_count": len(rows), "evidence": rows}
    return {"status": "exact", "rows": rows}


MEMBERSHIP = ("open_high_priority", "count_open_high_priority")


@pytest.mark.parametrize("template", MEMBERSHIP)
def test_membership_role_grant_and_role_deny(template):
    world = _members(template)
    assert result_v2(world, **_all_granted_by_role(world)) == _membership_result(template, I1, I2)
    deny = rule("deny", "acl:i2", OPS, kind="role")
    hidden = _all_granted_by_role(world, extra_rules=[deny], memberships=[membership(READER), membership(OPS)])
    assert result_v2(world, **hidden) == _membership_result(template, I1)


@pytest.mark.parametrize("template", MEMBERSHIP)
def test_membership_direct_allow_plus_role_deny_provisional(template):
    world = _members(template)
    rules = [rule("allow", r) for r in resources_of(world)] + [rule("deny", "src-acl:i1:1", OPS, kind="role")]
    assert result_v2(world, rules=rules, memberships=[membership(OPS)]) == _membership_result(template, I2)


@pytest.mark.parametrize("template", MEMBERSHIP)
def test_membership_uncertified_coverage_is_unavailable(template):
    world = _members(template)
    assert result_v2(world, scopes=_coverage_gap(world, "acl:i1", coverage="unknown")) == UNAVAILABLE


@pytest.mark.parametrize("template", MEMBERSHIP)
def test_membership_list_and_count_share_one_authorized_universe(template):
    world = _members(template)
    deny = {"rules": [rule("allow", r) for r in resources_of(world)] + [rule("deny", "acl:i1")]}
    assert result_v2(world, **deny) == _membership_result(template, I2)


@pytest.mark.parametrize("template", MEMBERSHIP)
def test_p14_both_interpretations_are_preserved_under_v2(template):
    """P-14 stays UNRESOLVED: B (the oracle's provisional default) and A are both kept, and v2 changes neither."""
    counterclaim = issue("i1b", issue="jira:demo:issue:1", project=OTHER_PROJECT)
    world = scenario(template, [I1, counterclaim])
    assert result_v2(world) == {"status": "insufficient_data"} == result(world)  # interpretation B
    under_a = p14_interpretation_a(world)
    assert result_v2(under_a) == _membership_result(template, I1) == result(under_a)  # interpretation A


# --------------------------------------------------------------------------- issue_resolvers

ROOT, LINK, COMMIT, AUTHOR = (anchor("root0"), link("link0", COMMIT_A), commit("commit0", COMMIT_A, AUTHOR_1),
                              author("author0", AUTHOR_1))
RESOLVERS = scenario("issue_resolvers", [ROOT, LINK, COMMIT, AUTHOR])
RESOLVED = {"status": "exact", "rows": [{"commit_id": COMMIT_A, "author_id": AUTHOR_1,
                                         "witnesses": [[ref(ROOT), ref(LINK), ref(COMMIT), ref(AUTHOR)]]}]}
NO_RESOLVER = {"status": "exact", "rows": []}


def test_resolvers_role_grant_gives_the_full_join():
    assert result_v2(RESOLVERS, **_all_granted_by_role(RESOLVERS)) == RESOLVED


def test_resolvers_a_role_deny_on_any_atom_removes_the_derivation():
    for resource in ("acl:root0", "acl:link0", "acl:commit0", "src-acl:author0:1"):
        deny = rule("deny", resource, OPS, kind="role")
        settings = _all_granted_by_role(RESOLVERS, extra_rules=[deny],
                                        memberships=[membership(READER), membership(OPS)])
        # a hidden anchor means no derivation exists: exact and empty, like any other hidden atom here
        assert result_v2(RESOLVERS, **settings) == NO_RESOLVER, resource


def test_resolvers_direct_allow_plus_role_deny_on_the_link_provisional():
    rules = [rule("allow", r) for r in resources_of(RESOLVERS)] + [rule("deny", "acl:link0", OPS, kind="role")]
    assert result_v2(RESOLVERS, rules=rules, memberships=[membership(OPS)]) == NO_RESOLVER


@pytest.mark.parametrize("resource", ["acl:link0", "acl:commit0", "src-acl:author0:1"])
def test_resolvers_uncertified_coverage_of_a_join_atom_is_unavailable(resource):
    assert result_v2(RESOLVERS, scopes=_coverage_gap(RESOLVERS, resource, coverage="unknown")) == UNAVAILABLE


# --------------------------------------------------------------------------- refusals

def test_a_packet_carrying_a_v1_policy_is_refused():
    packet = parse_packet(OWNERS)
    _, view, bindings = v2_inputs(OWNERS)
    with pytest.raises(OracleInputError, match="must be null"):
        evaluate_packet_v2(packet, view, bindings, expired=never)


@pytest.mark.parametrize("field, value", [("tenant", "t:beta"), ("principal_id", "p:other"),
                                          ("principal_id", PRINCIPAL.upper())])
def test_tenant_or_principal_mismatch_is_refused(field, value):
    other = {**OWNERS, field: value}
    _, view, bindings = v2_inputs(OWNERS)
    with pytest.raises(OracleInputError, match="tenant or principal"):
        evaluate_packet_v2(data_packet(other), view, bindings, expired=never)


def test_an_epoch_disagreement_between_packet_and_view_is_refused_provisional():
    packet, view, bindings = v2_inputs(OWNERS)
    with pytest.raises(OracleInputError, match="epoch"):
        evaluate_packet_v2(data_packet(OWNERS, epoch=view.policy_epoch + 1), view, bindings, expired=never)


def test_an_authority_pin_must_match_exactly():
    packet, view, bindings = v2_inputs(OWNERS)
    good = AuthorityPin(LINEAGE, view.policy_epoch)
    assert evaluate_packet_v2(packet, view, bindings, expired=never, pin=good).wire()["result"] == BOTH_OWNERS
    for pin, kind in ((AuthorityPin("lineage:other", view.policy_epoch), "lineage"),
                      (AuthorityPin(LINEAGE.upper(), view.policy_epoch), "lineage"),
                      (AuthorityPin(LINEAGE, view.policy_epoch + 1), "epoch"),
                      (AuthorityPin(LINEAGE, view.policy_epoch - 1), "epoch")):
        with pytest.raises(AuthorityMismatch) as caught:
            evaluate_packet_v2(packet, view, bindings, expired=never, pin=pin)
        assert caught.value.kind == kind and "lineage:" not in str(caught.value)


def test_an_authority_pin_is_itself_validated():
    for lineage, epoch in (("", 1), (LINEAGE, True), (LINEAGE, -1), (None, 1)):
        with pytest.raises(OracleInputError):
            AuthorityPin(lineage, epoch)


def test_without_a_pin_lineage_and_epoch_are_carried_not_judged():
    assert result_v2(OWNERS, lineage="lineage:anything") == BOTH_OWNERS


def test_the_committed_head_check_is_inherited():
    late = {**OWNERS, "known_epoch": 7}
    assert result_v2(late) == UNAVAILABLE == result(late)


# --------------------------------------------------------------------------- context and evidence

@pytest.mark.parametrize("world", [OWNERS, _members("open_high_priority"), _members("count_open_high_priority"),
                                   RESOLVERS], ids=["owners", "list", "count", "resolvers"])
def test_context_and_evidence_keep_the_v1_shape(world):
    assert run_v2(world) == run(world)
    packet, view, bindings = v2_inputs(world)
    compiled = compile_packet_v2(packet, view, bindings, expired=never)
    assert compiled.evidence.to_dict() == compile_packet(parse_packet(world)).to_dict()
    assert compiled.to_dict()["policy_authority"] == {
        "lineage_id": LINEAGE, "policy_epoch": 10, "authorization_at": "2026-12-01T12:00:00+00:00",
        "scopes": [["src:policy", "scope:all"]], "earliest_scope_expiry": "2026-12-02T00:00:00+00:00"}


def test_the_authority_record_takes_the_earliest_scope_expiry_over_all_scopes():
    scopes = [scope(resources_of(OWNERS)), scope(["acl:unrelated"], "scope:z", expires_at="2026-12-01T18:00:00Z")]
    packet, view, bindings = v2_inputs(OWNERS, scopes=scopes)
    authority = compile_packet_v2(packet, view, bindings, expired=never).authority
    assert authority.scopes == (("src:policy", "scope:all"), ("src:policy", "scope:z"))
    assert authority.earliest_scope_expiry.isoformat() == "2026-12-01T18:00:00+00:00"


def test_evidence_limits_reach_the_v2_compiler():
    packet, view, bindings = v2_inputs(OWNERS)
    compiled = compile_packet_v2(packet, view, bindings, expired=never, limits=EvidenceLimits(max_witnesses=1))
    evidence = compiled.evidence
    assert (evidence.status.value, evidence.completeness, evidence.reason, evidence.bundle) == (
        "exact", Completeness.INCOMPLETE, "evidence_budget_exceeded", None)
    assert compiled.to_dict()["policy_authority"]["policy_epoch"] == 10


def test_a_v2_policy_epoch_reaches_the_bundle():
    packet, view, bindings = v2_inputs(OWNERS, epoch=42)
    bundle = compile_packet_v2(packet, view, bindings, expired=never).evidence.bundle
    assert bundle.policy_epoch == 42 and bundle.context["policy_epoch"] == 42


def test_guards_are_unchanged_by_v2():
    for world in (OWNERS, _members("open_high_priority"), RESOLVERS):
        packet, view, bindings = v2_inputs(world)
        v2 = compile_packet_v2(packet, view, bindings, expired=never).evidence.bundle.guards
        assert v2 == compile_packet(parse_packet(world)).bundle.guards
    four = compile_packet_v2(*v2_inputs(_members("count_open_high_priority")), expired=never).evidence.bundle.guards
    assert len(four) == 4  # all four provisional C-09 membership guards


# --------------------------------------------------------------------------- independence

ORACLE_ROOT = Path(__file__).resolve().parents[1]
V2_MODULES = ("policy_v2", "bindings_v2", "evaluate_v2", "compiler_v2", "invalidation_v2", "transitions_v2")


def test_no_v1_module_imports_a_v2_module():
    for path in sorted((ORACLE_ROOT / "tide_oracle").rglob("*.py")):
        if path.stem in V2_MODULES:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = []
            if isinstance(node, ast.ImportFrom):
                names = [node.module or "", *(alias.name for alias in node.names)]
            elif isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            assert not any(part in V2_MODULES for name in names for part in name.split(".")), path


def test_running_the_v1_entry_point_loads_no_v2_module(tmp_path):
    stdin = json.dumps([OWNERS]).encode()
    probe = (
        "import io, json, sys\n"
        f"sys.path.insert(0, {str(ORACLE_ROOT)!r})\n"
        f"sys.stdin = io.TextIOWrapper(io.BytesIO({stdin!r}))\n"
        "sys.stdout = io.TextIOWrapper(io.BytesIO())\n"
        "from tide_oracle.cli import main\n"
        f"code = main(['--evidence={(tmp_path / 'e.json').as_posix()}',\n"
        f"             '--trace={(tmp_path / 't.json').as_posix()}'])\n"
        f"loaded = sorted(n for n in sys.modules if n.split('.')[-1] in {V2_MODULES!r})\n"
        "sys.__stdout__.write(json.dumps([code, loaded]))\n"
    )
    completed = subprocess.run([sys.executable, "-I", "-c", probe], capture_output=True, cwd=tmp_path, timeout=60,
                               check=False)
    assert completed.returncode == 0, completed.stderr.decode()
    assert json.loads(completed.stdout) == [0, []]


def test_v2_modules_load_only_the_standard_library_and_the_oracle(tmp_path):
    probe = (
        "import json, sys\n"
        f"sys.path.insert(0, {str(ORACLE_ROOT)!r})\n"
        + "".join(f"import tide_oracle.{name}\n" for name in V2_MODULES)
        + "roots = {name.split('.')[0] for name in sys.modules}\n"
        "print(json.dumps(sorted(roots - {'tide_oracle', '__main__'} - set(sys.stdlib_module_names))))\n"
    )
    completed = subprocess.run([sys.executable, "-I", "-c", probe], capture_output=True, cwd=tmp_path, timeout=60,
                               check=False)
    assert completed.returncode == 0, completed.stderr.decode()
    assert json.loads(completed.stdout) == []
