"""Policy transitions (D4.3 M2): ``assess_policy_transition``, hand-labelled cases and confirmation properties.

Expected values are written by hand from the world below. ``unaffected`` is
always confirmed by a fresh independent compilation under the later view.
The D4.2b standalone ``assess_policy_v2`` is exercised only to pin that its
precondition limitation (finding B1) and its fence label (finding B2) are
unchanged: D4.3 does not fix that API.
"""

import copy
import random
from dataclasses import replace

import pytest

from builders import issue, owner, scenario
from builders_v2 import bindings_raw, data_packet, membership, never, resources_of, rule, scope, view_raw
from test_authz_properties_v1 import SEEDS, TEMPLATES, _world
from test_evaluate_v2_properties import _through_roles
from test_invalidation_v2 import _mutate
from tide_oracle.bindings_v2 import parse_resource_bindings
from tide_oracle.canonical import canonical_json
from tide_oracle.compiler import EvidenceLimits
from tide_oracle.compiler_v2 import compile_packet_v2
from tide_oracle.errors import OracleInputError
from tide_oracle.invalidation import Verdict
from tide_oracle.invalidation_v2 import assess_policy_v2
from tide_oracle.policy_v2 import AuthorityMismatch, AuthorityPin, authority_ref, parse_policy_view
from tide_oracle.schema import parse_packet
from tide_oracle.transitions_v2 import (Consistency, InvalidTransition, TransitionInput, assess_policy_transition,
                                        packet_resources)

SUITE = "tide-oracle-transitions-v2-assess"
WORLD = scenario("service_owners", [owner("o1", "user:alice"), owner("o2", "user:bob")],
                 extra_facts=[owner("o3", "user:carol")])  # o3 is a candidate that is never granted below
ELSEWHERE = "acl:elsewhere"  # listed by the scope, needed by no fact of the packet
GRANTED = [r for r in resources_of(WORLD) if "o3" not in r]  # acl:o1, acl:o2 and their source resources
PLAIN = TransitionInput(never, never)


def always(_scope):
    return True


def _raw(*, rules=None, scopes=None, **overrides):
    """Alice and Bob are visible (2 rows); Carol (o3) is denied by default; ELSEWHERE is listed and denied."""
    return view_raw(WORLD, rules=[rule("allow", r) for r in GRANTED] if rules is None else rules,
                    scopes=[scope([*resources_of(WORLD), ELSEWHERE])] if scopes is None else scopes, **overrides)


def _bindings(packet_dict=WORLD):
    return parse_resource_bindings(bindings_raw(packet_dict), packet_dict["tenant"])


def _compile(raw, *, expired=never, limits=EvidenceLimits(), packet_dict=WORLD):
    view = parse_policy_view(raw)
    packet = data_packet(packet_dict, view.policy_epoch)
    return compile_packet_v2(packet, view, _bindings(packet_dict), expired=expired, limits=limits), packet, view


def _assess(before_raw, after_raw, *, compiled_from=None, transition=PLAIN, scope="policy",
            limits=EvidenceLimits()):
    compiled, _, _ = _compile(before_raw if compiled_from is None else compiled_from, limits=limits)
    before = parse_policy_view(before_raw)
    packet = data_packet(WORLD, before.policy_epoch)
    return assess_policy_transition(compiled, packet, _bindings(), before, parse_policy_view(after_raw), transition,
                                    scope=scope, limits=limits)


def _without_policy_epoch(bundle_dict):
    """A bundle as a dict with the two policy-epoch stamps removed (they record the view, not the answer)."""
    stripped = copy.deepcopy(bundle_dict)
    del stripped["epochs"]["policy"]
    del stripped["context"]["policy_epoch"]
    del stripped["size"]
    return stripped


def _confirm_unaffected(compiled, impact, after_raw, packet_dict=WORLD, expired_after=never):
    """A fresh compilation under the later view gives the same answer and the same evidence, policy epoch aside."""
    fresh, _, _ = _compile(after_raw, expired=expired_after, packet_dict=packet_dict)
    assert fresh.evidence.status == compiled.evidence.status
    assert fresh.evidence.bundle.payload == compiled.evidence.bundle.payload == impact.predicted_payload
    assert fresh.evidence.bundle.rows == compiled.evidence.bundle.rows
    assert (_without_policy_epoch(fresh.evidence.bundle.to_dict())
            == _without_policy_epoch(compiled.evidence.bundle.to_dict()))


# --------------------------------------------------------------------------- B1: the before-view recompilation check

V0 = _raw()
V1 = _raw(rules=[rule("allow", r) for r in GRANTED] + [rule("deny", "acl:o2")])  # same lineage, same epoch


def test_b1_regression_two_rows_versus_one_row():
    compiled_v0, _, view_v0 = _compile(V0)
    compiled_v1, _, view_v1 = _compile(V1)
    assert len(compiled_v0.evidence.bundle.rows) == 2  # alice and bob
    assert len(compiled_v1.evidence.bundle.rows) == 1  # bob is denied under V1
    # Epoch, lineage and the whole authority reference agree: only the evidence tells the views apart.
    assert compiled_v0.authority == authority_ref(view_v1)
    assert view_v0.policy_epoch == view_v1.policy_epoch and view_v0.lineage_id == view_v1.lineage_id

    # D4.2b standalone API: unchanged, still accepts the V0 bundle as "before = V1" (limitation, not fixed here).
    standalone = assess_policy_v2(compiled_v0.evidence.bundle, view_v1, view_v1, expired_before=never,
                                  expired_after=never)
    assert (standalone.verdict, standalone.fences) == (Verdict.UNAFFECTED, ())
    assert standalone.predicted_payload != compiled_v1.evidence.bundle.payload  # the wrong answer it would reuse

    # D4.3 refuses it.
    with pytest.raises(InvalidTransition) as refused:
        _assess(V1, V1, compiled_from=V0)
    assert (refused.value.kind, refused.value.violations) == ("bundle_not_from_before_view", ())


@pytest.mark.parametrize("before", [
    _raw(authorization_at="2026-12-01T12:30:00Z"),
    _raw(scopes=[scope([*resources_of(WORLD), ELSEWHERE]), scope([], "scope:empty")]),
    _raw(scopes=[scope([*resources_of(WORLD), ELSEWHERE], expires_at="2026-12-03T00:00:00Z")]),
], ids=["authorization-time", "extra-scope", "scope-expiry"])
def test_an_authority_difference_alone_is_refused(before):
    compiled, _, _ = _compile(V0)
    assert compiled.evidence == _compile(before)[0].evidence  # identical evidence, different authority reference
    with pytest.raises(InvalidTransition, match="bundle_not_from_before_view"):
        _assess(before, before, compiled_from=V0)


def test_a_bundle_compiled_under_another_epoch_is_refused_even_when_the_packet_matches_the_before_view():
    with pytest.raises(InvalidTransition, match="bundle_not_from_before_view"):
        _assess(_raw(epoch=11), _raw(epoch=12), compiled_from=V0)


def test_a_bundle_from_another_expiry_judgment_is_refused():
    with pytest.raises(InvalidTransition, match="bundle_not_from_before_view"):
        _assess(V0, V0, transition=TransitionInput(always, never))


def test_a_bundle_from_another_checkpoint_is_refused():
    other = copy.deepcopy(WORLD)
    other["id"] = "other-checkpoint"
    compiled, _, view = _compile(V0, packet_dict=other)
    with pytest.raises(InvalidTransition, match="bundle_not_from_before_view"):
        assess_policy_transition(compiled, data_packet(WORLD, view.policy_epoch), _bindings(), view, view, PLAIN)


def test_the_recompilation_uses_the_supplied_limits():
    tight = EvidenceLimits(max_witnesses=1)
    compiled, _, _ = _compile(V0, limits=tight)
    assert compiled.evidence.bundle is None  # two witnesses exceed the budget: incomplete evidence
    view = parse_policy_view(V0)
    packet = data_packet(WORLD, view.policy_epoch)
    with pytest.raises(InvalidTransition, match="bundle_not_from_before_view"):
        assess_policy_transition(compiled, packet, _bindings(), view, view, PLAIN)  # default limits differ
    _, impact = assess_policy_transition(compiled, packet, _bindings(), view, view, PLAIN, limits=tight)
    assert (impact.verdict, impact.reasons) == (Verdict.REEVALUATE, ("no_complete_evidence",))


def test_the_d42b_data_preconditions_still_raise_their_own_errors():
    compiled, packet, view = _compile(V0)
    with pytest.raises(OracleInputError, match="policy_epoch"):  # packet epoch differs from the before view
        assess_policy_transition(compiled, packet, _bindings(), parse_policy_view(_raw(epoch=11)),
                                 parse_policy_view(_raw(epoch=11)), PLAIN)
    v1_packet = parse_packet(WORLD)  # still carries its v1 policy: two views must never be combined
    assert v1_packet.policy is not None and v1_packet.policy_epoch == view.policy_epoch
    with pytest.raises(OracleInputError, match="must be null"):
        assess_policy_transition(compiled, v1_packet, _bindings(), view, view, PLAIN)


def test_b1_refuses_a_bundle_equal_in_value_but_not_in_canonical_json():
    """``True == 1`` in Python but ``true != 1`` in JSON: the B1 comparison needs both halves (M4 mutant
    ``b1_values_only`` survived without this case). Such a bundle cannot come from this oracle's compilation."""
    world = scenario("count_open_high_priority", [issue("i1")])
    needed = ["acl:i1", "src-acl:i1:1"]  # written out by hand: the issue's own and its source's resource
    assert sorted(resources_of(world)) == needed
    raw = view_raw(world, rules=[rule("allow", r) for r in needed], scopes=[scope(needed)])
    compiled, packet, view = _compile(raw, packet_dict=world)
    bundle = compiled.evidence.bundle
    assert bundle.payload == {"visible_count": 1, "evidence": [
        {"issue_id": "jira:demo:issue:1", "witnesses": [[["t:alpha", "i1", "1", "src:i1", "1"]]]}]}
    forged = replace(compiled, evidence=replace(compiled.evidence, bundle=replace(
        bundle, payload={**bundle.payload, "visible_count": True})))
    assert forged == compiled  # equal as Python values
    assert canonical_json(forged.to_dict()) != canonical_json(compiled.to_dict())  # not equal as JSON
    with pytest.raises(InvalidTransition) as refused:
        assess_policy_transition(forged, packet, _bindings(world), view, view, PLAIN)
    assert (refused.value.kind, refused.value.violations) == ("bundle_not_from_before_view", ())
    _, impact = assess_policy_transition(compiled, packet, _bindings(world), view, view, PLAIN)
    assert impact.verdict is Verdict.UNAFFECTED  # the genuine bundle is accepted


# --------------------------------------------------------------------------- verdicts for an accepted bundle

def test_an_identical_view_is_unaffected_and_moves_no_fence():
    compiled, _, _ = _compile(V0)
    report, impact = _assess(V0, V0)
    assert (report.consistency, impact.verdict, impact.reasons, impact.fences) == (
        Consistency.CONSISTENT, Verdict.UNAFFECTED, ("no_decision_changed",), ())
    assert impact.predicted_payload == compiled.evidence.bundle.payload
    _confirm_unaffected(compiled, impact, V0)


def test_an_epoch_only_advance_is_unaffected_behind_the_epoch_fence():
    after = _raw(epoch=11)
    report, impact = _assess(V0, after)
    assert (impact.verdict, impact.fences, report.changes) == (Verdict.UNAFFECTED, ("policy_epoch",), ())
    _confirm_unaffected(_compile(V0)[0], impact, after)


def test_an_equivalent_rewrite_through_a_role_is_unaffected():
    after = _raw(rules=[rule("allow", r, "role:reader", kind="role") for r in GRANTED], epoch=11,
                 memberships=[membership("role:reader")])
    _, impact = _assess(V0, after)
    assert (impact.verdict, impact.fences) == (Verdict.UNAFFECTED, ("policy_epoch",))
    _confirm_unaffected(_compile(V0)[0], impact, after)


def test_revoking_a_witness_resource_reevaluates():
    after = _raw(rules=[rule("allow", r) for r in GRANTED if r != "acl:o1"], epoch=11)
    report, impact = _assess(V0, after)
    assert [(c.resource_id, c.kind.value) for c in report.changes] == [("acl:o1", "revoke")]
    assert (impact.verdict, impact.reasons, impact.fences) == (
        Verdict.REEVALUATE, ("decision_revoke",), ("policy_epoch",))


@pytest.mark.parametrize("scope_name", ["policy", "packet"])
def test_granting_a_candidate_of_the_packet_reevaluates_in_both_resource_sets(scope_name):
    after = _raw(rules=[rule("allow", r) for r in resources_of(WORLD)], epoch=11)  # carol becomes visible
    _, impact = _assess(V0, after, scope=scope_name)
    assert (impact.verdict, impact.reasons) == (Verdict.REEVALUATE, ("decision_grant",))


def test_a_grant_outside_the_packet_reevaluates_for_the_policy_set_only():
    after = _raw(rules=[rule("allow", r) for r in [*GRANTED, ELSEWHERE]], epoch=11)
    _, broad = _assess(V0, after)
    assert (broad.verdict, broad.reasons) == (Verdict.REEVALUATE, ("decision_grant",))
    report, narrow = _assess(V0, after, scope="packet")
    assert (narrow.verdict, narrow.reasons, narrow.fences) == (
        Verdict.UNAFFECTED, ("no_decision_changed",), ("policy_epoch",))
    assert ELSEWHERE not in packet_resources(data_packet(WORLD), WORLD["tenant"]) and not report.changes
    _confirm_unaffected(_compile(V0)[0], narrow, after)


def test_the_packet_set_ignores_resources_of_another_tenants_facts():
    foreign = scenario("service_owners", [owner("o1", "user:alice")],
                       extra_facts=[owner("o9", "user:mallory", tenant="t:beta")])  # dropped before the ACL
    own = ["acl:o1", "src-acl:o1:1"]
    before_raw = view_raw(foreign, rules=[rule("allow", r) for r in own], scopes=[scope(resources_of(foreign))])
    after_raw = view_raw(foreign, rules=[rule("allow", r) for r in [*own, "acl:o9", "src-acl:o9:1"]],
                         scopes=[scope(resources_of(foreign))], epoch=foreign["policy_epoch"] + 1)
    compiled, packet, before = _compile(before_raw, packet_dict=foreign)
    after = parse_policy_view(after_raw)
    assert packet_resources(packet, foreign["tenant"]) == frozenset(own)
    _, broad = assess_policy_transition(compiled, packet, _bindings(foreign), before, after, PLAIN)
    assert (broad.verdict, broad.reasons) == (Verdict.REEVALUATE, ("decision_grant",))
    _, narrow = assess_policy_transition(compiled, packet, _bindings(foreign), before, after, PLAIN, scope="packet")
    assert (narrow.verdict, narrow.fences) == (Verdict.UNAFFECTED, ("policy_epoch",))
    _confirm_unaffected(compiled, narrow, after_raw, foreign)


@pytest.mark.parametrize("state", [{"coverage": "unknown"}, {"available": False}])
def test_coverage_loss_on_a_witness_resource_reevaluates(state):
    rest = [r for r in [*resources_of(WORLD), ELSEWHERE] if r != "acl:o1"]
    after = _raw(scopes=[scope(rest), scope(["acl:o1"], "scope:gap", **state)], epoch=11)
    _, impact = _assess(V0, after, scope="packet")
    assert (impact.verdict, impact.reasons) == (Verdict.REEVALUATE, ("decision_coverage_loss",))


def test_coverage_restore_outside_the_packet_reevaluates_for_the_policy_set_only():
    gap = _raw(scopes=[scope(resources_of(WORLD)), scope([ELSEWHERE], "scope:gap", coverage="unknown")])
    restored = _raw(scopes=[scope(resources_of(WORLD)), scope([ELSEWHERE], "scope:gap")], epoch=11)
    _, broad = _assess(gap, restored)
    assert (broad.verdict, broad.reasons) == (Verdict.REEVALUATE, ("decision_coverage_restore",))
    _, narrow = _assess(gap, restored, scope="packet")
    assert narrow.verdict is Verdict.UNAFFECTED
    _confirm_unaffected(_compile(gap)[0], narrow, restored)


def test_an_expiry_judgment_alone_reevaluates_with_no_fence():
    _, impact = _assess(V0, V0, transition=TransitionInput(never, always))
    assert (impact.verdict, impact.reasons, impact.fences) == (Verdict.REEVALUATE, ("decision_coverage_loss",), ())


def test_b2_a_same_epoch_membership_change_reports_the_view_fence_not_the_epoch_fence():
    after = _raw(memberships=[membership("role:unused")])
    report, impact = _assess(V0, after)
    assert (report.consistency, report.observations) == (
        Consistency.CONSISTENT, ("memberships_changed_without_epoch_advance",))
    assert (impact.verdict, impact.fences) == (Verdict.UNAFFECTED, ("policy_view",))
    _confirm_unaffected(_compile(V0)[0], impact, after)
    # D4.2b is unchanged: it still labels this as an epoch fence.
    compiled, _, view = _compile(V0)
    standalone = assess_policy_v2(compiled.evidence.bundle, view, parse_policy_view(after), expired_before=never,
                                  expired_after=never)
    assert standalone.fences == ("policy_epoch",)


def test_a_rule_change_without_an_epoch_advance_is_not_assessed():
    with pytest.raises(InvalidTransition) as refused:
        _assess(V0, V1)
    assert (refused.value.kind, refused.value.violations) == (
        "inconsistent_transition", ("rules_changed_without_epoch_advance",))


def test_an_epoch_regression_is_not_assessed():
    with pytest.raises(InvalidTransition) as refused:
        _assess(_raw(epoch=11), _raw(epoch=10))
    assert refused.value.violations == ("epoch_regression",)


@pytest.mark.parametrize("epoch, fences", [(10, ("policy_lineage",)), (11, ("policy_lineage", "policy_epoch"))])
def test_a_changed_lineage_always_reevaluates(epoch, fences):
    report, impact = _assess(V0, _raw(lineage="lineage:restored", epoch=epoch))
    assert report.consistency is Consistency.LINEAGE_CHANGED
    assert (impact.verdict, impact.reasons, impact.fences) == (
        Verdict.REEVALUATE, ("authority_lineage_changed",), fences)


def test_an_abstention_predicts_nothing():
    gap = _raw(scopes=[scope([r for r in resources_of(WORLD) if r != "acl:o1"]),
                       scope(["acl:o1"], "scope:gap", coverage="unknown")])
    compiled, _, _ = _compile(gap)
    assert compiled.evidence.bundle is None and compiled.evidence.status.value == "unavailable"
    _, impact = _assess(gap, gap)
    assert (impact.verdict, impact.reasons, impact.predicted_payload) == (
        Verdict.REEVALUATE, ("no_complete_evidence",), None)


TICKET = {"source_id": "src:ticket", "version": "1", "resource_id": "src-acl:ticket"}
ALICE_REF = ["t:alpha", "o1", "1", "src:o1", "1"]
BOB_REF = ["t:alpha", "o2", "1", "src:o2", "1", [["src:ticket", "1"]]]  # the additional source is in the witness


@pytest.mark.parametrize("scope_name", ["packet", "policy"])
def test_revoking_an_additional_source_reevaluates_in_both_resource_sets(scope_name):
    """Bob's assertion also needs ``src-acl:ticket`` (an additional source). Revoking only that resource hides
    Bob. M4 mutant ``packet_drops_additional_sources`` survived without this case and gave a false unaffected."""
    world = scenario("service_owners",
                     [owner("o1", "user:alice"), owner("o2", "user:bob", additional_sources=[TICKET])])
    everything = ["acl:o1", "acl:o2", "src-acl:o1:1", "src-acl:o2:1", "src-acl:ticket"]  # written out by hand
    assert sorted(resources_of(world)) == everything
    before_raw = view_raw(world, rules=[rule("allow", r) for r in everything], scopes=[scope(everything)])
    after_raw = view_raw(world, rules=[rule("allow", r) for r in everything if r != "src-acl:ticket"],
                         scopes=[scope(everything)], epoch=11)
    compiled, packet, before = _compile(before_raw, packet_dict=world)
    assert compiled.evidence.bundle.payload == {"rows": [{"owner_id": "user:alice", "witnesses": [ALICE_REF]},
                                                         {"owner_id": "user:bob", "witnesses": [BOB_REF]}]}
    assert packet_resources(packet, world["tenant"]) == frozenset(everything)

    report, impact = assess_policy_transition(compiled, packet, _bindings(world), before,
                                              parse_policy_view(after_raw), PLAIN, scope=scope_name)
    assert [(c.resource_id, c.kind.value) for c in report.changes] == [("src-acl:ticket", "revoke")]
    assert (impact.verdict, impact.reasons, impact.fences, impact.predicted_payload) == (
        Verdict.REEVALUATE, ("decision_revoke",), ("policy_epoch",), None)

    fresh, _, _ = _compile(after_raw, packet_dict=world)  # independent compilation under the later view
    assert fresh.evidence.bundle.payload == {"rows": [{"owner_id": "user:alice", "witnesses": [ALICE_REF]}]}


# --------------------------------------------------------------------------- misuse

def test_misuse_is_refused_before_any_judgment():
    compiled, packet, view = _compile(V0)
    with pytest.raises(TypeError, match="CompiledEvidenceV2"):
        assess_policy_transition(compiled.evidence, packet, _bindings(), view, view, PLAIN)
    with pytest.raises(TypeError, match="TransitionInput"):
        assess_policy_transition(compiled, packet, _bindings(), view, view, (never, never))
    with pytest.raises(ValueError, match="scope"):
        assess_policy_transition(compiled, packet, _bindings(), view, view, PLAIN, scope="tenant")
    other = parse_policy_view({**V0, "principal_id": "p:other"})
    with pytest.raises(ValueError, match="one principal"):
        assess_policy_transition(compiled, packet, _bindings(), view, other, PLAIN)
    foreign_pin = AuthorityPin("lineage:other", view.policy_epoch)
    with pytest.raises(AuthorityMismatch) as mismatch:
        assess_policy_transition(compiled, packet, _bindings(), view, view,
                                 TransitionInput(never, never, pin_after=foreign_pin))
    assert mismatch.value.kind == "lineage"


def test_pins_are_checked_before_the_principal_and_before_recompilation():
    compiled, packet, view = _compile(V0)
    other = parse_policy_view({**V0, "principal_id": "p:other"})
    stale = TransitionInput(never, never, pin_before=AuthorityPin(view.lineage_id, view.policy_epoch + 1))
    with pytest.raises(AuthorityMismatch) as mismatch:
        assess_policy_transition(compiled, packet, _bindings(), view, other, stale)
    assert mismatch.value.kind == "epoch"


def test_invalid_transition_is_a_value_error_that_echoes_no_identifier():
    error = InvalidTransition("bundle_not_from_before_view")
    assert isinstance(error, ValueError) and str(error) == "invalid policy transition: bundle_not_from_before_view"


def test_assessment_is_deterministic_and_leaves_its_inputs_unchanged():
    compiled, packet, view = _compile(V0)
    after = parse_policy_view(_raw(epoch=11))
    snapshot = canonical_json(compiled.to_dict())
    first = assess_policy_transition(compiled, packet, _bindings(), view, after, PLAIN)
    second = assess_policy_transition(compiled, packet, _bindings(), view, after, PLAIN)
    assert first == second and canonical_json(compiled.to_dict()) == snapshot


def test_the_principal_is_checked_before_the_before_view_recompilation():
    """Documented order: one principal (step 2) before the B1 recompilation (step 3). M4 mutant
    ``assess_principal_unchecked`` survived without this case: it reported the B1 refusal instead."""
    compiled, packet, _ = _compile(V0)
    wrong_before = parse_policy_view(V1)  # the bundle was compiled under V0, not V1
    other_principal = parse_policy_view({**V1, "principal_id": "p:other"})
    with pytest.raises(InvalidTransition, match="bundle_not_from_before_view"):  # B1 alone refuses
        assess_policy_transition(compiled, packet, _bindings(), wrong_before, wrong_before, PLAIN)
    with pytest.raises(ValueError, match="both policy views must belong to one principal") as refused:
        assess_policy_transition(compiled, packet, _bindings(), wrong_before, other_principal, PLAIN)
    assert not isinstance(refused.value, InvalidTransition)


# --------------------------------------------------------------------------- confirmation properties

def _worlds():
    """Each world's view also lists ELSEWHERE (denied), a resource no fact of the packet needs."""
    for template in TEMPLATES:
        for seed in SEEDS:
            _, packet_dict = _world(template, seed)
            rng = random.Random(f"{SUITE}/{template}/{seed}")
            before_raw = view_raw(packet_dict, **_through_roles(packet_dict, rng),
                                  scopes=[scope([*resources_of(packet_dict), ELSEWHERE])])
            compiled, packet, before = _compile(before_raw, packet_dict=packet_dict)
            yield packet_dict, rng, before_raw, compiled, packet, before


def test_every_unaffected_verdict_is_confirmed_by_fresh_compilation():
    counts = {"unaffected": 0, "reevaluate": 0, "inconsistent": 0, "narrower": 0}
    for packet_dict, rng, before_raw, compiled, packet, before in _worlds():
        if compiled.evidence.bundle is None:
            continue
        for _ in range(8):
            after_raw = _mutate(before_raw, packet_dict, rng)
            if rng.random() < 0.25:  # a grant outside the packet: only the "policy" set sees it
                after_raw["rules"].append(rule("allow", ELSEWHERE, packet_dict["principal_id"],
                                               tenant=packet_dict["tenant"]))
            if rng.random() < 0.75:  # mostly well-formed transitions; the rest exercise the refusal
                after_raw["policy_epoch"] = max(after_raw["policy_epoch"], before_raw["policy_epoch"] + 1)
            after = parse_policy_view(after_raw)
            verdicts = {}
            for scope_name in ("policy", "packet"):
                try:
                    _, impact = assess_policy_transition(compiled, packet, _bindings(packet_dict), before, after,
                                                         PLAIN, scope=scope_name)
                except InvalidTransition as error:
                    assert error.kind == "inconsistent_transition" and error.violations
                    counts["inconsistent"] += 1
                    break
                verdicts[scope_name] = impact.verdict
                if impact.verdict is Verdict.UNAFFECTED:
                    _confirm_unaffected(compiled, impact, after_raw, packet_dict)
                    counts["unaffected"] += 1
                else:
                    counts["reevaluate"] += 1
            if verdicts.get("policy") is Verdict.UNAFFECTED:
                assert verdicts["packet"] is Verdict.UNAFFECTED  # the packet set is never broader
            counts["narrower"] += verdicts == {"policy": Verdict.REEVALUATE, "packet": Verdict.UNAFFECTED}
    assert counts["unaffected"] >= 500, counts
    assert counts["reevaluate"] >= 200 and counts["inconsistent"] >= 50 and counts["narrower"] >= 20, counts


def _wrong_before(before_raw, packet_dict, rng):
    """A view the bundle was NOT compiled under: same lineage and epoch, different content or request time."""
    wrong = copy.deepcopy(before_raw)
    everything = resources_of(packet_dict)
    choice = rng.randrange(4)
    deny = rule("deny", rng.choice(everything), packet_dict["principal_id"], tenant=packet_dict["tenant"])
    if choice == 0 and deny not in wrong["rules"]:
        wrong["rules"].append(deny)
    elif choice <= 1:
        wrong["memberships"] = wrong["memberships"][1:]
    elif choice == 2:
        gap = rng.choice(everything)
        wrong["scopes"] = [scope([r for r in everything if r != gap]), scope([gap], "scope:gap", coverage="unknown")]
    else:
        wrong["authorization_at"] = "2026-12-01T12:30:00Z"
    return wrong


def test_a_bundle_is_accepted_exactly_when_the_before_view_reproduces_it():
    counts = {"refused": 0, "accepted": 0, "b1_hazard": 0}
    for packet_dict, rng, before_raw, compiled, packet, before in _worlds():
        for _ in range(2):
            wrong_raw = _wrong_before(before_raw, packet_dict, rng)
            wrong = parse_policy_view(wrong_raw)
            reproduced = _compile(wrong_raw, packet_dict=packet_dict)[0]
            identical = canonical_json(reproduced.to_dict()) == canonical_json(compiled.to_dict())
            try:
                assess_policy_transition(compiled, packet, _bindings(packet_dict), wrong, wrong, PLAIN)
            except InvalidTransition as error:
                assert not identical and error.kind == "bundle_not_from_before_view"
                counts["refused"] += 1
                if compiled.evidence.bundle is not None:
                    standalone = assess_policy_v2(compiled.evidence.bundle, wrong, wrong, expired_before=never,
                                                  expired_after=never)
                    fresh = reproduced.evidence.bundle
                    counts["b1_hazard"] += (standalone.verdict is Verdict.UNAFFECTED
                                            and (fresh is None or fresh.payload != compiled.evidence.bundle.payload))
            else:
                assert identical
                counts["accepted"] += 1
    assert counts["refused"] >= 200, counts
    assert counts["b1_hazard"] >= 20, counts  # D4.2b alone would have reused a wrong answer in these
