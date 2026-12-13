"""Evidence compilation, guards and selective invalidation: hand-written cases.

Every prediction made by ``assess`` is checked against a fresh evaluation of the
changed packet by this oracle. No expectation comes from B0.
"""

import copy
import json
import random
from datetime import datetime, timezone

import pytest

from builders import (AUTHOR_1, AUTHOR_2, COMMIT_A, COMMIT_B, SCOPE, TENANT, anchor, author, commit, fact,
                      grants_for, issue, link, owner, p14_interpretation_a, ref, result, scenario)
from tide_oracle.canonical import canonical_json
from tide_oracle.compiler import EvidenceLimits, compile_packet
from tide_oracle.evidence import Completeness, CompiledEvidence, FactRef, SourceRef
from tide_oracle.errors import OracleInputError
from tide_oracle.guards import TIME_BASIS, UNSCOPED, WILDCARD, LogicalGuard, conservative_guards, matches, targeted
from tide_oracle.invalidation import (CoverageChange, FactChange, Image, MappingChange, PolicyChange,
                                      ValidTimeAdvance, Verdict, assess)
from tide_oracle.judgment import Status
from tide_oracle.schema import parse_fact, parse_packet


def compiled(packet_dict, limits=EvidenceLimits()):
    return compile_packet(parse_packet(packet_dict), limits)


def bundle_of(packet_dict):
    evidence = compiled(packet_dict)
    assert evidence.completeness is Completeness.COMPLETE, evidence
    return evidence.bundle


def revoked(packet_dict, *resources):
    changed = copy.deepcopy(packet_dict)
    changed["policy"]["read_denies"] = sorted(set(changed["policy"]["read_denies"]) | set(resources))
    return changed


def check_revocation(packet_dict, *resources):
    """Assess a revocation, then confirm the prediction by fresh evaluation."""
    bundle = bundle_of(packet_dict)
    impact = assess(bundle, PolicyChange(TENANT, revoked=frozenset(resources)))
    assert impact.predicted_payload is not None
    assert result(revoked(packet_dict, *resources)) == {"status": "exact", **impact.predicted_payload}
    assert impact.fences == ("policy_epoch",)
    return impact


def at(day):
    return datetime.fromisoformat(f"{day}T00:00:00+00:00")


def shared_source(name="shared", version="1"):
    return {"source_id": f"src:{name}", "version": version, "resource_id": f"src-acl:{name}:{version}"}


# --------------------------------------------------------------------------- single and alternative witnesses

def test_single_witness_bundle_records_fact_source_and_context():
    record = owner("o1", "user:alice")
    packet_dict = scenario("service_owners", [record])
    bundle = bundle_of(packet_dict)

    assert bundle.payload == {"rows": [{"owner_id": "user:alice", "witnesses": [ref(record)]}]}
    [row] = bundle.rows
    [[atom]] = row.witnesses
    assert row.row == ("user:alice",)
    assert atom.fact == FactRef(TENANT, "o1", "1") and atom.relation == "ownership"
    assert atom.source == SourceRef("src:o1", "1", "src-acl:o1:1")
    assert atom.resources == frozenset({"acl:o1", "src-acl:o1:1"})
    assert bundle.record_dependencies == (FactRef(TENANT, "o1", "1"),)
    assert bundle.source_dependencies == (SourceRef("src:o1", "1", "src-acl:o1:1"),)
    # provenance and snapshot context are the exact result's own context
    assert bundle.context == {"tenant": TENANT, "principal_id": "p:reader", "valid_at": "2026-01-10T00:00:00+00:00",
                              "known_epoch": 6, "policy_epoch": 10, "snapshot_label": "ledger@6", "mapping": None}
    assert (bundle.committed_epoch, bundle.compile_epoch, bundle.last_validated_epoch, bundle.policy_epoch) == (6, 6, 6, 10)
    assert bundle.coverage.to_dict() == {"tenant": TENANT, "query_scope": "svc:payments", "required_partitions": None,
                                         "snapshot_id": "ledger@6", "completion": "certified",
                                         "point": {"valid_at": "2026-01-10T00:00:00+00:00", "known_epoch": 6}}
    key = bundle.key.to_dict()
    assert key["canonical_params"] == {"service_id": "svc:payments"}
    assert (key["template_id"], key["template_version"], key["valid_mode"], key["tx_mode"]) == ("service_owners", 1, "fixed", "fixed")
    assert key["semantic_mapping_ref"] is None


def test_every_alternative_witness_is_kept_in_wire_order():
    records = [owner("o2", "user:alice"), owner("o1", "user:alice"), owner("o3", "user:bob")]
    bundle = bundle_of(scenario("service_owners", records))
    assert [(row.row, [w[0].fact.fact_id for w in row.witnesses]) for row in bundle.rows] == [
        (("user:alice",), ["o1", "o2"]), (("user:bob",), ["o3"])]
    assert bundle.witness_count() == 3


def test_resolver_alternatives_share_fact_dependencies_once():
    records = [anchor(), link("l1", COMMIT_A), link("l2", COMMIT_A), commit("c1", COMMIT_A, AUTHOR_1),
               author("a1", AUTHOR_1)]
    bundle = bundle_of(scenario("issue_resolvers", records))
    [row] = bundle.rows
    assert row.row == (COMMIT_A, AUTHOR_1)
    assert [[atom.fact.fact_id for atom in witness] for witness in row.witnesses] == [
        ["root", "l1", "c1", "a1"], ["root", "l2", "c1", "a1"]]
    assert len(bundle.atoms()) == 8
    assert [ref.fact_id for ref in bundle.record_dependencies] == ["a1", "c1", "l1", "l2", "root"]


def test_membership_and_count_bundles_carry_the_mapping_pin_and_same_rows():
    records = [issue("i1"), issue("i2"), issue("i3", issue="jira:demo:issue:3")]
    listed = bundle_of(scenario("open_high_priority", records))
    counted = bundle_of(scenario("count_open_high_priority", records))
    assert listed.rows == counted.rows
    assert counted.payload["visible_count"] == 2
    assert listed.key.semantic_mapping_ref == (listed.context["mapping"]["revision"], listed.context["mapping"]["digest"])
    assert listed.key.semantic_mapping_ref[0] == "rev@1"


# --------------------------------------------------------------------------- revocation

def test_revoking_one_alternative_witness_keeps_the_result():
    records = [owner("o1", "user:alice"), owner("o2", "user:alice")]
    impact = check_revocation(scenario("service_owners", records), "acl:o1")
    assert impact.verdict is Verdict.STILL_SUPPORTED
    assert impact.result_still_valid is True and impact.evidence_still_valid is False
    assert impact.removed_witnesses == 1 and impact.lost_rows == ()


def test_revoking_one_resolver_path_keeps_the_pair():
    records = [anchor(), link("l1", COMMIT_A), link("l2", COMMIT_A), commit("c1", COMMIT_A, AUTHOR_1),
               author("a1", AUTHOR_1)]
    impact = check_revocation(scenario("issue_resolvers", records), "src-acl:l2:1")
    assert impact.verdict is Verdict.STILL_SUPPORTED and impact.removed_witnesses == 1


def test_revoking_a_shared_atom_invalidates_every_dependent_witness():
    records = [anchor(), link("l1", COMMIT_A), link("l2", COMMIT_A), commit("c1", COMMIT_A, AUTHOR_1),
               author("a1", AUTHOR_1)]
    impact = check_revocation(scenario("issue_resolvers", records), "acl:c1")
    assert impact.verdict is Verdict.RESULT_CHANGED
    assert impact.removed_witnesses == 2 and impact.lost_rows == ((COMMIT_A, AUTHOR_1),)
    assert impact.predicted_payload == {"rows": []}


def test_revoking_a_shared_primary_source_invalidates_both_witnesses():
    records = [owner("o1", "user:alice", source=shared_source()), owner("o2", "user:alice", source=shared_source()),
               owner("o3", "user:bob")]
    bundle = bundle_of(scenario("service_owners", records))
    assert SourceRef("src:shared", "1", "src-acl:shared:1") in bundle.source_dependencies
    impact = check_revocation(scenario("service_owners", records), "src-acl:shared:1")
    assert impact.verdict is Verdict.RESULT_CHANGED
    assert impact.removed_witnesses == 2 and impact.lost_rows == (("user:alice",),)


def test_revoking_a_shared_additional_source_reaches_every_citing_witness():
    extra = shared_source("ticket", "4")
    records = [issue("i1", additional_sources=[extra]), issue("i2", additional_sources=[extra]),
               issue("i3", issue="jira:demo:issue:3")]
    packet_dict = scenario("count_open_high_priority", records)
    bundle = bundle_of(packet_dict)
    assert SourceRef("src:ticket", "4", "src-acl:ticket:4") in bundle.source_dependencies
    impact = check_revocation(packet_dict, "src-acl:ticket:4")
    assert impact.verdict is Verdict.RESULT_CHANGED
    assert impact.predicted_payload["visible_count"] == 1


def test_count_alternative_revocation_keeps_the_count_but_not_the_evidence():
    records = [issue("i1"), issue("i1b"), issue("i3", issue="jira:demo:issue:3")]
    impact = check_revocation(scenario("count_open_high_priority", records), "acl:i1b")
    assert impact.verdict is Verdict.STILL_SUPPORTED
    assert impact.predicted_payload["visible_count"] == 2


def test_revoking_an_unrelated_resource_still_moves_the_policy_fence():
    impact = check_revocation(scenario("service_owners", [owner("o1", "user:alice")]), "acl:elsewhere")
    assert impact.verdict is Verdict.UNAFFECTED and impact.fences == ("policy_epoch",)


def test_grant_requires_reevaluation():
    bundle = bundle_of(scenario("service_owners", [owner("o1", "user:alice")]))
    impact = assess(bundle, PolicyChange(TENANT, granted=frozenset({"acl:o2"})))
    assert impact.verdict is Verdict.REEVALUATE and impact.predicted_payload is None
    assert impact.fences == ("policy_epoch",)


# --------------------------------------------------------------------------- unauthorized and incomplete evidence

def test_denied_and_foreign_evidence_never_enters_a_bundle():
    visible = owner("o1", "user:alice")
    denied = owner("o2", "user:alice")
    foreign = owner("o3", "user:alice", tenant="t:beta")
    packet_dict = scenario("service_owners", [visible, denied, foreign], denies=["src-acl:o2:1"])
    bundle = bundle_of(packet_dict)
    assert [ref.fact_id for ref in bundle.record_dependencies] == ["o1"]
    assert [source.source_id for source in bundle.source_dependencies] == ["src:o1"]
    grants = set(packet_dict["policy"]["read_grants"]) - set(packet_dict["policy"]["read_denies"])
    assert all(atom.resources <= grants for atom in bundle.atoms())
    serialized = canonical_json(bundle.to_dict())
    assert "o2" not in serialized and "t:beta" not in serialized


def test_hidden_alternatives_still_bound_the_validity_window():
    """A denied version that starts later still limits reuse (C-12 includes denied candidates)."""
    later = owner("o2", "user:bob", valid_from="2026-01-12T00:00:00Z")
    bundle = bundle_of(scenario("service_owners", [owner("o1", "user:alice"), later], denies=["acl:o2"]))
    assert bundle.expires_at == at("2026-01-12")


@pytest.mark.parametrize("template", ["service_owners", "open_high_priority", "issue_resolvers"])
def test_uncertified_coverage_has_no_evidence(template):
    records = {"service_owners": [owner("o1", "user:alice")], "open_high_priority": [issue("i1")],
               "issue_resolvers": [anchor()]}[template]
    evidence = compiled(scenario(template, records, complete=False))
    assert (evidence.status, evidence.completeness, evidence.bundle) == (Status.INSUFFICIENT_DATA, Completeness.NONE, None)
    assert evidence.reason == "coverage_not_certified"


def test_unavailable_read_has_no_evidence():
    evidence = compiled(scenario("service_owners", [owner("o1", "user:alice")], policy=None))
    assert (evidence.status, evidence.completeness) == (Status.UNAVAILABLE, Completeness.NONE)


def test_over_budget_evidence_is_incomplete_but_the_result_stays_exact():
    records = [owner("o1", "user:alice"), owner("o2", "user:alice"), owner("o3", "user:bob")]
    packet_dict = scenario("service_owners", records)
    over = compiled(packet_dict, EvidenceLimits(max_witnesses=2))
    assert (over.status, over.completeness, over.reason, over.bundle) == (
        Status.EXACT, Completeness.INCOMPLETE, "evidence_budget_exceeded", None)
    assert compiled(packet_dict, EvidenceLimits(max_witnesses=3)).completeness is Completeness.COMPLETE
    assert compiled(packet_dict, EvidenceLimits(max_atoms=2)).completeness is Completeness.INCOMPLETE
    # the fresh answer itself is untouched by the evidence budget
    assert result(packet_dict)["rows"][0]["witnesses"] == [ref(records[0]), ref(records[1])]


def test_exact_empty_result_has_complete_evidence_with_guards():
    bundle = bundle_of(scenario("issue_resolvers", []))
    assert bundle.payload == {"rows": []} and bundle.rows == ()
    assert bundle.record_dependencies == () and len(bundle.guards) == 4


def test_status_and_completeness_cannot_contradict():
    with pytest.raises(ValueError):
        CompiledEvidence("x", Status.INSUFFICIENT_DATA, Completeness.COMPLETE, None, None)
    with pytest.raises(ValueError):
        CompiledEvidence("x", Status.EXACT, Completeness.NONE, None, None)


# --------------------------------------------------------------------------- guards

def test_guards_per_template():
    def guards(template):
        return [(g.relation, g.key_kind, g.value) for g in bundle_of(scenario(template, [])).guards]
    assert guards("service_owners") == [("ownership", "service_id", "svc:payments")]
    assert guards("open_high_priority") == [("issue", "*", "*"), ("issue", "@time_basis", "observed"),
                                            ("issue", "project_id", "<unscoped>"), ("issue", "project_id", SCOPE)]
    assert guards("count_open_high_priority") == guards("open_high_priority")
    assert guards("issue_resolvers") == [("author", "*", "*"), ("commit_with_author", "*", "*"),
                                         ("issue", "issue_id", "jira:demo:issue:1"),
                                         ("resolves", "issue_id", "jira:demo:issue:1")]


def test_guards_depend_only_on_the_bound_query():
    rng = random.Random(7)
    records = [owner(f"o{n}", rng.choice(["user:alice", "user:bob"])) for n in range(5)]
    empty = bundle_of(scenario("service_owners", []))
    full = bundle_of(scenario("service_owners", records))
    denied = bundle_of(scenario("service_owners", records, grants=[]))
    assert empty.guards == full.guards == denied.guards
    query = parse_packet(scenario("service_owners", [])).query
    assert conservative_guards(query, TENANT) == conservative_guards(query, TENANT) == empty.guards
    assert conservative_guards(query, "t:beta") != empty.guards


def test_guard_validation():
    with pytest.raises(ValueError):
        LogicalGuard(TENANT, "issue", "project_id", WILDCARD)
    with pytest.raises(ValueError):
        LogicalGuard(TENANT, "author", "author_id", "x")


def test_c09_narrow_project_guard_alone_misses_a_result_changing_insert():
    """Discrepancy D-2: `issue.project_id = P` alone violates I4 under M1.3-05 / P-14."""
    base = [issue("i1")]
    packet_dict = scenario("open_high_priority", base)
    bundle = bundle_of(packet_dict)
    no_project = issue("i9", project=None)
    no_project["fields"].pop("project_id")
    after = scenario("open_high_priority", base + [no_project])
    assert result(after) == {"status": "insufficient_data"}  # the answer really changes
    image = parse_fact(no_project, "image")
    narrow = LogicalGuard(TENANT, "issue", "project_id", SCOPE)
    assert not matches(narrow, image)
    assert any(matches(guard, image) for guard in bundle.guards)
    impact = assess(bundle, FactChange(TENANT, "issue", Image.ABSENT, image))
    assert impact.verdict is Verdict.REEVALUATE


# --------------------------------------------------------------------------- membership: observed and unscoped guards
#
# Reconciliation with Arnold's A2 finding (phase-2-arnold 9d3e921, docs/phase2-arnold-m2.md): an observed-time
# issue row of the scope's source in another project must invalidate a membership result. Every expectation below
# comes from a fresh evaluation by this oracle; nothing is taken from B0 or from Arnold's code.

OTHER_PROJECT = "jira:demo:project:200"
MEMBERSHIP = ("open_high_priority", "count_open_high_priority")


def _key_of(record):
    return record["fact_id"], record["version"]


def membership_change(base, old=None, new=None, denies=()):
    """Assess one issue change against both membership templates and evaluate the changed packet afresh.

    Returns ``(changed, targeted_hits, impact)``, identical for List and Count. ``targeted_hits`` names the
    bound guards (no wildcard) matched by the old or new image.
    """
    outcomes = set()
    for template in MEMBERSHIP:
        before = scenario(template, base, grants=grants_for(*base, *[r for r in (old, new) if r]), denies=denies)
        bundle = bundle_of(before)
        after = copy.deepcopy(before)
        after["facts"] = [r for r in after["facts"] if old is None or _key_of(r) != _key_of(old)]
        after["facts"] += [new] if new is not None else []
        images = [parse_fact(r, side) for r, side in ((old, "old"), (new, "new")) if r is not None]
        change = FactChange(TENANT, "issue", images[0] if old else Image.ABSENT,
                            images[-1] if new else Image.ABSENT)
        impact = assess(bundle, change)
        changed = result(after) != {"status": "exact", **bundle.payload}
        hits = tuple(sorted((g.key_kind, g.value) for g in targeted(bundle.guards)
                            if any(matches(g, image) for image in images)))
        assert any(matches(g, image) for g in bundle.guards for image in images), "full set must match"
        if changed:  # I4: a result-changing write never gets a claim
            assert impact.verdict is Verdict.REEVALUATE, impact
        outcomes.add((changed, hits, impact.verdict))
    assert len(outcomes) == 1, outcomes  # List and Count share one membership computation
    return outcomes.pop()


SCOPE_HIT = ("project_id", SCOPE)
UNSCOPED_HIT = ("project_id", UNSCOPED)
OBSERVED_HIT = (TIME_BASIS, "observed")


def test_observed_issue_in_the_queried_project():
    observed = issue("o9", issue="jira:demo:issue:9", time_basis="observed")
    assert membership_change([issue("i1")], new=observed) == (True, (OBSERVED_HIT, SCOPE_HIT), Verdict.REEVALUATE)


def test_observed_issue_in_another_project_of_the_same_source():
    """Arnold's case. The observed row makes no effective-time claim, so its project cannot exclude it at the
    requested instant: the result becomes insufficient_data. Only the time-basis guard sees it."""
    observed = issue("o9", issue="jira:demo:issue:9", project=OTHER_PROJECT, time_basis="observed")
    base = [issue("i1")]
    before = scenario("count_open_high_priority", base)
    assert result(before)["visible_count"] == 1
    assert result(scenario("count_open_high_priority", base + [observed])) == {"status": "insufficient_data"}
    assert membership_change(base, new=observed) == (True, (OBSERVED_HIT,), Verdict.REEVALUATE)
    c09_pair = (LogicalGuard(TENANT, "issue", "project_id", SCOPE),
                LogicalGuard(TENANT, "issue", "project_id", UNSCOPED))
    assert not any(matches(guard, parse_fact(observed, "new")) for guard in c09_pair)
    # a hidden observation moving between two other projects changes nothing, but is still matched
    moved = issue("o9", version="2", issue="jira:demo:issue:9", project="jira:demo:project:300",
                  time_basis="observed")
    assert membership_change(base + [observed], old=observed, new=moved, denies=[observed["resource_id"]]) == \
        (False, (OBSERVED_HIT,), Verdict.REEVALUATE)


def test_observed_issue_from_an_unrelated_source_is_matched_but_changes_nothing():
    """Precision cost, not an error: the time-basis guard has no source qualifier, so it over-matches."""
    foreign = issue("o9", issue="jira:other:issue:9", project="jira:other:project:1", time_basis="observed")
    assert membership_change([issue("i1")], new=foreign) == (False, (OBSERVED_HIT,), Verdict.REEVALUATE)


def test_effective_issue_in_another_project_for_a_non_member():
    """Both P-14 interpretations agree: a new issue elsewhere changes nothing and matches no bound guard."""
    elsewhere = issue("e9", issue="jira:demo:issue:9", project=OTHER_PROJECT)
    assert membership_change([issue("i1")], new=elsewhere) == (False, (), Verdict.REEVALUATE)
    for template in MEMBERSHIP:
        after = scenario(template, [issue("i1"), elsewhere])
        assert result(p14_interpretation_a(after)) == result(after) == result(scenario(template, [issue("i1")]))


# P-14 is UNRESOLVED (README P-14). Both interpretations are kept as separate regression cases. Neither
# expectation may be edited to match B0 or the other interpretation without a recorded team decision.

COUNTERCLAIM = issue("e1", issue="jira:demo:issue:1", project=OTHER_PROJECT)


@pytest.mark.parametrize("template", MEMBERSHIP)
def test_p14_interpretation_a_counterclaim_is_ineligible_and_changes_nothing(template):
    """A: an effective assertion in another project is not a candidate, so membership is unchanged and the three
    bound guards need not see it. B0 and Arnold's ``test_effective_counterclaim_for_another_project_does_not_
    change_membership`` (9d3e921) behave this way."""
    before = scenario(template, [issue("i1")])
    after = scenario(template, [issue("i1"), COUNTERCLAIM])
    assert result(p14_interpretation_a(after)) == result(before)
    assert result(before)["status"] == "exact"
    image = parse_fact(COUNTERCLAIM, "new")
    assert not any(matches(guard, image) for guard in targeted(bundle_of(before).guards))


@pytest.mark.parametrize("template", MEMBERSHIP)
def test_p14_interpretation_b_counterclaim_gives_insufficient_data(template):
    """B: assertions are grouped by issue id before the project filter, so a visible effective assertion placing
    a member issue in another project is a disagreement. Only the issue wildcard sees it."""
    after = scenario(template, [issue("i1"), COUNTERCLAIM])
    assert result(after) == {"status": "insufficient_data"}
    assert membership_change([issue("i1")], new=COUNTERCLAIM) == (True, (), Verdict.REEVALUATE)
    # a hidden counterclaim cannot disagree under either interpretation
    hidden = scenario(template, [issue("i1"), COUNTERCLAIM], denies=[COUNTERCLAIM["resource_id"]])
    assert result(hidden) == result(p14_interpretation_a(hidden)) == result(scenario(template, [issue("i1")]))


def test_p14_the_oracle_evaluates_interpretation_b_provisionally_and_the_guards_cover_both():
    """Records, without choosing, which interpretation the evaluator currently computes. If this fails, the
    evaluator's P-14 behaviour changed and README P-14 must be updated with the team's decision."""
    after = scenario("open_high_priority", [issue("i1"), COUNTERCLAIM])
    assert result(after) == {"status": "insufficient_data"} != result(p14_interpretation_a(after))
    guards = {(g.key_kind, g.value) for g in bundle_of(scenario("open_high_priority", [issue("i1")])).guards}
    assert guards == {("project_id", SCOPE), ("project_id", UNSCOPED), (TIME_BASIS, "observed"), ("*", "*")}


@pytest.mark.parametrize("damage", ["absent", "null"])
def test_explicitly_absent_time_basis_is_refused_and_only_an_unknown_image_remains(damage):
    record = issue("o9", issue="jira:demo:issue:9", project=OTHER_PROJECT)
    if damage == "absent":
        del record["time_basis"]
    else:
        record["time_basis"] = None
    with pytest.raises(OracleInputError, match="time_basis"):
        parse_fact(record, "image")
    bundle = bundle_of(scenario("open_high_priority", [issue("i1")]))
    impact = assess(bundle, FactChange(TENANT, "issue", Image.ABSENT, Image.UNKNOWN))
    assert impact.verdict is Verdict.REEVALUATE and impact.reasons == ("unknown_image_relation_scope",)


def test_unknown_time_basis_values_fields_and_key_kinds_are_refused():
    record = issue("o9", issue="jira:demo:issue:9", time_basis="estimated")
    with pytest.raises(OracleInputError, match="time_basis"):
        parse_fact(record, "image")
    renamed = issue("o9", issue="jira:demo:issue:9")
    renamed["observed_basis"] = renamed.pop("time_basis")
    with pytest.raises(OracleInputError):
        parse_fact(renamed, "image")
    for bad in [(TENANT, "issue", TIME_BASIS, "estimated"), (TENANT, "issue", "time_basis", "observed"),
                (TENANT, "ownership", TIME_BASIS, "observed"), (TENANT, "ownership", "service_id", UNSCOPED),
                (TENANT, "issue", "issue_id", UNSCOPED)]:
        with pytest.raises(ValueError):
            LogicalGuard(*bad)


def test_project_moves_and_unscoped_records():
    member = issue("i1")
    other = issue("i9", issue="jira:demo:issue:9", project=OTHER_PROJECT)
    unscoped_closed = issue("u9", issue="jira:demo:issue:9", project=None, status=("9", "CLOSED"))
    # out of the scope: the old image carries the scope key
    assert membership_change([member], old=member, new=issue("i1", version="2", project=OTHER_PROJECT)) == \
        (True, (SCOPE_HIT,), Verdict.REEVALUATE)
    # into the scope: the new image carries it
    assert membership_change([member, other], old=other,
                             new=issue("i9", version="2", issue="jira:demo:issue:9")) == \
        (True, (SCOPE_HIT,), Verdict.REEVALUATE)
    # losing the project makes a member undecidable
    assert membership_change([member], old=member, new=issue("i1", version="2", project=None)) == \
        (True, (UNSCOPED_HIT, SCOPE_HIT), Verdict.REEVALUATE)
    # an unscoped open issue is undecidable; an unscoped closed one is excluded by status but still matched
    assert membership_change([member], new=issue("u9", issue="jira:demo:issue:9", project=None)) == \
        (True, (UNSCOPED_HIT,), Verdict.REEVALUATE)
    assert membership_change([member], new=unscoped_closed) == (False, (UNSCOPED_HIT,), Verdict.REEVALUATE)
    # an unscoped record gaining a project elsewhere is seen through its old image
    assert membership_change([member, unscoped_closed], old=unscoped_closed,
                             new=issue("u9", version="2", issue="jira:demo:issue:9", project=OTHER_PROJECT)) == \
        (False, (UNSCOPED_HIT,), Verdict.REEVALUATE)
    # an effective row elsewhere becoming an observation is seen only through the time-basis guard
    assert membership_change([member, other], old=other,
                             new=issue("i9", version="2", issue="jira:demo:issue:9", project=OTHER_PROJECT,
                                       time_basis="observed")) == (True, (OBSERVED_HIT,), Verdict.REEVALUATE)


# --------------------------------------------------------------------------- data changes

def test_insert_matching_a_guard_requires_reevaluation_even_into_an_empty_result():
    bundle = bundle_of(scenario("service_owners", []))
    image = parse_fact(owner("o1", "user:alice"), "image")
    assert assess(bundle, FactChange(TENANT, "ownership", Image.ABSENT, image)).verdict is Verdict.REEVALUATE


def test_insert_outside_every_guard_is_unaffected():
    records = [owner("o1", "user:alice")]
    packet_dict = scenario("service_owners", records)
    bundle = bundle_of(packet_dict)
    other = owner("o9", "user:bob", service="svc:search")
    impact = assess(bundle, FactChange(TENANT, "ownership", Image.ABSENT, parse_fact(other, "image")))
    assert impact.verdict is Verdict.UNAFFECTED
    assert result(scenario("service_owners", records + [other])) == {"status": "exact", **impact.predicted_payload}


def test_deleting_one_alternative_is_predicted():
    records = [owner("o1", "user:alice"), owner("o2", "user:alice")]
    bundle = bundle_of(scenario("service_owners", records))
    impact = assess(bundle, FactChange(TENANT, "ownership", parse_fact(records[0], "old"), Image.ABSENT))
    assert impact.verdict is Verdict.STILL_SUPPORTED
    assert result(scenario("service_owners", records[1:])) == {"status": "exact", **impact.predicted_payload}


def test_source_revision_with_unchanged_row_requires_reevaluation():
    """C-10: equal projected rows can still have changed evidence."""
    old = owner("o1", "user:alice")
    new = owner("o1", "user:alice", source={"source_id": "src:o1", "version": "2", "resource_id": "src-acl:o1:2"})
    bundle = bundle_of(scenario("service_owners", [old]))
    impact = assess(bundle, FactChange(TENANT, "ownership", parse_fact(old, "old"), parse_fact(new, "new")))
    assert impact.verdict is Verdict.REEVALUATE
    assert set(impact.reasons) == {"record_dependency", "guard_match"}


def test_moving_an_issue_out_of_scope_matches_the_old_image():
    old = issue("i1")
    moved = issue("i1", version="2", project="jira:demo:project:200")
    bundle = bundle_of(scenario("open_high_priority", [old]))
    impact = assess(bundle, FactChange(TENANT, "issue", parse_fact(old, "old"), parse_fact(moved, "new")))
    assert impact.verdict is Verdict.REEVALUATE and "record_dependency" in impact.reasons


def test_unknown_images_broaden_invalidation():
    bundle = bundle_of(scenario("issue_resolvers", [anchor()]))
    assert assess(bundle, FactChange(TENANT, "author", Image.UNKNOWN, Image.UNKNOWN)).verdict is Verdict.REEVALUATE
    assert assess(bundle, FactChange(TENANT, None, Image.UNKNOWN, Image.UNKNOWN)).verdict is Verdict.REEVALUATE
    assert assess(bundle, FactChange(TENANT, "ownership", Image.UNKNOWN, Image.UNKNOWN)).verdict is Verdict.UNAFFECTED


def test_other_tenant_changes_are_unaffected():
    bundle = bundle_of(scenario("service_owners", [owner("o1", "user:alice")]))
    foreign = parse_fact(owner("o1", "user:alice", tenant="t:beta"), "image")
    assert assess(bundle, FactChange("t:beta", "ownership", Image.ABSENT, foreign)).verdict is Verdict.UNAFFECTED
    assert assess(bundle, PolicyChange("t:beta", revoked=frozenset({"acl:o1"}))).verdict is Verdict.UNAFFECTED


def test_mapping_and_coverage_changes_move_their_fences():
    bundle = bundle_of(scenario("open_high_priority", [issue("i1")]))
    impact = assess(bundle, MappingChange(TENANT, SCOPE))
    assert (impact.verdict, impact.fences) == (Verdict.REEVALUATE, ("mapping",))
    assert assess(bundle, MappingChange(TENANT, "jira:demo:project:200")).verdict is Verdict.UNAFFECTED
    owners = bundle_of(scenario("service_owners", [owner("o1", "user:alice")]))
    assert assess(owners, MappingChange(TENANT, SCOPE)).verdict is Verdict.UNAFFECTED
    assert assess(owners, CoverageChange(TENANT)).fences == ("coverage",)


def test_fact_change_validation():
    image = parse_fact(owner("o1", "user:alice"), "image")
    with pytest.raises(ValueError):
        FactChange(TENANT, "ownership", Image.ABSENT, Image.ABSENT)
    with pytest.raises(ValueError):
        FactChange(TENANT, "issue", Image.ABSENT, image)
    with pytest.raises(ValueError):
        FactChange(TENANT, None, Image.ABSENT, image)


# --------------------------------------------------------------------------- temporal invalidation

def test_future_closure_bounds_the_window_and_the_answer_changes_there():
    still_open = issue("i1", valid_to="2026-01-12T00:00:00Z")
    closed = issue("i1", version="2", status=("9", "CLOSED"), valid_from="2026-01-12T00:00:00Z")
    packet_dict = scenario("count_open_high_priority", [still_open, closed])
    bundle = bundle_of(packet_dict)
    assert bundle.expires_at == at("2026-01-12") and bundle.payload["visible_count"] == 1

    inside = assess(bundle, ValidTimeAdvance(at("2026-01-11")))
    assert inside.verdict is Verdict.UNAFFECTED
    assert result({**packet_dict, "valid_at": "2026-01-11T23:59:59Z"}) == {"status": "exact", **inside.predicted_payload}
    assert assess(bundle, ValidTimeAdvance(at("2026-01-12"))).verdict is Verdict.REEVALUATE
    assert result({**packet_dict, "valid_at": "2026-01-12T00:00:00Z"})["visible_count"] == 0
    assert assess(bundle, ValidTimeAdvance(at("2026-01-09"))).reasons == ("before_resolution_instant",)


def test_future_start_bounds_an_empty_result():
    packet_dict = scenario("service_owners", [owner("o1", "user:alice", valid_from="2026-01-15T00:00:00Z")])
    bundle = bundle_of(packet_dict)
    assert bundle.payload == {"rows": []} and bundle.expires_at == at("2026-01-15")
    assert result({**packet_dict, "valid_at": "2026-01-15T00:00:00Z"})["rows"] != []


def test_no_relevant_future_boundary_means_no_expiry():
    bundle = bundle_of(scenario("service_owners", [owner("o1", "user:alice"),
                                                   owner("o9", "user:bob", service="svc:search",
                                                         valid_from="2026-01-15T00:00:00Z")]))
    assert bundle.expires_at is None
    assert assess(bundle, ValidTimeAdvance(at("2030-01-01"))).verdict is Verdict.UNAFFECTED


def test_versions_unknown_at_the_read_epoch_do_not_bound_the_window():
    later_known = owner("o2", "user:bob", valid_from="2026-01-12T00:00:00Z", tx_from=7)
    bundle = bundle_of(scenario("service_owners", [owner("o1", "user:alice"), later_known], committed_epoch=7))
    assert bundle.expires_at is None


# --------------------------------------------------------------------------- determinism

def test_bundle_is_independent_of_input_order():
    records = [anchor(), anchor("root2"), link("l1", COMMIT_A), link("l2", COMMIT_B), link("l3", COMMIT_A),
               commit("c1", COMMIT_A, AUTHOR_1), commit("c2", COMMIT_B, AUTHOR_2), author("a1", AUTHOR_1),
               author("a2", AUTHOR_2), author("a1b", AUTHOR_1, source=shared_source())]
    baseline = canonical_json(bundle_of(scenario("issue_resolvers", records)).to_dict())
    rng = random.Random(11)
    for _ in range(10):
        shuffled = records[:]
        rng.shuffle(shuffled)
        assert canonical_json(bundle_of(scenario("issue_resolvers", shuffled)).to_dict()) == baseline


def test_bundle_serialization_is_json_and_measures_itself():
    bundle = bundle_of(scenario("service_owners", [owner("o1", "user:alice")]))
    document = bundle.to_dict()
    assert json.loads(canonical_json(document)) == document
    size = document["size"]
    content = {key: value for key, value in document.items() if key != "size"}
    assert size["encoded_bytes"] == len(canonical_json(content).encode("utf-8"))
    assert (size["rows"], size["witnesses"], size["atoms"]) == (1, 1, 1)
    assert document["schema_version"] == "tide-oracle-evidence-v0"
