"""Run frozen hand-labeled issue examples through the research evaluator."""

import pytest

from issue_examples import LIST_COUNT, RESOLVERS, evaluate_example, result_shape, supplied_snapshot


def assert_count_matches_list(list_result, count_result):
    assert list_result["status"] == count_result["status"]
    if list_result["status"] != "exact":
        assert set(list_result) == set(count_result) == {"status"}
        return

    issue_ids = [row["issue_id"] for row in list_result["rows"]]
    assert issue_ids == sorted(set(issue_ids))
    assert type(count_result["visible_count"]) is int
    assert count_result["visible_count"] == len(issue_ids)
    assert count_result["evidence"] == list_result["rows"]


def _compare(fixture, case, template):
    result = evaluate_example(fixture, case, template)
    actual = result_shape(result)
    assert actual == case["expected"][template]
    if result.status == "exact":
        snapshot = supplied_snapshot(fixture, case, template)
        assert (result.snapshot_id, result.point, result.query) == (snapshot.snapshot_id, snapshot.point, snapshot.covered_query)
        assert result.authorization.policy_epoch == case["policy_epoch"]
        if snapshot.mapping is not None:
            assert result.mapping == snapshot.mapping.identity
    return actual


@pytest.mark.parametrize("case", LIST_COUNT["cases"], ids=lambda case: case["id"])
def test_list_count_cardinality_and_evidence(case):
    assert_count_matches_list(_compare(LIST_COUNT, case, "open_high_priority"),
                              _compare(LIST_COUNT, case, "count_open_high_priority"))


@pytest.mark.parametrize("case", RESOLVERS["cases"], ids=lambda case: case["id"])
def test_resolver_complete_witnesses_and_projection(case):
    _compare(RESOLVERS, case, "issue_resolvers")


@pytest.mark.parametrize("fixture", [LIST_COUNT, RESOLVERS], ids=["list-count", "resolvers"])
def test_fixture_declares_proposed_version_and_unique_cases(fixture):
    assert fixture["fixture_version"] == 1 and fixture["approval_status"] == "proposed"
    assert fixture["decision_ids"] and fixture["cases"]
    assert len({case["id"] for case in fixture["cases"]}) == len(fixture["cases"])
    for case in fixture["cases"]:
        assert case["expected"].keys() == fixture["queries"].keys()
        assert all(outcome["status"] in {"exact", "insufficient_data", "unavailable"}
                   for outcome in case["expected"].values())


def test_removing_one_alternative_witness_preserves_labeled_issue_count():
    cases = {case["id"]: case for case in LIST_COUNT["cases"]}
    before = cases["two-assertions-and-duplicate-delivery"]
    after = cases["provenance-revokes-one-of-two"]
    assert before["valid_at"] == after["valid_at"] and before["known_epoch"] == after["known_epoch"]
    assert before["policy_epoch"] != after["policy_epoch"]
    before_count = _compare(LIST_COUNT, before, "count_open_high_priority")
    after_count = _compare(LIST_COUNT, after, "count_open_high_priority")
    assert before_count["visible_count"] == after_count["visible_count"] == 1
    before_row, = before_count["evidence"]
    after_row, = after_count["evidence"]
    assert before_row["issue_id"] == after_row["issue_id"]
    assert len(before_row["witnesses"]) == 2
    assert after_row["witnesses"] == before_row["witnesses"][:1]
