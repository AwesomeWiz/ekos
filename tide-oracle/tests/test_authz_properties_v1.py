"""Authorization property suite v1: new grants (scenario E) and hidden-assertion non-interference (H).

Suite identity: ``tide-oracle-authz-v1``. Generation is fully determined by the
seeds. Worlds use AT01 packet v1 policy only (principal-level ``read_grants`` and
``read_denies``); no C-08 v2 field is used. Every expectation is either hand
labelled (the anchor cases) or a fresh evaluation by this oracle. Nothing comes
from B0, A2 or A3.

A fact is *readable* here when every resource it requires (fact, primary source,
additional resources, additional sources) is granted and none is denied. This is
written from the packet text (TIDE §6.2 default deny, deny precedence), not
taken from the oracle's ACL module.

Properties:

* H1 removal: dropping every unreadable fact leaves the public output (``result``
  and ``context``) byte-identical.
* H2 addition: adding unreadable assertions that would conflict with, or be
  undecidable against, the visible answer leaves the public output identical.
  Non-vacuity: the same assertions made readable do change the answer.
* E1 a grant always gives ``reevaluate`` for a compiled bundle, with no
  prediction and the policy fence moved.
* E2 the answer after a grant equals a fresh evaluation of the facts readable
  under the new policy (H1 applied to the new packet).
* E3 grants are not monotone improvements. Between two exact answers, rows and
  witnesses only grow. But a grant can also turn an exact answer into
  ``insufficient_data`` (a revealed conflict or undecidable assertion) or
  ``unavailable`` (a revealed integrity conflict). Each transition is exercised.
* E4 inside one pinned v1 policy view, a grant never turns ``unavailable`` or
  ``insufficient_data`` into ``exact``: every v1 failure cause is a readable
  fact, and a grant only adds readable facts. This is a derived v1 property,
  not a contract; a future policy model with indeterminate coverage can break it.

A failure is a finding to report, never a reason to edit frozen AT01 data.
"""

import copy
import json
import random
from collections import Counter

import pytest

from builders import (AUTHOR_1, AUTHOR_2, COMMIT_A, COMMIT_B, SCOPE, TENANT, anchor, author, commit, grants_for,
                      issue, link, owner, ref, result, run, scenario)
from tide_oracle.compiler import compile_packet
from tide_oracle.evidence import Completeness
from tide_oracle.invalidation import PolicyChange, Verdict, assess
from tide_oracle.schema import parse_packet

SUITE = "tide-oracle-authz-v1"
SEEDS = range(1, 101)
TEMPLATES = ("service_owners", "open_high_priority", "count_open_high_priority", "issue_resolvers")
GRANTS_PER_WORLD = 6
OTHER_PROJECT = "jira:demo:project:200"


# --------------------------------------------------------------------------- independent readability

def _required(record):
    return set(grants_for(record))


def _readable(record, policy):
    if policy is None or record["tenant"] != TENANT:
        return False
    required = _required(record)
    return required <= set(policy["read_grants"]) and not required & set(policy["read_denies"])


def _only_readable(packet_dict):
    trimmed = copy.deepcopy(packet_dict)
    trimmed["facts"] = [r for r in trimmed["facts"] if _readable(r, trimmed["policy"])]
    trimmed["extra_facts"] = [r for r in trimmed["extra_facts"] if _readable(r, trimmed["policy"])]
    return trimmed


def _public(packet_dict):
    return json.dumps(run(packet_dict), sort_keys=True)


def _rows(answer):
    """Row key -> set of witnesses, for an exact answer of any template."""
    rows = answer.get("rows", answer.get("evidence"))
    key_fields = [k for k in ("owner_id", "issue_id", "commit_id", "author_id") if rows and k in rows[0]]
    return {tuple(row[k] for k in key_fields): {json.dumps(w) for w in row["witnesses"]} for row in rows}


# --------------------------------------------------------------------------- hand-labelled anchors (E)

def _grant(packet_dict, *resources):
    after = copy.deepcopy(packet_dict)
    after["policy"]["read_grants"] = sorted(set(after["policy"]["read_grants"]) | set(resources))
    after["policy"]["read_denies"] = sorted(set(after["policy"]["read_denies"]) - set(resources))
    return after


def _bundle(packet_dict):
    evidence = compile_packet(parse_packet(packet_dict))
    return evidence.bundle if evidence.completeness is Completeness.COMPLETE else None


def test_e_anchor_new_grant_triggers_reevaluation_without_prediction():
    alice = owner("o1", "user:alice")
    bundle = _bundle(scenario("service_owners", [alice]))
    impact = assess(bundle, PolicyChange(TENANT, granted=frozenset({"acl:o2"})))
    assert (impact.verdict, impact.predicted_payload, impact.fences) == (Verdict.REEVALUATE, None, ("policy_epoch",))


def test_e_anchor_grant_reveals_a_previously_hidden_row():
    alice, bob = owner("o1", "user:alice"), owner("o2", "user:bob")
    before = scenario("service_owners", [alice, bob], denies=["acl:o2"])
    assert result(before) == {"status": "exact", "rows": [{"owner_id": "user:alice", "witnesses": [ref(alice)]}]}
    assert result(_grant(before, "acl:o2")) == {"status": "exact", "rows": [
        {"owner_id": "user:alice", "witnesses": [ref(alice)]}, {"owner_id": "user:bob", "witnesses": [ref(bob)]}]}


def test_e_anchor_grant_reveals_an_alternative_witness():
    records = [anchor(), link("l1", COMMIT_A), link("l2", COMMIT_A), commit("c1", COMMIT_A, AUTHOR_1),
               author("a1", AUTHOR_1)]
    root, l1, l2, c1, a1 = records
    before = scenario("issue_resolvers", records, grants=[r for r in grants_for(*records) if r != "src-acl:l2:1"])
    row = {"commit_id": COMMIT_A, "author_id": AUTHOR_1}
    assert result(before) == {"status": "exact",
                              "rows": [{**row, "witnesses": [[ref(root), ref(l1), ref(c1), ref(a1)]]}]}
    assert result(_grant(before, "src-acl:l2:1")) == {"status": "exact", "rows": [
        {**row, "witnesses": [[ref(root), ref(l1), ref(c1), ref(a1)], [ref(root), ref(l2), ref(c1), ref(a1)]]}]}


@pytest.mark.parametrize("template", ["open_high_priority", "count_open_high_priority"])
def test_e_anchor_grant_reveals_a_conflicting_assertion(template):
    """Not an improvement: the revealed closed assertion disagrees with the member, so exactness is lost."""
    member, closed = issue("i1"), issue("i1-counter", status=("9", "CLOSED"))
    before = scenario(template, [member, closed], denies=["acl:i1-counter"])
    assert result(before)["status"] == "exact"
    assert result(_grant(before, "acl:i1-counter")) == {"status": "insufficient_data"}


def test_e_anchor_grant_reveals_an_overlapping_version_and_the_read_becomes_unavailable():
    first = owner("o1", "user:alice")
    second = owner("o1", "user:bob", version="2", resource_id="acl:o1-v2")
    before = scenario("service_owners", [first, second], denies=["acl:o1-v2"])
    assert result(before)["status"] == "exact"
    assert result(_grant(before, "acl:o1-v2")) == {"status": "unavailable"}


def test_e_anchor_a_grant_cannot_rescue_a_failure_but_restoring_the_policy_view_can():
    """Within one pinned v1 view, unavailable and insufficient_data are caused by readable facts, so a grant
    cannot remove the cause. The informative transition from unavailable exists only when a missing policy view
    (``policy: null``) is restored, which is view availability, not a grant."""
    alice, observed = owner("o1", "user:alice"), owner("o2", "user:bob", time_basis="observed")
    insufficient = scenario("service_owners", [alice, observed])
    assert result(insufficient) == {"status": "insufficient_data"}
    assert result(_grant(insufficient, "acl:anything")) == {"status": "insufficient_data"}
    no_view = scenario("service_owners", [alice], policy=None)
    assert result(no_view) == {"status": "unavailable"}
    restored = scenario("service_owners", [alice])
    assert result(restored) == {"status": "exact", "rows": [{"owner_id": "user:alice", "witnesses": [ref(alice)]}]}


# --------------------------------------------------------------------------- seeded worlds

def _common(rng, version="1"):
    extra = {}
    if rng.random() < 0.15:
        extra["additional_resources"] = [f"acl:team:{rng.randrange(2)}"]
    if rng.random() < 0.12:
        shared = rng.randrange(2)
        extra["source"] = {"source_id": f"src:shared:{shared}", "version": "1",
                           "resource_id": f"src-acl:shared:{shared}"}
    if rng.random() < 0.08:
        extra["time_basis"] = "observed"
    return dict(version=version, **extra)


def _record(rng, template, name):
    if template == "service_owners":
        return owner(name, rng.choice(["user:alice", "user:alice", "user:bob", "user:carol"]), **_common(rng))
    if template == "issue_resolvers":
        kind = rng.choice(["anchor", "link", "link", "commit", "commit", "author", "author"])
        if kind == "anchor":
            return anchor(name, **_common(rng))
        if kind == "link":
            return link(name, rng.choice([COMMIT_A, COMMIT_B]), **_common(rng))
        if kind == "commit":
            return commit(name, rng.choice([COMMIT_A, COMMIT_B]), rng.choice([AUTHOR_1, AUTHOR_2] * 5 + [None]),
                          **_common(rng))
        return author(name, rng.choice([AUTHOR_1, AUTHOR_2]), **_common(rng))
    return issue(name, issue=f"jira:demo:issue:{rng.randrange(1, 5)}",
                 project=rng.choice([SCOPE] * 8 + [OTHER_PROJECT, None]),
                 status=rng.choice([("1", "OPEN")] * 4 + [("9", "CLOSED")]),
                 priority=rng.choice([("100", "HIGH"), ("150", "CRITICAL"), ("300", "LOW"), None]),
                 **_common(rng))


def _hide(rng, record, grants, denies):
    """Make one record unreadable by one of three v1 means."""
    how = rng.choice(["deny_fact", "ungrant_source", "deny_source"])
    if how == "deny_fact":
        denies.add(record["resource_id"])
    elif how == "ungrant_source":
        grants.discard(record["source"]["resource_id"])
    else:
        denies.add(record["source"]["resource_id"])


def _world(template, seed):
    rng = random.Random(f"{SUITE}/{template}/{seed}")
    records = []
    if template == "issue_resolvers":
        records = [anchor("root0"), link("link0", COMMIT_A), commit("commit0", COMMIT_A, AUTHOR_1),
                   author("author0", AUTHOR_1)]
    records += [_record(rng, template, f"r{n}") for n in range(rng.randrange(1, 7))]
    if rng.random() < 0.15:  # a second effective version of an existing fact: an integrity conflict if both visible
        twin = copy.deepcopy(rng.choice(records))
        twin["version"] = "2"
        twin["source"] = {**twin["source"], "version": "2", "resource_id": f"src-acl:{twin['fact_id']}:2"}
        twin["resource_id"] = f"acl:{twin['fact_id']}:v2"
        twin["time_basis"] = "effective"
        records.append(twin)
    grants, denies = set(grants_for(*records)), set()
    for record in records:
        if rng.random() < 0.3:
            _hide(rng, record, grants, denies)
    return rng, scenario(template, records, grants=sorted(grants), denies=sorted(denies))


def _hidden_threats(template, packet_dict):
    """Assertions that would change the answer if readable: (kind, records) pairs."""
    if template == "service_owners":
        return [("conflict", [owner("h1", "user:mallory")]),
                ("undecidable", [owner("h2", "user:alice", time_basis="observed")])]
    if template == "issue_resolvers":
        # a competing primary-author attribution for the linked commit, with its author atom
        return [("conflict", [commit("h1", COMMIT_A, AUTHOR_2), author("h2", AUTHOR_2)]),
                ("undecidable", [commit("h3", COMMIT_A, None)])]
    answer = result(packet_dict)
    members = [row["issue_id"] for row in answer.get("rows", answer.get("evidence", []))]
    target = members[0] if members else "jira:demo:issue:1"  # a closed assertion about a member disagrees with it
    return [("conflict", [issue("h1", issue=target, status=("9", "CLOSED"))]),
            ("undecidable", [issue("h2", issue="jira:demo:issue:9", priority=None)]),
            ("undecidable", [issue("h3", issue="jira:demo:issue:9", project=OTHER_PROJECT, time_basis="observed")])]


def _with(packet_dict, records, *, readable):
    """Add records, all readable, or each granted but explicitly denied (deny precedence must hide it)."""
    after = copy.deepcopy(packet_dict)
    after["facts"].extend(copy.deepcopy(records))
    after["policy"]["read_grants"] = sorted(set(after["policy"]["read_grants"]) | set(grants_for(*records)))
    if not readable:
        denied = {record["resource_id"] for record in records}
        after["policy"]["read_denies"] = sorted(set(after["policy"]["read_denies"]) | denied)
    return after


@pytest.fixture(scope="module")
def worlds():
    out = []
    for template in TEMPLATES:
        for seed in SEEDS:
            rng, packet_dict = _world(template, seed)
            grants = []
            unreadable = sorted({res for r in packet_dict["facts"] for res in _required(r)
                                 if res not in packet_dict["policy"]["read_grants"]
                                 or res in packet_dict["policy"]["read_denies"]})
            for _ in range(GRANTS_PER_WORLD):
                pool = unreadable or [f"acl:new:{seed}"]
                resource = rng.choice(pool)
                grants.append((resource, _grant(packet_dict, resource)))
            out.append((template, seed, packet_dict, grants))
    return out


# --------------------------------------------------------------------------- H: non-interference

def test_h1_removing_unreadable_facts_never_changes_the_public_output(worlds):
    hidden_worlds = 0
    for template, seed, packet_dict, _ in worlds:
        trimmed = _only_readable(packet_dict)
        hidden_worlds += len(trimmed["facts"]) < len(packet_dict["facts"])
        assert _public(trimmed) == _public(packet_dict), (template, seed)
    assert hidden_worlds >= 150


def test_h2_adding_hidden_conflicting_or_undecidable_assertions_never_changes_the_public_output(worlds):
    threatening = Counter()
    for template, seed, packet_dict, _ in worlds:
        base = _public(packet_dict)
        for kind, records in _hidden_threats(template, packet_dict):
            assert _public(_with(packet_dict, records, readable=False)) == base, (template, seed, kind)
            if _public(_with(packet_dict, records, readable=True)) != base:
                threatening[template, kind] += 1
    # non-vacuity: the hidden assertions are real threats, they change the answer when readable
    for template in TEMPLATES:
        for kind in ("conflict", "undecidable"):
            assert threatening[template, kind] >= 15, threatening


# --------------------------------------------------------------------------- E: new grants

def test_e1_a_grant_always_requires_reevaluation(worlds):
    checked = 0
    for template, seed, packet_dict, grants in worlds:
        bundle = _bundle(packet_dict)
        if bundle is None:
            continue
        for resource, _ in grants:
            impact = assess(bundle, PolicyChange(TENANT, granted=frozenset({resource})))
            assert impact.verdict is Verdict.REEVALUATE and impact.predicted_payload is None, (template, seed)
            assert impact.fences == ("policy_epoch",)
            checked += 1
    assert checked >= 500


def test_e2_the_answer_after_a_grant_is_a_fresh_evaluation_of_the_readable_facts(worlds):
    for template, seed, _, grants in worlds:
        for resource, after in grants:
            assert _public(after) == _public(_only_readable(after)), (template, seed, resource)


def _transition(before, after):
    if before["status"] != "exact" or after["status"] != "exact":
        return f"{before['status']}->{after['status']}"
    old, new = _rows(before), _rows(after)
    assert set(old) <= set(new), "a grant removed a row between two exact answers"
    for key, witnesses in old.items():
        assert witnesses <= new[key], "a grant removed a witness between two exact answers"
    if set(new) > set(old):
        return "exact->exact:new_row"
    if any(new[key] > witnesses for key, witnesses in old.items()):
        return "exact->exact:new_witness"
    return "exact->exact:unchanged"


def test_e3_grants_are_not_monotone_improvements(worlds):
    seen = Counter()
    for template, seed, packet_dict, grants in worlds:
        before = result(packet_dict)
        for _, after in grants:
            seen[template, _transition(before, result(after))] += 1
    for template in TEMPLATES:
        assert seen[template, "exact->exact:new_row"] >= 5, seen
        assert seen[template, "exact->insufficient_data"] >= 5, seen
        assert seen[template, "exact->unavailable"] >= 2, seen
    for template in ("service_owners", "issue_resolvers", "open_high_priority"):
        assert seen[template, "exact->exact:new_witness"] >= 5, seen


def test_e4_a_grant_never_turns_a_failure_into_an_exact_answer(worlds):
    failures = 0
    for template, seed, packet_dict, grants in worlds:
        before = result(packet_dict)["status"]
        if before == "exact":
            continue
        for _, after in grants:
            failures += 1
            now = result(after)["status"]
            if before == "unavailable":
                assert now == "unavailable", (template, seed)
            else:
                assert now in ("insufficient_data", "unavailable"), (template, seed)
    assert failures >= 100
