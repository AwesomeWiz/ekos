"""Hand-labelled authorization scenarios C, D, H and J (D4 readiness audit), AT01 packet v1 policy only.

Every expected answer below is written out by hand from the scenario: which
facts are readable, which complete witnesses survive, and how they are ordered
(rows by key, witnesses by fact-version key). Each case is then also checked
against a fresh evaluation and, where a bundle exists, against the prediction
of ``assess``. Nothing comes from B0, A2 or A3.

These cases add positions the D3 evidence tests do not reach: shared
additional resources, a shared author across two resolver pairs, alternatives
at the commit and author slots, List membership with mixed shared and
alternative witnesses, hiding by default deny as well as by explicit deny, and
superseded source versions. No C-08 v2 field is used.
"""

import copy

import pytest

from builders import (AUTHOR_1, AUTHOR_2, COMMIT_A, COMMIT_B, TENANT, anchor, author, commit, grants_for,
                      issue, link, owner, ref, result, scenario)
from tide_oracle.compiler import compile_packet
from tide_oracle.evidence import Completeness, SourceRef
from tide_oracle.invalidation import FactChange, Image, PolicyChange, Verdict, assess
from tide_oracle.schema import parse_fact, parse_packet

OTHER_PROJECT = "jira:demo:project:200"
TICKET = {"source_id": "src:ticket", "version": "4", "resource_id": "src-acl:ticket:4"}


def bundle_of(packet_dict):
    evidence = compile_packet(parse_packet(packet_dict))
    assert evidence.completeness is Completeness.COMPLETE, evidence
    return evidence.bundle


def revoke(packet_dict, resource, expected_before, expected_after, verdict):
    """Check both hand labels against fresh evaluation, and the prediction against the second label."""
    after = copy.deepcopy(packet_dict)
    after["policy"]["read_denies"] = sorted(set(after["policy"]["read_denies"]) | {resource})
    assert result(packet_dict) == expected_before
    assert result(after) == expected_after
    impact = assess(bundle_of(packet_dict), PolicyChange(TENANT, revoked=frozenset({resource})))
    assert impact.verdict is verdict, impact
    assert {"status": "exact", **impact.predicted_payload} == expected_after
    return impact


def exact(**payload):
    return {"status": "exact", **payload}


def path(*records):
    return [ref(record) for record in records]


def ref_citing_ticket(record):
    """P-02 wire reference of a fact with one additional source: the base five plus ``[[source_id, version]]``."""
    return ref(record) + [[["src:ticket", "4"]]]


# --------------------------------------------------------------------------- C: shared witness dependency

def test_c_shared_additional_resource_removes_every_owner_that_requires_it():
    alice = owner("o1", "user:alice", additional_resources=["acl:team:core"])
    bob = owner("o2", "user:bob", additional_resources=["acl:team:core"])
    carol = owner("o3", "user:carol")
    impact = revoke(scenario("service_owners", [alice, bob, carol]), "acl:team:core",
                    exact(rows=[{"owner_id": "user:alice", "witnesses": [ref(alice)]},
                                {"owner_id": "user:bob", "witnesses": [ref(bob)]},
                                {"owner_id": "user:carol", "witnesses": [ref(carol)]}]),
                    exact(rows=[{"owner_id": "user:carol", "witnesses": [ref(carol)]}]),
                    Verdict.RESULT_CHANGED)
    assert impact.lost_rows == (("user:alice",), ("user:bob",))


def test_c_shared_author_atom_removes_both_resolver_pairs():
    root, l1, l2 = anchor(), link("l1", COMMIT_A), link("l2", COMMIT_B)
    c1, c2, a1 = commit("c1", COMMIT_A, AUTHOR_1), commit("c2", COMMIT_B, AUTHOR_1), author("a1", AUTHOR_1)
    impact = revoke(scenario("issue_resolvers", [root, l1, l2, c1, c2, a1]), "acl:a1",
                    exact(rows=[{"commit_id": COMMIT_A, "author_id": AUTHOR_1, "witnesses": [path(root, l1, c1, a1)]},
                                {"commit_id": COMMIT_B, "author_id": AUTHOR_1, "witnesses": [path(root, l2, c2, a1)]}]),
                    exact(rows=[]), Verdict.RESULT_CHANGED)
    assert impact.removed_witnesses == 2


def test_c_shared_anchor_source_removes_every_path():
    root, l1, l2 = anchor(), link("l1", COMMIT_A), link("l2", COMMIT_A)
    c1, a1 = commit("c1", COMMIT_A, AUTHOR_1), author("a1", AUTHOR_1)
    revoke(scenario("issue_resolvers", [root, l1, l2, c1, a1]), "src-acl:root:1",
           exact(rows=[{"commit_id": COMMIT_A, "author_id": AUTHOR_1,
                        "witnesses": [path(root, l1, c1, a1), path(root, l2, c1, a1)]}]),
           exact(rows=[]), Verdict.RESULT_CHANGED)


def test_c_list_membership_shared_source_with_a_surviving_alternative():
    """Issue 1 keeps its alternative that does not cite the ticket; issue 2 has no other witness."""
    i1 = issue("i1", additional_sources=[TICKET])
    i1b = issue("i1b")
    i2 = issue("i2", issue="jira:demo:issue:2", additional_sources=[TICKET])
    packet_dict = scenario("open_high_priority", [i1, i1b, i2])
    assert SourceRef(*TICKET.values()) in bundle_of(packet_dict).source_dependencies
    impact = revoke(packet_dict, "src-acl:ticket:4",
                    exact(rows=[{"issue_id": "jira:demo:issue:1", "witnesses": [[ref_citing_ticket(i1)], [ref(i1b)]]},
                                {"issue_id": "jira:demo:issue:2", "witnesses": [[ref_citing_ticket(i2)]]}]),
                    exact(rows=[{"issue_id": "jira:demo:issue:1", "witnesses": [[ref(i1b)]]}]),
                    Verdict.RESULT_CHANGED)
    assert impact.removed_witnesses == 2 and impact.lost_rows == (("jira:demo:issue:2",),)


# --------------------------------------------------------------------------- D: one alternative revoked

def test_d_alternative_at_the_author_slot():
    root, l1, c1 = anchor(), link("l1", COMMIT_A), commit("c1", COMMIT_A, AUTHOR_1)
    a1, a1b = author("a1", AUTHOR_1), author("a1b", AUTHOR_1)
    row = {"commit_id": COMMIT_A, "author_id": AUTHOR_1}
    revoke(scenario("issue_resolvers", [root, l1, c1, a1, a1b]), "acl:a1b",
           exact(rows=[{**row, "witnesses": [path(root, l1, c1, a1), path(root, l1, c1, a1b)]}]),
           exact(rows=[{**row, "witnesses": [path(root, l1, c1, a1)]}]), Verdict.STILL_SUPPORTED)


def test_d_alternative_at_the_commit_slot_revoked_through_its_source():
    root, l1, a1 = anchor(), link("l1", COMMIT_A), author("a1", AUTHOR_1)
    c1, c1b = commit("c1", COMMIT_A, AUTHOR_1), commit("c1b", COMMIT_A, AUTHOR_1)
    row = {"commit_id": COMMIT_A, "author_id": AUTHOR_1}
    revoke(scenario("issue_resolvers", [root, l1, c1, c1b, a1]), "src-acl:c1b:1",
           exact(rows=[{**row, "witnesses": [path(root, l1, c1, a1), path(root, l1, c1b, a1)]}]),
           exact(rows=[{**row, "witnesses": [path(root, l1, c1, a1)]}]), Verdict.STILL_SUPPORTED)


def test_d_list_membership_alternative_revoked_through_its_source_only():
    i1, i1b = issue("i1"), issue("i1b")
    revoke(scenario("open_high_priority", [i1, i1b]), "src-acl:i1:1",
           exact(rows=[{"issue_id": "jira:demo:issue:1", "witnesses": [[ref(i1)], [ref(i1b)]]}]),
           exact(rows=[{"issue_id": "jira:demo:issue:1", "witnesses": [[ref(i1b)]]}]), Verdict.STILL_SUPPORTED)


def test_d_owner_alternative_revoked_through_an_additional_source():
    cited, plain = owner("o1", "user:alice", additional_sources=[TICKET]), owner("o2", "user:alice")
    revoke(scenario("service_owners", [cited, plain]), "src-acl:ticket:4",
           exact(rows=[{"owner_id": "user:alice", "witnesses": [ref_citing_ticket(cited), ref(plain)]}]),
           exact(rows=[{"owner_id": "user:alice", "witnesses": [ref(plain)]}]), Verdict.STILL_SUPPORTED)


# --------------------------------------------------------------------------- H: hidden conflicting assertions

def hidden_case(template, visible, threat, expected, threatened, *, hide):
    """The hidden threat leaves the hand-labelled answer; the same threat readable gives ``threatened``."""
    plain = scenario(template, visible)
    everything = grants_for(*visible, *threat)
    if hide == "deny":
        hidden = scenario(template, visible + threat, grants=everything, denies=[threat[0]["resource_id"]])
    else:  # default deny: the threat's source resource is simply never granted
        hidden = scenario(template, visible + threat,
                          grants=[r for r in everything if r != threat[0]["source"]["resource_id"]])
    assert result(plain) == result(hidden) == expected
    assert result(scenario(template, visible + threat)) == threatened


@pytest.mark.parametrize("hide", ["deny", "default_deny"])
def test_h_owners_hidden_competing_and_observed_owners(hide):
    alice = owner("o1", "user:alice")
    expected = exact(rows=[{"owner_id": "user:alice", "witnesses": [ref(alice)]}])
    rival = owner("o2", "user:bob")
    hidden_case("service_owners", [alice], [rival], expected,
                exact(rows=[{"owner_id": "user:alice", "witnesses": [ref(alice)]},
                            {"owner_id": "user:bob", "witnesses": [ref(rival)]}]), hide=hide)
    hidden_case("service_owners", [alice], [owner("o3", "user:carol", time_basis="observed")], expected,
                {"status": "insufficient_data"}, hide=hide)


@pytest.mark.parametrize("template", ["open_high_priority", "count_open_high_priority"])
@pytest.mark.parametrize("hide", ["deny", "default_deny"])
def test_h_membership_hidden_observation_elsewhere_and_hidden_overlapping_version(template, hide):
    member = issue("i1")
    row = {"issue_id": "jira:demo:issue:1", "witnesses": [[ref(member)]]}
    expected = exact(rows=[row]) if template == "open_high_priority" else exact(visible_count=1, evidence=[row])
    observed = issue("o9", issue="jira:demo:issue:9", project=OTHER_PROJECT, time_basis="observed")
    hidden_case(template, [member], [observed], expected, {"status": "insufficient_data"}, hide=hide)
    overlap = issue("i1", version="2", status=("9", "CLOSED"), resource_id="acl:i1:v2")
    hidden_case(template, [member], [overlap], expected, {"status": "unavailable"}, hide=hide)


@pytest.mark.parametrize("hide", ["deny", "default_deny"])
def test_h_resolvers_hidden_unresolved_author_and_hidden_competing_attribution(hide):
    root, l1, c1, a1 = anchor(), link("l1", COMMIT_A), commit("c1", COMMIT_A, AUTHOR_1), author("a1", AUTHOR_1)
    chain = [root, l1, c1, a1]
    expected = exact(rows=[{"commit_id": COMMIT_A, "author_id": AUTHOR_1, "witnesses": [path(*chain)]}])
    hidden_case("issue_resolvers", chain, [commit("c9", COMMIT_A, None)], expected,
                {"status": "insufficient_data"}, hide=hide)
    rival, a2 = commit("c2", COMMIT_A, AUTHOR_2), author("a2", AUTHOR_2)
    hidden_case("issue_resolvers", chain, [rival, a2], expected,
                exact(rows=[{"commit_id": COMMIT_A, "author_id": AUTHOR_1, "witnesses": [path(*chain)]},
                            {"commit_id": COMMIT_A, "author_id": AUTHOR_2, "witnesses": [path(root, l1, rival, a2)]}]),
                hide=hide)


# --------------------------------------------------------------------------- J: superseded source evidence

def superseded(builder, *args, **kwargs):
    """Version 1 known for epochs 1..4, superseded at epoch 5 by version 2 citing a new source version."""
    first = builder(*args, version="1", tx_from=1, tx_to=5, **kwargs)
    second = builder(*args, version="2", tx_from=5, **kwargs)
    return first, second


def test_j_owner_witness_cites_the_source_version_known_at_the_read_epoch():
    first, second = superseded(owner, "o1", "user:alice")
    assert ref(first) == ["t:alpha", "o1", "1", "src:o1", "1"] and ref(second) == ["t:alpha", "o1", "2", "src:o1", "2"]
    before = scenario("service_owners", [first, second], known_epoch=4)
    after = scenario("service_owners", [first, second], known_epoch=6)
    assert result(before) == exact(rows=[{"owner_id": "user:alice", "witnesses": [ref(first)]}])
    assert result(after) == exact(rows=[{"owner_id": "user:alice", "witnesses": [ref(second)]}])
    # revoking the superseded source version matters only where that version is the evidence
    old_source = first["source"]["resource_id"]
    assert result(scenario("service_owners", [first, second], known_epoch=6, denies=[old_source])) == result(after)
    assert result(scenario("service_owners", [first, second], known_epoch=4, denies=[old_source])) == exact(rows=[])


def test_j_bundle_on_a_superseded_source_must_be_reevaluated_and_cites_only_the_old_version():
    current = owner("o1", "user:alice")
    bundle = bundle_of(scenario("service_owners", [current]))
    assert bundle.source_dependencies == (SourceRef("src:o1", "1", "src-acl:o1:1"),)
    closed = owner("o1", "user:alice", tx_to=5)
    replacement = owner("o1", "user:alice", version="2", tx_from=5)
    close = assess(bundle, FactChange(TENANT, "ownership", parse_fact(current, "old"), parse_fact(closed, "new")))
    insert = assess(bundle, FactChange(TENANT, "ownership", Image.ABSENT, parse_fact(replacement, "new")))
    assert close.verdict is Verdict.REEVALUATE and "record_dependency" in close.reasons
    assert insert.verdict is Verdict.REEVALUATE and insert.reasons == ("guard_match",)
    # the reevaluated answer has the same row but different evidence
    assert result(scenario("service_owners", [closed, replacement])) == \
        exact(rows=[{"owner_id": "user:alice", "witnesses": [ref(replacement)]}])


@pytest.mark.parametrize("template", ["open_high_priority", "count_open_high_priority"])
def test_j_membership_resourced_assertion_keeps_the_count_and_changes_the_evidence(template):
    first, second = superseded(issue, "i1")
    before, after = (scenario(template, [first, second], known_epoch=k) for k in (4, 6))
    rows_before = [{"issue_id": "jira:demo:issue:1", "witnesses": [[ref(first)]]}]
    rows_after = [{"issue_id": "jira:demo:issue:1", "witnesses": [[ref(second)]]}]
    if template == "open_high_priority":
        assert (result(before), result(after)) == (exact(rows=rows_before), exact(rows=rows_after))
    else:
        assert (result(before), result(after)) == (exact(visible_count=1, evidence=rows_before),
                                                   exact(visible_count=1, evidence=rows_after))


def test_j_resolver_link_superseded_then_old_source_revoked_keeps_the_pair_on_the_new_path():
    root, c1, a1 = anchor(), commit("c1", COMMIT_A, AUTHOR_1), author("a1", AUTHOR_1)
    old_link, new_link = superseded(link, "l1", COMMIT_A)
    packet_dict = scenario("issue_resolvers", [root, old_link, new_link, c1, a1], known_epoch=6)
    expected = exact(rows=[{"commit_id": COMMIT_A, "author_id": AUTHOR_1, "witnesses": [path(root, new_link, c1, a1)]}])
    assert result(packet_dict) == expected
    revoke(packet_dict, old_link["source"]["resource_id"], expected, expected, Verdict.UNAFFECTED)
