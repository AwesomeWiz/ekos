"""Policy transitions (D4.3 M3): hypotheses G, R, L and C. Independent research evidence, not semantics.

A transition is classified by its *decision changes* (``diff_views``), never by
the edit that produced it. "Pure" means every change has one kind. A failure
is ``insufficient_data`` or ``unavailable``. Results are fresh compilations
under each view (``compile_packet_v2``); "identical" compares the whole
compiled evidence except the two stamps that only name the policy epoch.

Support legend: ESTABLISHED (TIDE v1.0 text), PROPOSED (C-06, C-08 v2 draft,
O-23: not approved), PROVISIONAL (an oracle reading recorded in D4.2a/D4.2b),
UNRESOLVED (no decision exists), DERIVED (follows from the evaluator, not a
contract).

G (grants). A pure GRANT transition (DENY->ALLOW only) never turns a failure
  into ``exact``. DERIVED: the v2 analogue of D4.1 E4. Argument: a grant only
  makes hidden facts readable or (through C-06 combination with an
  indeterminate resource) indeterminate; every failure cause is a consulted
  readable fact or a consulted indeterminate decision, and the facts a query
  consults only grow with visibility. Depends on PROPOSED C-06 (indeterminate
  makes the read unavailable). RESULT: holds on every tested input; no
  counterexample. A grant can still turn ``exact`` into a failure.

R (revocations). A pure REVOKE transition can turn a failure into ``exact``:
  hiding the conflicting, observed-time or overlapping fact (insufficient_data
  or unavailable -> exact), or excluding an indeterminate fact by a certified
  deny on another of its resources (PROPOSED C-06 "another required decision
  definitively excludes"; deny dominance PROVISIONAL). RESULT: confirmed by
  hand-labelled and seeded cases. R' (bound): a pure REVOKE transition never
  turns ``exact`` into a failure. R' is G read backwards (results are functions
  of the view, so G on the pair (after, before) is R' on (before, after)); no
  reversibility of transitions is claimed. RESULT: holds; no counterexample.

L (coverage loss). As first stated ("coverage loss gives unavailable unless
  C-06 exclusion applies") L is FALSE: counterexamples are facts the query
  never consults (another service, a commit no visible link names, links of a
  hidden anchor), facts outside the read point (not valid at ``t``, not known
  at ``k``), facts of another tenant, resources no fact needs, and under P-14
  interpretation A an effective assertion in another project. Refined L, which
  is tested: a pure COVERAGE_LOSS transition yields ``unavailable`` or a result
  identical to the one before. RESULT: holds; no counterexample. Which facts
  are "relevant" to coverage is UNRESOLVED; the observed reading is "consulted
  by the query at the read point". ``insufficient_data -> unavailable`` relies
  on the inherited failure order (P-17, UNRESOLVED), and a certified deny
  stops excluding once its own resource loses coverage (coverage judged
  before rules, PROVISIONAL).

C (coverage restore). A pure COVERAGE_RESTORE transition can turn
  ``unavailable`` into ``exact`` (and into ``insufficient_data``). RESULT:
  confirmed; this is the case D4.1 E4 anticipated ("a future policy model with
  indeterminate coverage can break it"), reached by a restore, not a grant.
  C' (bound): a pure restore changes the result only if it was
  ``unavailable``. C' is refined L read backwards. RESULT: holds.

Expiry instants are explicit judgments here (UNRESOLVED); a scope judged
expired behaves as uncertified coverage (PROPOSED). Lineage changes are never
part of a hypothesis transition. Abstentions are never ``unaffected``.
"""

from collections import Counter

import pytest

from builders import (AUTHOR_1, COMMIT_A, COMMIT_B, anchor, author, commit, issue, link, owner, p14_interpretation_a,
                      scenario)
from builders_transitions_v2 import (ELSEWHERE, MEMBERSHIP, PURE, assess, compile_view, evidence_key,
                                     lease_expired, pure_transition, readings, seeded_world, status)
from builders_v2 import never, resources_of, rule, scope, view_raw
from test_authz_properties_v1 import SEEDS, TEMPLATES
from tide_oracle.invalidation import Verdict
from tide_oracle.policy_v2 import parse_policy_view
from tide_oracle.transitions_v2 import ChangeKind, TransitionInput, diff_views

SUITE = "tide-oracle-transitions-v2-hypotheses"
OTHER_PROJECT = "jira:demo:project:200"
ALICE, BOB, CAROL = owner("o1", "user:alice"), owner("o2", "user:bob"), owner("o3", "user:carol")
OBSERVED_BOB = owner("o2", "user:bob", time_basis="observed")
ALICE_V2 = owner("o1", "user:alice", version="2", resource_id="acl:o1:v2")  # a second effective version of o1


def _world(*records, extra=()):
    return scenario("service_owners", list(records), extra_facts=list(extra))


def _raw(world, *, allow=None, deny=(), gap=(), lease=(), epoch=None):
    """Direct user rules; one complete scope over the packet's resources and ELSEWHERE, minus ``gap`` (coverage
    unknown) and ``lease`` (complete, listed separately so an expiry judgment can target it)."""
    everything = [*resources_of(world), ELSEWHERE]
    allowed = resources_of(world) if allow is None else allow
    scopes = [scope([r for r in everything if r not in gap and r not in lease])]
    if gap:
        scopes.append(scope(gap, "scope:gap", coverage="unknown"))
    if lease:
        scopes.append(scope(lease, "scope:lease"))
    return view_raw(world, rules=[rule("allow", r) for r in allowed] + [rule("deny", r) for r in deny],
                    scopes=scopes, epoch=epoch)


def _without(world, *records):
    return [r for r in resources_of(world) if not any(r in (x["resource_id"], x["source"]["resource_id"])
                                                      for x in records)]


def _owners(world, raw, expired=never):
    compiled = compile_view(world, raw, expired=expired)
    if compiled.evidence.bundle is None:
        return status(compiled), None
    return status(compiled), [row["owner_id"] for row in compiled.evidence.bundle.payload["rows"]]


def _kinds(before_raw, after_raw, transition=TransitionInput(never, never)):
    report = diff_views(parse_policy_view(before_raw), parse_policy_view(after_raw), transition)
    return {change.kind for change in report.changes}


# --------------------------------------------------------------------------- G: grants

def test_g_a_grant_does_not_rescue_insufficient_data():
    world = _world(ALICE, OBSERVED_BOB, extra=[CAROL])
    before, after = _raw(world, allow=_without(world, CAROL)), _raw(world, epoch=11)
    assert _kinds(before, after) == {ChangeKind.GRANT}
    assert _owners(world, before) == _owners(world, after) == ("insufficient_data", None)


def test_g_a_grant_does_not_rescue_an_indeterminate_read():
    world = _world(ALICE, BOB, extra=[CAROL])
    before = _raw(world, allow=_without(world, CAROL), gap=["src-acl:o1:1"])
    after = _raw(world, gap=["src-acl:o1:1"], epoch=11)
    assert _kinds(before, after) == {ChangeKind.GRANT}
    assert _owners(world, before) == _owners(world, after) == ("unavailable", None)


def test_g_a_grant_can_turn_exact_into_unavailable_through_c06_combination():
    """Carol is excluded by a certified deny although her source has unknown coverage (deny beats indeterminate).
    Lifting the deny leaves only the indeterminate decision: the read becomes unavailable."""
    world = _world(ALICE, BOB, extra=[CAROL])
    before = _raw(world, deny=["acl:o3"], gap=["src-acl:o3:1"])
    after = _raw(world, gap=["src-acl:o3:1"], epoch=11)
    assert _kinds(before, after) == {ChangeKind.GRANT}
    assert _owners(world, before) == ("exact", ["user:alice", "user:bob"])
    assert _owners(world, after) == ("unavailable", None)


def test_g_holds_only_for_grant_only_transitions():
    """Not a counterexample: the same grant combined with a coverage restore rescues the failure."""
    world = _world(ALICE, BOB, extra=[CAROL])
    before = _raw(world, allow=_without(world, CAROL), gap=["src-acl:o1:1"])
    after = _raw(world, epoch=11)
    assert _kinds(before, after) == {ChangeKind.GRANT, ChangeKind.COVERAGE_RESTORE}
    assert _owners(world, before) == ("unavailable", None)
    assert _owners(world, after) == ("exact", ["user:alice", "user:bob", "user:carol"])


# --------------------------------------------------------------------------- R: revocations

def test_r_a_revocation_turns_insufficient_data_into_exact():
    world = _world(ALICE, OBSERVED_BOB)
    before, after = _raw(world), _raw(world, allow=_without(world, OBSERVED_BOB), epoch=11)
    assert _kinds(before, after) == {ChangeKind.REVOKE}
    assert (_owners(world, before), _owners(world, after)) == (
        ("insufficient_data", None), ("exact", ["user:alice"]))


def test_r_a_revocation_turns_overlapping_versions_into_exact():
    world = _world(ALICE, ALICE_V2)
    before = _raw(world)
    after = _raw(world, allow=[r for r in resources_of(world) if r != "acl:o1:v2"], epoch=11)
    assert _kinds(before, after) == {ChangeKind.REVOKE}
    assert (_owners(world, before), _owners(world, after)) == (("unavailable", None), ("exact", ["user:alice"]))


def test_r_a_certified_deny_excludes_an_indeterminate_fact():
    """PROPOSED C-06: another required decision definitively excludes the fact, so its unknown coverage no
    longer matters. Deny dominance is PROVISIONAL."""
    world = _world(ALICE, BOB)
    before = _raw(world, gap=["src-acl:o2:1"])
    after = _raw(world, gap=["src-acl:o2:1"], deny=["acl:o2"], epoch=11)
    assert _kinds(before, after) == {ChangeKind.REVOKE}
    assert (_owners(world, before), _owners(world, after)) == (("unavailable", None), ("exact", ["user:alice"]))


def test_r_an_unrelated_revocation_leaves_the_failure():
    world = _world(ALICE, OBSERVED_BOB)
    before = _raw(world, allow=[*resources_of(world), ELSEWHERE])
    after = _raw(world, epoch=11)
    assert _kinds(before, after) == {ChangeKind.REVOKE}
    assert _owners(world, before) == _owners(world, after) == ("insufficient_data", None)


def test_r_prime_a_revocation_never_turns_exact_into_a_failure():
    world = _world(ALICE, BOB)
    after = _raw(world, allow=_without(world, BOB), epoch=11)
    assert (_owners(world, _raw(world)), _owners(world, after)) == (
        ("exact", ["user:alice", "user:bob"]), ("exact", ["user:alice"]))


@pytest.mark.parametrize("template", MEMBERSHIP)
def test_r_under_p14_depends_on_the_interpretation(template):
    """UNRESOLVED P-14: revoking a counterclaim in another project rescues B's insufficient_data; under A the
    counterclaim is no candidate, so the result was already exact and does not change."""
    counterclaim = issue("i1b", issue="jira:demo:issue:1", project=OTHER_PROJECT)
    world = scenario(template, [issue("i1"), counterclaim])
    before = view_raw(world, rules=[rule("allow", r) for r in resources_of(world)])
    after = view_raw(world, rules=[rule("allow", r) for r in _without(world, counterclaim)], epoch=11)
    assert _kinds(before, after) == {ChangeKind.REVOKE}
    under_b = [status(compile_view(world, raw)) for raw in (before, after)]
    under_a = [evidence_key(compile_view(p14_interpretation_a(world), raw)) for raw in (before, after)]
    assert under_b == ["insufficient_data", "exact"]
    assert under_a[0] == under_a[1] and under_a[0]["status"] == "exact"


# --------------------------------------------------------------------------- L: coverage loss

def test_l_loss_on_a_witness_turns_exact_into_unavailable():
    world = _world(ALICE, BOB)
    assert _owners(world, _raw(world, gap=["acl:o1"], epoch=11)) == ("unavailable", None)


def test_l_loss_turns_insufficient_data_into_unavailable_by_the_inherited_failure_order():
    """Visibility abstains before the template's own checks (P-17 order, UNRESOLVED and inherited)."""
    world = _world(ALICE, OBSERVED_BOB)
    assert _owners(world, _raw(world)) == ("insufficient_data", None)
    assert _owners(world, _raw(world, gap=["acl:o1"], epoch=11)) == ("unavailable", None)


def test_l_a_certified_deny_on_another_resource_keeps_the_result_identical():
    world = _world(ALICE, BOB, extra=[CAROL])
    before = _raw(world, deny=["acl:o3"])
    after = _raw(world, deny=["acl:o3"], gap=["src-acl:o3:1"], epoch=11)
    assert _kinds(before, after) == {ChangeKind.COVERAGE_LOSS}
    assert evidence_key(compile_view(world, before)) == evidence_key(compile_view(world, after))
    assert _owners(world, after) == ("exact", ["user:alice", "user:bob"])


def test_l_a_deny_stops_excluding_when_its_own_resource_loses_coverage():
    """PROVISIONAL (D4.2a): coverage is judged before rules, so a deny under lost coverage is indeterminate."""
    world = _world(ALICE, BOB, extra=[CAROL])
    after = _raw(world, deny=["acl:o3"], gap=["acl:o3"], epoch=11)
    assert _owners(world, after) == ("unavailable", None)


UNCONSULTED = {
    "other-service": owner("o4", "user:dan", service="svc:billing"),
    "not-valid-at-t": owner("o5", "user:erin", valid_to="2026-01-05T00:00:00Z"),
    "not-known-at-k": owner("o6", "user:fay", tx_to=3),
    "other-tenant": owner("o7", "user:gil", tenant="t:beta"),
}


@pytest.mark.parametrize("name", [*UNCONSULTED, "no-fact"])
def test_l_counterexamples_to_the_first_statement_loss_on_an_unconsulted_resource_changes_nothing(name):
    """Each fact here is readable, never consulted by the query at the read point, and its resource loses
    coverage: no C-06 exclusion is involved, yet the result is identical. The M2 packet resource set includes
    the same-tenant ones (``assess`` reevaluates conservatively); facts of another tenant and ELSEWHERE are not
    in it."""
    extra = [] if name == "no-fact" else [UNCONSULTED[name]]
    world = _world(ALICE, BOB, extra=extra)
    lost = ELSEWHERE if name == "no-fact" else extra[0]["resource_id"]
    before, after = _raw(world), _raw(world, gap=[lost], epoch=11)
    assert _kinds(before, after) == {ChangeKind.COVERAGE_LOSS}
    assert evidence_key(compile_view(world, before)) == evidence_key(compile_view(world, after))
    _, impact = assess(world, before, after)
    in_packet_set = name not in ("other-tenant", "no-fact")
    assert impact.verdict is (Verdict.REEVALUATE if in_packet_set else Verdict.UNAFFECTED)


def test_l_counterexample_staged_relevance_in_issue_resolvers():
    """Links are consulted only once an anchor is visible; commits only when a visible link names them."""
    root, linked, stray = anchor("root0"), link("link0", COMMIT_A), commit("commit9", COMMIT_B, AUTHOR_1)
    world = scenario("issue_resolvers", [root, linked, commit("commit0", COMMIT_A, AUTHOR_1),
                                         author("author0", AUTHOR_1), stray])
    stray_loss = view_raw(world, rules=[rule("allow", r) for r in resources_of(world)],
                          scopes=[scope([r for r in resources_of(world) if r != "acl:commit9"]),
                                  scope(["acl:commit9"], "scope:gap", coverage="unknown")])
    assert status(compile_view(world, stray_loss)) == "exact"
    hidden_anchor = [rule("allow", r) for r in resources_of(world)] + [rule("deny", "acl:root0")]
    link_loss = [scope([r for r in resources_of(world) if r != "acl:link0"]),
                 scope(["acl:link0"], "scope:gap", coverage="unknown")]
    assert compile_view(world, view_raw(world, rules=hidden_anchor, scopes=link_loss)).evidence.bundle.payload == {
        "rows": []}
    assert status(compile_view(world, view_raw(world, rules=hidden_anchor[:-1], scopes=link_loss))) == "unavailable"


@pytest.mark.parametrize("template", MEMBERSHIP)
def test_l_under_p14_depends_on_the_interpretation(template):
    """UNRESOLVED P-14: under B the counterclaim is consulted, so its coverage loss makes the read unavailable;
    under A it is no candidate and nothing changes. Refined L holds under both."""
    counterclaim = issue("i1b", issue="jira:demo:issue:1", project=OTHER_PROJECT)
    world = scenario(template, [issue("i1"), counterclaim])
    rules = [rule("allow", r) for r in resources_of(world)]
    before = view_raw(world, rules=rules)
    after = view_raw(world, rules=rules, epoch=11,
                     scopes=[scope([r for r in resources_of(world) if r != "acl:i1b"]),
                             scope(["acl:i1b"], "scope:gap", coverage="unknown")])
    assert [status(compile_view(world, raw)) for raw in (before, after)] == ["insufficient_data", "unavailable"]
    under_a = p14_interpretation_a(world)
    assert evidence_key(compile_view(under_a, before)) == evidence_key(compile_view(under_a, after))


def test_l_an_expiry_judgment_loses_coverage_like_a_view_change():
    world = _world(ALICE, BOB)
    leased = _raw(world, lease=["acl:o1"])
    transition = TransitionInput(never, lease_expired)
    assert _kinds(leased, leased, transition) == {ChangeKind.COVERAGE_LOSS}
    assert _owners(world, leased, lease_expired) == _owners(world, _raw(world, gap=["acl:o1"])) == (
        "unavailable", None)
    _, impact = assess(world, leased, leased, transition)
    assert (impact.verdict, impact.reasons, impact.fences) == (Verdict.REEVALUATE, ("decision_coverage_loss",), ())


# --------------------------------------------------------------------------- C: coverage restore

def test_c_a_restore_turns_unavailable_into_exact():
    world = _world(ALICE, BOB)
    before, after = _raw(world, gap=["src-acl:o1:1"]), _raw(world, epoch=11)
    assert _kinds(before, after) == {ChangeKind.COVERAGE_RESTORE}
    assert (_owners(world, before), _owners(world, after)) == (
        ("unavailable", None), ("exact", ["user:alice", "user:bob"]))


def test_c_a_restore_turns_unavailable_into_insufficient_data():
    world = _world(ALICE, OBSERVED_BOB)
    assert (_owners(world, _raw(world, gap=["src-acl:o1:1"])), _owners(world, _raw(world, epoch=11))) == (
        ("unavailable", None), ("insufficient_data", None))


def test_c_a_partial_restore_leaves_the_read_unavailable():
    world = _world(ALICE, BOB)
    before = _raw(world, gap=["src-acl:o1:1", "src-acl:o2:1"])
    after = _raw(world, gap=["src-acl:o2:1"], epoch=11)
    assert _kinds(before, after) == {ChangeKind.COVERAGE_RESTORE}
    assert _owners(world, before) == _owners(world, after) == ("unavailable", None)


def test_c_prime_a_restore_of_an_unconsulted_resource_changes_nothing():
    world = _world(ALICE, BOB)
    before, after = _raw(world, gap=[ELSEWHERE]), _raw(world, epoch=11)
    assert _kinds(before, after) == {ChangeKind.COVERAGE_RESTORE}
    assert evidence_key(compile_view(world, before)) == evidence_key(compile_view(world, after))


def test_c_an_expiry_judgment_lifted_restores_coverage():
    world = _world(ALICE, BOB)
    leased = _raw(world, lease=["src-acl:o1:1"])
    transition = TransitionInput(lease_expired, never)
    assert _kinds(leased, leased, transition) == {ChangeKind.COVERAGE_RESTORE}
    assert (_owners(world, leased, lease_expired), _owners(world, leased)) == (
        ("unavailable", None), ("exact", ["user:alice", "user:bob"]))
    _, impact = assess(world, leased, leased, transition)
    assert (impact.verdict, impact.reasons) == (Verdict.REEVALUATE, ("no_complete_evidence",))


# --------------------------------------------------------------------------- seeded sweep

def _sweep():
    seen, checked = Counter(), Counter()
    for template in TEMPLATES:
        for seed in SEEDS:
            packet_dict, rng, before_raw = seeded_world(template, seed, SUITE)
            for kind, expected in PURE.items():
                for _ in range(3):
                    after_raw = pure_transition(before_raw, packet_dict, rng, kind)
                    if after_raw is None or _kinds(before_raw, after_raw) != {expected}:
                        continue
                    for reading, world in readings(template, packet_dict):
                        before, after = compile_view(world, before_raw), compile_view(world, after_raw)
                        same = evidence_key(before) == evidence_key(after)
                        old, new = status(before), status(after)
                        seen[kind, reading, f"{old}->{new}" + ("" if same else ":changed")] += 1
                        checked[kind] += 1
                        if kind == "grant":
                            assert old == "exact" or new != "exact", ("G", template, seed, reading)
                        elif kind == "revoke":
                            assert old != "exact" or new == "exact", ("R'", template, seed, reading)
                        elif kind == "loss":
                            assert new == "unavailable" or same, ("L", template, seed, reading)
                        else:
                            assert old == "unavailable" or same, ("C'", template, seed, reading)
                        _, impact = assess(world, before_raw, after_raw)
                        if impact.verdict is Verdict.UNAFFECTED:
                            assert same, ("unaffected but changed", template, seed, reading, kind)
    return seen, checked


@pytest.fixture(scope="module")
def sweep():
    return _sweep()


def test_g_r_l_c_hold_over_the_seeded_worlds_under_both_p14_readings(sweep):
    seen, checked = sweep
    assert min(checked.values()) >= 400, checked
    failures_under_grant = sum(n for (kind, _, t), n in seen.items() if kind == "grant" and not t.startswith("exact"))
    assert failures_under_grant >= 300, seen


def test_the_existence_claims_are_not_vacuous(sweep):
    seen, _ = sweep

    def count(kind, transition, reading=None):
        return sum(n for (k, r, t), n in seen.items()
                   if k == kind and t.split(":")[0] == transition and reading in (None, r))

    assert count("revoke", "insufficient_data->exact") >= 50 and count("revoke", "unavailable->exact") >= 50
    assert count("restore", "unavailable->exact") >= 50 and count("restore", "unavailable->insufficient_data") >= 20
    assert count("loss", "exact->unavailable") >= 100 and count("loss", "exact->exact") >= 50
    assert count("grant", "exact->unavailable") >= 20 and count("grant", "exact->insufficient_data") >= 20
    for reading in ("A", "B"):  # both P-14 readings reach every existence case on their own
        assert count("revoke", "insufficient_data->exact", reading) >= 10
        assert count("restore", "unavailable->exact", reading) >= 10
        assert count("loss", "exact->unavailable", reading) >= 10
