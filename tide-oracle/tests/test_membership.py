"""open_high_priority and count_open_high_priority v1, with hand-derived expectations."""

import pytest

from builders import JIRA_MAPPING, issue, ref, result, run, scenario

LIST, COUNT = "open_high_priority", "count_open_high_priority"
DIGEST_KEYS = {"revision", "digest"}


def both(records, **kwargs):
    return result(scenario(LIST, records, **kwargs)), result(scenario(COUNT, records, **kwargs))


def test_single_member_list_and_count_share_evidence_and_context():
    record = issue("i1")
    listed, counted = run(scenario(LIST, [record])), run(scenario(COUNT, [record]))
    row = {"issue_id": "jira:demo:issue:1", "witnesses": [[ref(record)]]}
    assert listed["result"] == {"status": "exact", "rows": [row]}
    assert counted["result"] == {"status": "exact", "visible_count": 1, "evidence": [row]}
    assert listed["context"] == counted["context"] and set(listed["context"]["mapping"]) == DIGEST_KEYS
    assert listed["context"]["mapping"]["revision"] == "rev@1"


def test_certified_empty_scope_gives_zero_not_insufficient():
    assert both([]) == ({"status": "exact", "rows": []}, {"status": "exact", "visible_count": 0, "evidence": []})


@pytest.mark.parametrize("status,priority", [(("9", "CLOSED"), ("100", "HIGH")), (("1", "OPEN"), ("300", "LOW"))])
def test_definite_non_match_is_excluded(status, priority):
    assert both([issue("i1", status=status, priority=priority)])[1] == {"status": "exact", "visible_count": 0, "evidence": []}


def test_critical_priority_qualifies():
    assert both([issue("i1", priority=("150", "CRITICAL"))])[1]["visible_count"] == 1


def test_known_non_match_makes_a_missing_field_irrelevant():
    record = issue("i1", status=("9", "CLOSED"), priority=None)
    assert both([record])[0] == {"status": "exact", "rows": []}


@pytest.mark.parametrize("kwargs", [
    {"priority": None},                                  # missing priority on an open issue
    {"status": None},                                    # missing status on a high issue
    {"priority": ("999", "HIGH")},                       # raw token absent from the pinned mapping
    {"priority": ("300", "HIGH")},                       # mapping disagrees with the asserted value
    {"revision": "rev@0"},                               # asserted under another mapping revision
    {"project": None},                                   # project membership unknown
])
def test_undecidable_visible_candidate_withholds_exactness(kwargs):
    assert both([issue("i1", **kwargs)]) == ({"status": "insufficient_data"}, {"status": "insufficient_data"})


def test_unknown_value_state_is_undecidable():
    record = issue("i1")
    record["fields"]["priority"] = {"state": "unknown", "raw": "100"}
    assert both([record])[0] == {"status": "insufficient_data"}


def test_hidden_undecidable_candidate_cannot_affect_the_result():
    seen, hidden = issue("i1"), issue("i2", issue="jira:demo:issue:2", priority=None, resource_id="acl:x")
    listed, counted = both([seen, hidden], denies=["acl:x"])
    assert counted == {"status": "exact", "visible_count": 1, "evidence": listed["rows"]}


def test_agreeing_assertions_keep_both_witnesses():
    a, b = issue("i1"), issue("i1-mirror")
    assert both([a, b])[0]["rows"] == [{"issue_id": "jira:demo:issue:1", "witnesses": [[ref(a)], [ref(b)]]}]


def test_visible_disagreement_is_not_suppressed():
    member, closed = issue("i1"), issue("i1-counter", status=("9", "CLOSED"))
    assert both([member, closed]) == ({"status": "insufficient_data"}, {"status": "insufficient_data"})


def test_hidden_disagreement_is_not_revealed():
    member, closed = issue("i1"), issue("i1-counter", status=("9", "CLOSED"), resource_id="acl:x")
    assert both([member, closed], denies=["acl:x"])[1]["visible_count"] == 1


def test_cross_project_assertion_about_a_visible_issue_is_a_disagreement():
    # P-14 (documented research reading, flagged for the team): grouping by issue id happens
    # before the project filter, so an independent visible assertion that places the same
    # issue in another project contradicts membership.
    member = issue("i1")
    elsewhere = issue("i1-other", project="jira:demo:project:200")
    assert both([member, elsewhere])[0] == {"status": "insufficient_data"}


def test_cross_project_assertion_about_an_issue_not_in_scope_is_irrelevant():
    member = issue("i1")
    other = issue("i9", issue="jira:demo:issue:9", project="jira:demo:project:200", priority=None)
    assert both([member, other])[1]["visible_count"] == 1


def test_moved_issue_follows_its_versions():
    before = issue("i1", version="1", tx_from=1, tx_to=4)
    after = issue("i1", version="2", tx_from=4, project="jira:demo:project:200")
    assert both([before, after], known_epoch=3)[1]["visible_count"] == 1
    assert both([before, after], known_epoch=4)[1]["visible_count"] == 0


def test_pull_requests_and_other_instances_are_never_members():
    pr = issue("pr", issue="jira:demo:pull_request:5")
    pr["fields"]["record_kind"] = "PULL_REQUEST"
    foreign = issue("x", issue="jira:other:issue:1", project=None, priority=None)
    assert both([pr, foreign])[1] == {"status": "exact", "visible_count": 0, "evidence": []}


def test_observed_assertion_is_undecidable():
    assert both([issue("i1"), issue("i2", issue="jira:demo:issue:2", time_basis="observed")])[0] == \
        {"status": "insufficient_data"}


def test_observed_assertion_with_another_project_is_still_undecidable():
    observed = issue("i2", issue="jira:demo:issue:2", project="jira:demo:project:200", time_basis="observed")
    assert both([observed])[0] == {"status": "insufficient_data"}


def test_mapping_rules():
    record = issue("i1")
    assert both([record], mapping=None) == ({"status": "insufficient_data"}, {"status": "insufficient_data"})
    wrong_scope = {**JIRA_MAPPING, "scope": "jira:demo:project:200"}
    assert both([record], mapping=wrong_scope) == ({"status": "unavailable"}, {"status": "unavailable"})


def test_github_repository_scope_uses_its_own_mapping():
    scope = "github:demo:repository:41"
    mapping = {"scope": scope, "revision": "gh@1", "status": {"open": "OPEN"}, "priority": {"label-42": "HIGH"}}
    record = issue("g1", issue="github:demo:issue:7", project=scope, status=("open", "OPEN"),
                   priority=("label-42", "HIGH"), revision="gh@1")
    packet = scenario(COUNT, [record], mapping=mapping,
                      query={"template": COUNT, "template_version": 1, "params": {"project_id": scope}})
    assert result(packet)["visible_count"] == 1


def test_uncertified_enumeration_is_insufficient():
    assert both([issue("i1")], complete=False) == ({"status": "insufficient_data"}, {"status": "insufficient_data"})


def test_overlapping_effective_versions_are_unavailable():
    assert both([issue("i1", version="1"), issue("i1", version="bad")])[0] == {"status": "unavailable"}
