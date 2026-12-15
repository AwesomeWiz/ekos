"""Policy transitions (D4.3 M3): metamorphic properties of ``diff_views`` and ``assess_policy_transition``.

Each property states why it should hold and its preconditions. "Identical"
compares the whole compiled evidence except the two policy-epoch stamps (see
``builders_transitions_v2.evidence_key``). Support legend as in
``test_transition_hypotheses_v2``. Not asserted anywhere: that verdicts are
symmetric, that a transition can be undone, or that verdicts compose along a
chain of transitions; TIDE v1.0 establishes none of these.

MR1-MR3 unrelated grant, removal, change. Precondition: the resource is needed
  by no fact of the packet (ELSEWHERE, or a resource no scope lists). Why: the
  policy is consulted only for the resources of facts the query reads
  (DERIVED). The "packet" resource set relies on that (PROVISIONAL); the
  "policy" set still reevaluates whenever the decision changed.
MR4 reversal of ``diff_views``: the decision changes of (after, before) are
  those of (before, after) with the sides exchanged. Why: a decision change is
  a pair of per-view decisions (DEFINITIONAL). Assessment is NOT reversed: an
  epoch-advancing transition read backwards regresses the epoch, which is
  refused (ESTABLISHED, TIDE §11). Restricting the resource set filters the
  changes (DEFINITIONAL).
MR5 equivalent representations: views that decide every resource alike
  (direct user rules, role rules, split scopes) give identical evidence, and
  transitions with the same decision changes give the same changes, verdict
  and fresh result. Precondition: checked decision equality. B1 accepts a
  bundle across representations only when the authority reference is equal.
MR6 epoch-only advance: no decision changes, ``policy_epoch`` fence only,
  ``unaffected`` (``reevaluate`` for abstentions). ESTABLISHED: the epoch moves
  (§8.2) and reuse rechecks it (§8.3); the answer itself cannot change.
MR7 same-epoch content changes: same-tenant rule changes are refused
  (ESTABLISHED §8.2); membership, scope and other-tenant changes are
  observations with the ``policy_view`` fence (finding B2; O-23 PROPOSED).
MR8 lineage change: always ``reevaluate`` whatever the content and whatever
  the new epoch, never ordered or judged (C-17, O-23 PROPOSED; UNRESOLVED).
MR9 authority pins: matching pins change nothing; any mismatch raises before a
  judgment (D4.2b PROVISIONAL exact-equality pins).
MR10 expiry: expiring a scope that lists no needed resource changes nothing;
  a scope judged expired, marked unavailable, or of unknown coverage gives the
  same decisions and results (C-08 v2 PROPOSED: all are indeterminate). The
  expiry instant itself is UNRESOLVED and stays an explicit judgment.
MR11 alternative witnesses: hiding or revealing one of several witnesses of a
  row keeps the row but changes the evidence, so the verdict is ``reevaluate``.
MR12 shared evidence: one revocation on a shared source hides every fact that
  needs it; the result equals a fresh evaluation without those facts
  (non-interference, as D4.1 H1).
"""

import copy

import pytest

from builders import AUTHOR_1, COMMIT_A, anchor, author, commit, link, owner, scenario
from builders_transitions_v2 import (ELSEWHERE, assess, bindings, compile_view, evidence_key, pure_transition,
                                     readings, seeded_world, status)
from builders_v2 import data_packet, membership, never, resources_of, rule, scope, view_raw
from test_authz_properties_v1 import SEEDS, TEMPLATES
from tide_oracle.invalidation import Verdict
from tide_oracle.policy_v2 import AuthorityMismatch, AuthorityPin, decide, parse_policy_view
from tide_oracle.transitions_v2 import (ChangeKind, Consistency, InvalidTransition, TransitionInput,
                                        assess_policy_transition, diff_views, policy_resources)

SUITE = "tide-oracle-transitions-v2-metamorphic"
PLAIN = TransitionInput(never, never)
SWAP = {ChangeKind.GRANT: ChangeKind.REVOKE, ChangeKind.REVOKE: ChangeKind.GRANT,
        ChangeKind.COVERAGE_LOSS: ChangeKind.COVERAGE_RESTORE, ChangeKind.COVERAGE_RESTORE: ChangeKind.COVERAGE_LOSS}
ALICE, BOB, CAROL = owner("o1", "user:alice"), owner("o2", "user:bob"), owner("o3", "user:carol")
WORLD = scenario("service_owners", [ALICE, BOB], extra_facts=[CAROL])
VISIBLE = [r for r in resources_of(WORLD) if "o3" not in r]


def _bumped(raw, by=1, **changes):
    after = copy.deepcopy(raw)
    after["policy_epoch"] += by
    after.update(changes)
    return after


def _with_rules(raw, *extra, by=1):
    after = _bumped(raw, by)
    after["rules"] = [*after["rules"], *extra]
    return after


def _certified(raw, resource):
    return decide(parse_policy_view(raw), parse_policy_view(raw).principal, resource, expired=never).value != (
        "indeterminate")


def _report(before_raw, after_raw, transition=PLAIN, **kwargs):
    return diff_views(parse_policy_view(before_raw), parse_policy_view(after_raw), transition, **kwargs)


# --------------------------------------------------------------------------- MR1-MR3, MR6, MR8, MR9: seeded worlds

def _expect_unrelated(world, before_raw, after_raw, changed_kind):
    """The answer is identical; the packet set is unaffected; the policy set sees the decision change."""
    before, after = compile_view(world, before_raw), compile_view(world, after_raw)
    assert evidence_key(before) == evidence_key(after)
    complete = before.evidence.bundle is not None
    _, narrow = assess(world, before_raw, after_raw)
    _, broad = assess(world, before_raw, after_raw, scope_name="policy")
    assert narrow.verdict is (Verdict.UNAFFECTED if complete else Verdict.REEVALUATE)
    if not complete:
        assert broad.reasons == ("no_complete_evidence",)
    elif changed_kind is None:
        assert broad.verdict is Verdict.UNAFFECTED
    else:
        assert (broad.verdict, broad.reasons) == (Verdict.REEVALUATE, (f"decision_{changed_kind.value}",))


def test_mr1_to_mr3_unrelated_grants_removals_and_changes_leave_the_answer_identical():
    checked = 0
    for template in TEMPLATES:
        for seed in SEEDS:
            packet_dict, _, raw = seeded_world(template, seed, SUITE)
            listed = _certified(raw, ELSEWHERE)
            principal, tenant = packet_dict["principal_id"], packet_dict["tenant"]
            granted = _with_rules(raw, rule("allow", ELSEWHERE, principal, tenant=tenant))
            gap = _bumped(raw, scopes=[*raw["scopes"], scope([ELSEWHERE], "scope:lost", coverage="unknown")])
            cases = [
                (raw, granted, ChangeKind.GRANT if listed else None),  # MR1
                (granted, _bumped(granted, rules=raw["rules"]), ChangeKind.REVOKE if listed else None),  # MR2
                (raw, _with_rules(raw, rule("deny", ELSEWHERE, principal, tenant=tenant)), None),  # MR3 deny
                (raw, gap, ChangeKind.COVERAGE_LOSS if listed else None),  # MR3 coverage
                (raw, _with_rules(raw, rule("allow", "acl:listed-nowhere", principal, tenant=tenant)), None),
            ]
            for reading, world in readings(template, packet_dict):
                for before_raw, after_raw, kind in cases:
                    _expect_unrelated(world, before_raw, after_raw, kind)
                    checked += 1
    assert checked >= 2000


def test_mr6_an_epoch_only_advance_changes_nothing_but_the_epoch_fence():
    for template in TEMPLATES:
        for seed in SEEDS:
            packet_dict, rng, raw = seeded_world(template, seed, SUITE)
            after_raw = _bumped(raw, rng.randrange(1, 4))
            report = _report(raw, after_raw)
            assert (report.consistency, report.changes, report.fences) == (
                Consistency.CONSISTENT, (), ("policy_epoch",))
            for _, world in readings(template, packet_dict):
                assert evidence_key(compile_view(world, raw)) == evidence_key(compile_view(world, after_raw))
                complete = compile_view(world, raw).evidence.bundle is not None
                for scope_name in ("packet", "policy"):
                    _, impact = assess(world, raw, after_raw, scope_name=scope_name)
                    assert (impact.verdict, impact.fences) == (
                        Verdict.UNAFFECTED if complete else Verdict.REEVALUATE, ("policy_epoch",))


def test_mr8_a_lineage_change_always_reevaluates_and_is_never_ordered():
    for template in TEMPLATES:
        for seed in SEEDS:
            packet_dict, rng, raw = seeded_world(template, seed, SUITE)
            kind = rng.choice(list(("grant", "revoke", "loss", "restore")))
            content = pure_transition(raw, packet_dict, rng, kind) or copy.deepcopy(raw)
            for epoch in (raw["policy_epoch"] - 1, raw["policy_epoch"], raw["policy_epoch"] + 5):
                after_raw = {**content, "lineage_id": "lineage:other", "policy_epoch": epoch}
                for scope_name in ("packet", "policy"):
                    report, impact = assess(packet_dict, raw, after_raw, scope_name=scope_name)
                    assert (report.consistency, report.violations) == (Consistency.LINEAGE_CHANGED, ())
                    assert (impact.verdict, impact.reasons) == (Verdict.REEVALUATE, ("authority_lineage_changed",))
                    assert impact.fences == (("policy_lineage",) if epoch == raw["policy_epoch"]
                                             else ("policy_lineage", "policy_epoch"))


def test_mr9_matching_pins_change_nothing_and_a_mismatch_gives_no_judgment():
    for template in TEMPLATES:
        for seed in SEEDS[:25]:
            packet_dict, rng, raw = seeded_world(template, seed, SUITE)
            after_raw = pure_transition(raw, packet_dict, rng, "revoke") or _bumped(raw)
            before, after = parse_policy_view(raw), parse_policy_view(after_raw)
            pinned = TransitionInput(never, never, AuthorityPin(before.lineage_id, before.policy_epoch),
                                     AuthorityPin(after.lineage_id, after.policy_epoch))
            assert assess(packet_dict, raw, after_raw, pinned) == assess(packet_dict, raw, after_raw)
            assert _report(raw, after_raw, pinned) == _report(raw, after_raw)
            for wrong in (TransitionInput(never, never, AuthorityPin(before.lineage_id, after.policy_epoch + 1)),
                          TransitionInput(never, never, None, AuthorityPin("lineage:other", after.policy_epoch))):
                with pytest.raises(AuthorityMismatch):
                    assess(packet_dict, raw, after_raw, wrong)


def test_mr9_a_pin_mismatch_is_reported_before_the_before_view_recompilation():
    """Pins are step 1: a wrong ``after`` pin is reported as such even when the bundle is also not from the
    ``before`` view (which alone would raise ``InvalidTransition``)."""
    other_before = parse_policy_view(_with_rules(DIRECT, rule("deny", "acl:o2"), by=0))
    wrong_after = TransitionInput(never, never, None, AuthorityPin("lineage:other", other_before.policy_epoch))
    compiled, packet = compile_view(WORLD, DIRECT), data_packet(WORLD)
    with pytest.raises(InvalidTransition):
        assess_policy_transition(compiled, packet, bindings(WORLD), other_before, other_before, PLAIN)
    with pytest.raises(AuthorityMismatch) as mismatch:
        assess_policy_transition(compiled, packet, bindings(WORLD), other_before, other_before, wrong_after)
    assert mismatch.value.kind == "lineage"


# --------------------------------------------------------------------------- MR4: reversal and restriction

def test_mr4_reversing_a_pair_exchanges_the_decisions_but_the_reverse_is_not_assessed():
    reversed_pairs = 0
    for template in TEMPLATES:
        for seed in SEEDS:
            packet_dict, rng, raw = seeded_world(template, seed, SUITE)
            after_raw = pure_transition(raw, packet_dict, rng, rng.choice(("grant", "revoke", "loss", "restore")))
            if after_raw is None:
                continue
            forward, backward = _report(raw, after_raw), _report(after_raw, raw)
            assert [(c.resource_id, c.after, c.before, SWAP[c.kind]) for c in forward.changes] == [
                (c.resource_id, c.before, c.after, c.kind) for c in backward.changes]
            # Read backwards the epoch regresses (§11); if rules changed, they also changed without an advance (§8.2).
            rules_moved = bool(forward.structural.rules_added or forward.structural.rules_removed)
            expected = ("epoch_regression", "rules_changed_without_epoch_advance")[:2 if rules_moved else 1]
            assert (backward.consistency, backward.violations) == (Consistency.INCONSISTENT, expected)
            with pytest.raises(InvalidTransition) as refused:
                assess(packet_dict, after_raw, raw)
            assert refused.value.violations == expected
            named = sorted(policy_resources(parse_policy_view(raw), parse_policy_view(after_raw)))
            subset = frozenset(rng.sample(named, k=1))
            restricted = _report(raw, after_raw, resources=subset)
            assert restricted.changes == tuple(c for c in forward.changes if c.resource_id in subset)
            reversed_pairs += bool(forward.changes)
    assert reversed_pairs >= 300


# --------------------------------------------------------------------------- MR5: equivalent representations

DIRECT = view_raw(WORLD, rules=[rule("allow", r) for r in VISIBLE])
BY_ROLE = view_raw(WORLD, rules=[rule("allow", r, "role:reader", kind="role") for r in VISIBLE],
                   memberships=[membership("role:reader")])
SPLIT = view_raw(WORLD, rules=[rule("allow", r) for r in VISIBLE],
                 scopes=[scope(resources_of(WORLD)[:3]), scope(resources_of(WORLD)[3:], "scope:rest")])


def _decisions(raw):
    view = parse_policy_view(raw)
    return {r: decide(view, view.principal, r, expired=never) for r in [*resources_of(WORLD), ELSEWHERE]}


def test_mr5_equivalent_views_give_identical_evidence():
    assert _decisions(DIRECT) == _decisions(BY_ROLE) == _decisions(SPLIT)  # precondition
    keys = [evidence_key(compile_view(WORLD, raw)) for raw in (DIRECT, BY_ROLE, SPLIT)]
    assert keys[0] == keys[1] == keys[2] and keys[0]["status"] == "exact"


REVOKE_BOB = {
    "direct-remove": (DIRECT, _bumped(DIRECT, rules=[rule("allow", r) for r in VISIBLE if r != "acl:o2"])),
    "direct-deny": (DIRECT, _with_rules(DIRECT, rule("deny", "acl:o2"))),
    "role-remove": (BY_ROLE, _bumped(BY_ROLE, rules=[x for x in BY_ROLE["rules"] if x["resource_id"] != "acl:o2"])),
    "role-deny": (BY_ROLE, _bumped(BY_ROLE, rules=[*BY_ROLE["rules"], rule("deny", "acl:o2", "role:auditor",
                                                                             kind="role")],
                                   memberships=[membership("role:reader"), membership("role:auditor")])),
    "split-deny": (SPLIT, _with_rules(SPLIT, rule("deny", "acl:o2"))),
}


def test_mr5_equivalent_transitions_give_the_same_changes_verdict_and_result():
    outcomes = set()
    for before_raw, after_raw in REVOKE_BOB.values():
        report, impact = assess(WORLD, before_raw, after_raw, scope_name="policy")
        fresh = evidence_key(compile_view(WORLD, after_raw))
        changes = tuple((c.resource_id, c.before, c.after, c.kind) for c in report.changes)
        outcomes.add((changes, impact.verdict, impact.reasons, impact.fences, repr(fresh)))
    assert len(outcomes) == 1
    (changes, verdict, reasons, fences, _), = outcomes
    assert (changes[0][0], changes[0][3], verdict, reasons, fences) == (
        "acl:o2", ChangeKind.REVOKE, Verdict.REEVALUATE, ("decision_revoke",), ("policy_epoch",))


def test_mr5_b1_accepts_another_representation_only_with_an_equal_authority_reference():
    compiled = compile_view(WORLD, DIRECT)
    packet = data_packet(WORLD)
    by_role = parse_policy_view(BY_ROLE)  # same lineage, epoch, request time and scopes: same authority reference
    _, impact = assess_policy_transition(compiled, packet, bindings(WORLD), by_role, by_role, PLAIN)
    assert impact.verdict is Verdict.UNAFFECTED
    split = parse_policy_view(SPLIT)  # identical evidence, different scope ids
    with pytest.raises(InvalidTransition, match="bundle_not_from_before_view"):
        assess_policy_transition(compiled, packet, bindings(WORLD), split, split, PLAIN)


# --------------------------------------------------------------------------- MR7: same-epoch content changes

@pytest.mark.parametrize("change, observation", [
    ({"memberships": [membership("role:unused")]}, "memberships_changed_without_epoch_advance"),
    ({"scopes": [scope(resources_of(WORLD)[:3]), scope(resources_of(WORLD)[3:], "scope:rest")]},
     "scopes_changed_without_epoch_advance"),
    ({"rules": [*DIRECT["rules"], rule("allow", "acl:o3", tenant="t:beta")]}, "other_tenant_records_changed"),
], ids=["membership", "scope-split", "other-tenant-rule"])
def test_mr7_same_epoch_changes_that_keep_decisions_are_observations_behind_the_view_fence(change, observation):
    after_raw = {**DIRECT, **change}
    report, impact = assess(WORLD, DIRECT, after_raw)
    assert (report.consistency, report.observations, report.changes) == (Consistency.CONSISTENT, (observation,), ())
    assert (impact.verdict, impact.fences) == (Verdict.UNAFFECTED, ("policy_view",))
    assert evidence_key(compile_view(WORLD, DIRECT)) == evidence_key(compile_view(WORLD, after_raw))


def test_mr7_a_same_epoch_rule_change_is_refused_even_when_no_decision_changes():
    after_raw = {**DIRECT, "rules": [*DIRECT["rules"], rule("allow", "acl:listed-nowhere")]}
    assert _report(DIRECT, after_raw).changes == ()
    with pytest.raises(InvalidTransition) as refused:
        assess(WORLD, DIRECT, after_raw)
    assert refused.value.violations == ("rules_changed_without_epoch_advance",)


# --------------------------------------------------------------------------- MR10: expiry

def _only(name):
    return lambda item: item.scope_id == name


def test_mr10_expiring_a_scope_of_unneeded_resources_changes_nothing():
    raw = view_raw(WORLD, rules=[rule("allow", r) for r in VISIBLE],
                   scopes=[scope(resources_of(WORLD)), scope([ELSEWHERE], "scope:lease")])
    transition = TransitionInput(never, _only("scope:lease"))
    expired = compile_view(WORLD, raw, expired=_only("scope:lease"))
    assert evidence_key(compile_view(WORLD, raw)) == evidence_key(expired)
    report, impact = assess(WORLD, raw, raw, transition)
    assert (impact.verdict, impact.fences) == (Verdict.UNAFFECTED, ())
    assert [(c.resource_id, c.kind) for c in report.changes] == []  # the packet set excludes ELSEWHERE
    _, broad = assess(WORLD, raw, raw, transition, scope_name="policy")
    assert (broad.verdict, broad.reasons) == (Verdict.REEVALUATE, ("decision_coverage_loss",))


def test_mr10_expired_unavailable_and_unknown_coverage_are_interchangeable():
    rest = [r for r in resources_of(WORLD) if r != "acl:o1"]
    leased = view_raw(WORLD, rules=[rule("allow", r) for r in VISIBLE],
                      scopes=[scope(rest), scope(["acl:o1"], "lease")])
    variants = [
        (leased, _only("lease")),
        ({**leased, "scopes": [scope(rest), scope(["acl:o1"], "lease", available=False)]}, never),
        ({**leased, "scopes": [scope(rest), scope(["acl:o1"], "lease", coverage="unknown")]}, never),
    ]
    reports = set()
    for after_raw, expired in variants:
        report = _report(leased, after_raw, TransitionInput(never, expired))
        reports.add(tuple((c.resource_id, c.kind) for c in report.changes))
        assert evidence_key(compile_view(WORLD, after_raw, expired=expired))["status"] == "unavailable"
    assert reports == {(("acl:o1", ChangeKind.COVERAGE_LOSS),)}


# --------------------------------------------------------------------------- MR11: alternative witnesses

def _rows(world, raw):
    return compile_view(world, raw).evidence.bundle.payload["rows"]


def test_mr11_hiding_or_revealing_an_alternative_witness_keeps_the_row_but_reevaluates():
    alice_again = owner("o8", "user:alice")
    world = scenario("service_owners", [ALICE, alice_again])
    both = view_raw(world, rules=[rule("allow", r) for r in resources_of(world)])
    one = _bumped(both, rules=[rule("allow", r) for r in resources_of(world) if r != "acl:o8"])
    assert [(r["owner_id"], len(r["witnesses"])) for r in _rows(world, both)] == [("user:alice", 2)]
    assert [(r["owner_id"], len(r["witnesses"])) for r in _rows(world, one)] == [("user:alice", 1)]
    for scope_name in ("packet", "policy"):
        assert assess(world, both, one, scope_name=scope_name)[1].verdict is Verdict.REEVALUATE
    revealed = _bumped(one, rules=both["rules"])
    assert assess(world, one, revealed)[1].reasons == ("decision_grant",)


def test_mr11_alternative_four_atom_witnesses_in_issue_resolvers():
    second = link("link1", COMMIT_A)
    atoms = [anchor("root0"), link("link0", COMMIT_A), second, commit("commit0", COMMIT_A, AUTHOR_1),
             author("author0", AUTHOR_1)]
    world = scenario("issue_resolvers", atoms)
    both = view_raw(world, rules=[rule("allow", r) for r in resources_of(world)])
    one = _bumped(both, rules=[rule("allow", r) for r in resources_of(world) if r != "acl:link1"])
    assert [len(r["witnesses"]) for r in _rows(world, both)] == [2]
    assert [len(r["witnesses"]) for r in _rows(world, one)] == [1]
    assert assess(world, both, one)[1].verdict is Verdict.REEVALUATE


# --------------------------------------------------------------------------- MR12: shared evidence

SHARED = {"source_id": "src:shared:0", "version": "1", "resource_id": "src-acl:shared:0"}


def test_mr12_one_change_on_a_shared_source_reaches_every_fact_that_needs_it():
    sharing = [owner("o1", "user:alice", source=SHARED), owner("o2", "user:bob", source=SHARED)]
    world = scenario("service_owners", [*sharing, CAROL])
    raw = view_raw(world, rules=[rule("allow", r) for r in resources_of(world)])
    revoked = _bumped(raw, rules=[rule("allow", r) for r in resources_of(world) if r != "src-acl:shared:0"])
    assert [r["owner_id"] for r in _rows(world, revoked)] == ["user:carol"]
    without = scenario("service_owners", [CAROL])  # non-interference: hidden facts never influence the answer
    after_view = view_raw(without, rules=revoked["rules"], scopes=revoked["scopes"], epoch=revoked["policy_epoch"])
    assert _rows(world, revoked) == _rows(without, after_view)
    report, impact = assess(world, raw, revoked)
    assert ([c.resource_id for c in report.changes], impact.verdict) == (["src-acl:shared:0"], Verdict.REEVALUATE)
    lost = _bumped(raw, scopes=[scope([r for r in resources_of(world) if r != "src-acl:shared:0"]),
                                scope(["src-acl:shared:0"], "scope:gap", coverage="unknown")])
    assert status(compile_view(world, lost)) == "unavailable"
