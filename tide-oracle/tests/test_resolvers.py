"""issue_resolvers v1, with hand-derived expectations."""

from builders import (AUTHOR_1, AUTHOR_2, COMMIT_A, COMMIT_B, anchor, author, commit, link, ref, result, run,
                      scenario)

R = "issue_resolvers"


def chain():
    return [anchor(), link("link-a", COMMIT_A), commit("commit-a", COMMIT_A, AUTHOR_1), author("author-1", AUTHOR_1)]


def test_single_complete_derivation():
    records = chain()
    wire = run(scenario(R, records))
    assert wire["result"] == {"status": "exact", "rows": [
        {"commit_id": COMMIT_A, "author_id": AUTHOR_1, "witnesses": [[ref(r) for r in records]]}]}
    assert wire["context"]["mapping"] is None


def test_alternative_links_give_alternative_witnesses_for_one_pair():
    records = chain() + [link("link-b", COMMIT_A)]
    rows = result(scenario(R, records))["rows"]
    assert len(rows) == 1 and len(rows[0]["witnesses"]) == 2
    assert [w[1][1] for w in rows[0]["witnesses"]] == ["link-a", "link-b"]


def test_two_commits_two_pairs_ordered_by_commit_then_author():
    records = chain() + [link("link-b", COMMIT_B), commit("commit-b", COMMIT_B, AUTHOR_2), author("author-2", AUTHOR_2)]
    rows = result(scenario(R, records))["rows"]
    assert [(row["commit_id"], row["author_id"]) for row in rows] == [(COMMIT_A, AUTHOR_1), (COMMIT_B, AUTHOR_2)]


def test_denied_link_removes_only_its_witness():
    records = chain() + [link("link-b", COMMIT_A)]
    rows = result(scenario(R, records, denies=[records[1]["resource_id"]]))["rows"]
    assert [w[1][1] for w in rows[0]["witnesses"]] == ["link-b"]


def test_denied_anchor_is_indistinguishable_from_absent_issue():
    records = chain()
    denied = result(scenario(R, records, denies=[records[0]["resource_id"]]))
    absent = result(scenario(R, records[1:]))
    assert denied == absent == {"status": "exact", "rows": []}


def test_denied_commit_or_author_breaks_the_path():
    records = chain()
    for index in (2, 3):
        assert result(scenario(R, records, denies=[records[index]["source"]["resource_id"]])) == \
            {"status": "exact", "rows": []}


def test_missing_link_commit_or_author_gives_certified_empty():
    records = chain()
    for index in (1, 2, 3):
        assert result(scenario(R, records[:index] + records[index + 1:])) == {"status": "exact", "rows": []}


def test_reopen_ends_the_resolution_episode_at_its_effective_boundary():
    records = chain()
    records[1]["valid_to"] = "2026-01-10T00:00:00Z"
    assert len(result(scenario(R, records, valid_at="2026-01-09T23:59:59Z"))["rows"]) == 1
    assert result(scenario(R, records, valid_at="2026-01-10T00:00:00Z"))["rows"] == []


def test_author_from_another_tenant_cannot_fill_the_join():
    records = chain()
    records[3]["tenant"] = "t:beta"
    assert result(scenario(R, records)) == {"status": "exact", "rows": []}


def test_join_is_on_full_canonical_ids():
    records = chain()
    records[2]["fields"]["commit_id"] = "github:demo:commit:99:aaaa"  # same sha, other repository
    assert result(scenario(R, records))["rows"] == []


def test_two_authorship_assertions_for_one_commit_give_two_pairs():
    records = chain() + [commit("commit-a2", COMMIT_A, AUTHOR_2), author("author-2", AUTHOR_2)]
    rows = result(scenario(R, records))["rows"]
    assert [row["author_id"] for row in rows] == [AUTHOR_1, AUTHOR_2]


def test_unresolved_author_on_a_relevant_commit_is_insufficient():
    records = chain() + [link("link-b", COMMIT_B), commit("commit-b", COMMIT_B, None)]
    assert result(scenario(R, records)) == {"status": "insufficient_data"}


def test_unresolved_author_on_an_unlinked_commit_is_irrelevant():
    records = chain() + [commit("commit-b", COMMIT_B, None)]
    assert len(result(scenario(R, records))["rows"]) == 1


def test_observed_atom_in_a_complete_derivation_is_insufficient():
    records = chain()
    records[2]["time_basis"] = "observed"
    assert result(scenario(R, records)) == {"status": "insufficient_data"}


def test_observed_atom_outside_any_derivation_is_irrelevant():
    records = chain() + [link("link-b", COMMIT_B, time_basis="observed")]
    assert len(result(scenario(R, records))["rows"]) == 1


def test_fact_id_reused_across_relations_is_unavailable():
    records = chain()
    records[3]["fact_id"] = "commit-a"
    records[3]["source"]["source_id"] = "src:other"
    assert result(scenario(R, records)) == {"status": "unavailable"}


def test_integrity_failure_without_a_visible_anchor_cannot_affect_the_answer():
    # P-15: with no visible anchor no derivation exists, so an uncommitted link is irrelevant.
    records = chain() + [link("link-late", COMMIT_A, tx_from=9)]
    assert result(scenario(R, records, denies=[records[0]["resource_id"]])) == {"status": "exact", "rows": []}
    assert result(scenario(R, records)) == {"status": "unavailable"}


def test_uncertified_join_coverage_is_insufficient_even_with_no_anchor():
    assert result(scenario(R, chain()[1:], complete=False)) == {"status": "insufficient_data"}


def test_precedence_unavailable_dominates_unresolved_author():
    # P-17: B0 returns insufficient_data here because it checks authors before author visibility.
    records = chain() + [link("link-b", COMMIT_B), commit("commit-b", COMMIT_B, None),
                         author("author-dup", AUTHOR_1, version="2")]
    records[3]["fact_id"] = "author-dup"
    assert result(scenario(R, records)) == {"status": "unavailable"}
