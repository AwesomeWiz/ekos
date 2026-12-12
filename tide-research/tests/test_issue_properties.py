from dataclasses import replace
from datetime import datetime, timezone
from itertools import product
from random import Random

import pytest

from issue_examples import LIST_COUNT, RESOLVERS, read_policy, result_shape, supplied_snapshot
from tide.evaluator import EvaluationFailure, evaluate
from tide.issue_model import (
    Author, CommitWithAuthor, EntityId, Issue, IssuePriority, IssueRelation, IssueStatus, IssueValue,
    ResolutionAttribution, Resolves, ValueState,
)
from tide.model import AuthorizationContext, Principal, SnapshotPoint, SourceReference, TimeBasis
from tide.templates import QueryBindingError, bind_query


LIST = "open_high_priority"
COUNT = "count_open_high_priority"
RESOLVE = "issue_resolvers"


def example(fixture, case_id, template):
    case = next(case for case in fixture["cases"] if case["id"] == case_id)
    snapshot = supplied_snapshot(fixture, case, template)
    context = AuthorizationContext(Principal(fixture["tenant"], fixture["principal_id"]), case["policy_epoch"])
    return snapshot, context, lambda *args: read_policy(fixture, *args)


def run(snapshot, context, policy, **kwargs):
    return evaluate(snapshot.covered_query, snapshot, context, policy, **{
        "requested_point": snapshot.point,
        "requested_mapping": snapshot.mapping.identity if snapshot.mapping else None,
        **kwargs,
    })


@pytest.mark.parametrize("template,fixture", [(LIST, LIST_COUNT), (COUNT, LIST_COUNT), (RESOLVE, RESOLVERS)])
def test_typed_binding_round_trip_and_rejects_aliases(template, fixture):
    payload = fixture["queries"][template]
    assert bind_query(payload).to_payload() == payload
    parameter, = payload["params"]
    for bad in ("TEAM-42", "github:demo:repository:", "github:demo:account:1", True):
        with pytest.raises(QueryBindingError) as error:
            bind_query({**payload, "params": {parameter: bad}})
        assert error.value.code == "invalid_query"


@pytest.mark.parametrize("template", [LIST, COUNT])
def test_unreadable_unknown_and_conflicting_facts_have_no_observable_effect(template):
    snapshot, context, policy = example(LIST_COUNT, "half-open-reopen-boundary", template)
    baseline = run(snapshot, context, policy)
    active = next(fact for fact in snapshot.facts if (fact.key.fact_id, fact.key.version) == ("j42", "5"))
    hidden_source = SourceReference("source:private", "1", "private:metadata")
    unknowns = [replace(active, source=hidden_source, key=replace(active.key, fact_id=state.value),
                        fields=replace(active.fields, status=IssueValue(state, "987")))
                for state in (ValueState.UNKNOWN, ValueState.UNMAPPED)]
    conflicts = (
        replace(active, source=hidden_source, fields=replace(active.fields, status=IssueValue(
            ValueState.KNOWN, "9", IssueStatus.CLOSED))),
        replace(active, source=hidden_source, key=replace(active.key, version="hidden-overlap")),
        replace(active, source=hidden_source, key=replace(active.key, version="hidden-uncommitted"), tx_from=9),
    )
    for extra in (*unknowns, *conflicts):
        assert run(replace(snapshot, facts=(extra, *snapshot.facts)), context, policy) == baseline
        assert run(replace(snapshot, facts=(*snapshot.facts, extra)), context, policy) == baseline


@pytest.mark.parametrize("template,fixture,case_id", [
    (LIST, LIST_COUNT, "two-assertions-and-duplicate-delivery"),
    (COUNT, LIST_COUNT, "two-assertions-and-duplicate-delivery"),
    (RESOLVE, RESOLVERS, "two-resolving-commits-and-alternative-proofs"),
])
def test_input_permutations_and_identical_deliveries_preserve_logical_results(template, fixture, case_id):
    snapshot, context, policy = example(fixture, case_id, template)
    expected = run(snapshot, context, policy)
    assert expected.status == "exact"
    rng = Random(17203)
    for _ in range(12):
        shuffled = list(snapshot.facts) + rng.sample(snapshot.facts, 3)
        rng.shuffle(shuffled)
        assert run(replace(snapshot, facts=tuple(shuffled)), context, policy) == expected


def test_policy_outage_is_distinct_from_inaccessible_fact():
    snapshot, context, policy = example(LIST_COUNT, "half-open-reopen-boundary", LIST)
    original = next(fact for fact in snapshot.facts if fact.key.version == "5")
    hidden = replace(original, key=replace(original.key, fact_id="hidden"), resource_id="policy:outage",
                     source=SourceReference("other:issue", "1", "policy:deny"))
    mixed = replace(snapshot, facts=(*snapshot.facts, hidden))

    def decision(auth, resource):
        if resource == "policy:outage":
            raise RuntimeError("policy view unavailable")
        return policy(auth, resource)

    assert run(mixed, context, decision) == run(snapshot, context, policy)
    assert run(mixed, context, lambda auth, resource: resource == "policy:deny" or decision(auth, resource)) == (
        EvaluationFailure("unavailable")
    )


def test_mapping_pin_binds_scope_intervals_and_content():
    snapshot, context, policy = example(LIST_COUNT, "half-open-reopen-boundary", LIST)
    original = snapshot.mapping
    baseline = run(snapshot, context, policy)
    assert baseline.status == "exact" and baseline.mapping == original.identity
    same = replace(original, status=dict(reversed(tuple(original.status.items()))))
    assert same.identity == original.identity
    assert run(replace(snapshot, mapping=same), context, policy) == baseline
    with pytest.raises(TypeError):
        original.priority["100"] = IssuePriority.LOW

    changed = replace(original, priority={**original.priority, "100": IssuePriority.LOW})
    assert changed.identity != original.identity
    assert run(replace(snapshot, mapping=changed), context, policy, requested_mapping=original.identity) == (
        EvaluationFailure("unavailable")
    )
    inactive = replace(original, valid_to=snapshot.point.valid_at)
    assert run(replace(snapshot, mapping=inactive), context, policy) == EvaluationFailure("insufficient_data")
    assert run(snapshot, context, policy, requested_mapping=None) == EvaluationFailure("insufficient_data")
    assert run(snapshot, context, policy, requested_snapshot_id="wrong-ledger") == EvaluationFailure("unavailable")
    assert run(snapshot, context, policy, requested_snapshot_id=snapshot.snapshot_id) == baseline

    revision = replace(changed, revision="synthetic:jira-demo@2")
    assert run(replace(snapshot, mapping=revision), context, policy) == EvaluationFailure("insufficient_data")
    reclassified = tuple(
        replace(fact, fields=replace(fact.fields, priority=IssueValue(ValueState.KNOWN, "100", IssuePriority.LOW),
                                     mapping_revision=revision.revision))
        if fact.key.fact_id == "j42" and fact.fields.priority.raw == "100" else fact
        for fact in snapshot.facts
    )
    changed_result = run(replace(snapshot, mapping=revision, facts=reclassified), context, policy)
    assert changed_result.status == "exact" and changed_result.rows == ()


def test_display_status_token_does_not_replace_a_configured_mapping():
    snapshot, context, policy = example(LIST_COUNT, "half-open-reopen-boundary", LIST)
    current = next(fact for fact in snapshot.facts if fact.key.version == "5")
    alias = replace(current, fields=replace(current.fields, status=IssueValue(ValueState.KNOWN, "Open", IssueStatus.OPEN)))
    modified = replace(snapshot, facts=tuple(alias if fact is current else fact for fact in snapshot.facts))
    assert run(modified, context, policy) == EvaluationFailure("insufficient_data")


def test_resolver_ignores_wrong_installation_with_same_native_commit_and_author_ids():
    snapshot, context, policy = example(RESOLVERS, "author-joins-at-its-effective-boundary", RESOLVE)
    baseline = run(snapshot, context, policy)
    assert baseline.status == "exact" and len(baseline.rows) == 1
    row = baseline.rows[0]
    alternative = replace(row.author_id, source=replace(row.author_id.source, instance_id="other"))
    other_commit = replace(row.commit_id, source=alternative.source)
    modified = tuple(
        replace(fact, fields=Author(alternative))
        if isinstance(fact.fields, Author) and fact.fields.author_id == row.author_id else fact
        for fact in snapshot.facts
    )
    assert run(replace(snapshot, facts=modified), context, policy).rows == ()
    changed_commits = tuple(
        replace(fact, fields=CommitWithAuthor(other_commit, alternative))
        if isinstance(fact.fields, CommitWithAuthor) and fact.fields.commit_id == row.commit_id else fact
        for fact in modified
    )
    assert run(replace(snapshot, facts=changed_commits), context, policy).rows == ()


def test_foreign_tenant_evidence_cannot_complete_join_even_if_policy_would_allow_it():
    snapshot, context, _ = example(RESOLVERS, "same-author-id-in-other-tenant-cannot-fill-join", RESOLVE)
    assert result_shape(run(snapshot, context, lambda *_: True)) == {"status": "exact", "rows": []}


def test_issue_scope_excludes_same_native_ids_from_other_tenants_and_installations():
    snapshot, context, _ = example(LIST_COUNT, "half-open-close-boundary", LIST)
    closed = next(fact for fact in snapshot.facts if (fact.key.fact_id, fact.key.version) == ("j42", "3"))
    foreign = next(fact for fact in snapshot.facts if fact.key.tenant != snapshot.tenant)
    other_source = replace(closed.fields.issue_id.source, instance_id="different")
    other = replace(closed, resource_id="other:installation", fields=replace(
        closed.fields, issue_id=replace(closed.fields.issue_id, source=other_source),
        project_id=replace(closed.fields.project_id, source=other_source),
        status=IssueValue(ValueState.KNOWN, "1", IssueStatus.OPEN),
    ))

    def allow_only_local_lookups(_, resource):
        assert resource not in (foreign.resource_id, other.resource_id)
        return True

    assert result_shape(run(replace(snapshot, facts=(closed, foreign, other)), context, allow_only_local_lookups)) == (
        {"status": "exact", "rows": []}
    )


def test_incomplete_join_coverage_and_unresolved_author_differ_from_certified_absence():
    snapshot, context, policy = example(RESOLVERS, "author-joins-at-its-effective-boundary", RESOLVE)
    assert run(replace(snapshot, covered_relations=snapshot.covered_relations - {IssueRelation.AUTHOR}),
               context, policy) == EvaluationFailure("insufficient_data")
    unknown = tuple(replace(fact, fields=replace(fact.fields, author_id=None))
                    if fact.key.fact_id == "commit-c" else fact for fact in snapshot.facts)
    changed = replace(snapshot, facts=unknown)
    assert run(changed, context, policy) == EvaluationFailure("insufficient_data")
    missing = replace(snapshot, facts=tuple(fact for fact in snapshot.facts if fact.key.fact_id != "author-c"))
    assert result_shape(run(missing, context, policy)) == {"status": "exact", "rows": []}
    assert result_shape(run(changed, context, lambda ctx, res: not res.endswith(":fact:commit-c") and policy(ctx, res))) == (
        {"status": "exact", "rows": []}
    )


def test_resolver_release_requires_every_supporting_provenance_reference():
    snapshot, context, policy = example(RESOLVERS, "author-joins-at-its-effective-boundary", RESOLVE)
    support = SourceReference("source:primary-authorship", "verified-1", "acl:authorship")
    modified = tuple(replace(fact, additional_sources=(support,)) if fact.key.fact_id == "commit-c" else fact
                     for fact in snapshot.facts)
    changed = replace(snapshot, facts=modified)
    assert run(changed, context, policy).rows == ()
    result = run(changed, context, lambda ctx, res: res == support.resource_id or policy(ctx, res))
    witness, = result.rows[0].witnesses
    assert witness[2].additional_sources == (support,)


def test_resolver_retains_cartesian_set_of_independent_witnesses():
    snapshot, context, _ = example(RESOLVERS, "author-joins-at-its-effective-boundary", RESOLVE)
    facts = tuple(fact for fact in snapshot.facts if fact.key.tenant == snapshot.tenant
                  and fact.key.fact_id in {"root-b", "link-other", "commit-c", "author-c"})
    alternatives = tuple(replace(fact, key=replace(fact.key, fact_id=fact.key.fact_id + "-alt"),
                                 source=replace(fact.source, source_id=fact.source.source_id + "-alt")) for fact in facts)
    result = run(replace(snapshot, facts=facts + alternatives), context, lambda *_: True)
    row, = result.rows
    expected = {tuple(fact.key for fact in path) for path in product(*zip(facts, alternatives))}
    assert [tuple(atom.fact for atom in path) for path in row.witnesses] == sorted(expected)
    assert len(expected) == 16


def test_reclosure_is_a_new_episode_and_late_knowledge_preserves_the_old_point():
    snapshot, context, _ = example(RESOLVERS, "reopen-invalidates-at-effective-boundary", RESOLVE)
    issue_id = snapshot.covered_query.issue_for(snapshot.tenant)
    old_link = next(fact for fact in snapshot.facts if fact.key.fact_id == "link-a" and fact.key.version == "2")
    effective_time = datetime(2026, 1, 22, tzinfo=timezone.utc)
    reclosure = replace(old_link, key=replace(old_link.key, fact_id="link-after-reopen", version="1"),
                        valid_from=effective_time, valid_to=None, tx_from=7,
                        source=SourceReference("source:verified-reclosure", "1", "source:verified-reclosure"))
    assert reclosure.fields.issue_id == issue_id
    earlier = replace(snapshot, point=SnapshotPoint(effective_time, 6))
    later_store = replace(earlier, committed_epoch=7, facts=(*earlier.facts, reclosure))
    assert run(earlier, context, lambda *_: True).rows == run(later_store, context, lambda *_: True).rows == ()
    result = run(replace(later_store, point=SnapshotPoint(effective_time, 7)), context, lambda *_: True)
    row, = result.rows
    witness, = row.witnesses
    assert witness[1].fact == reclosure.key and witness[1].source == reclosure.source


def test_observed_status_cannot_backfill_effective_history():
    snapshot, context, policy = example(LIST_COUNT, "half-open-reopen-boundary", LIST)
    current = next(fact for fact in snapshot.facts if fact.key.version == "5")
    observed_at = datetime(2026, 1, 21, tzinfo=timezone.utc)
    observed = replace(current, time_basis=TimeBasis.OBSERVED, valid_from=observed_at)
    modified = replace(snapshot, facts=tuple(observed if fact is current else fact for fact in snapshot.facts))
    assert run(modified, context, policy) == EvaluationFailure("insufficient_data")


def test_unverified_links_and_cross_tenant_links_cannot_enter_the_typed_relation():
    issue = EntityId.parse("tenant-a", "github:demo:issue:3")
    commit = EntityId.parse("tenant-a", "github:demo:commit:41:aaaa")
    for text in ("referenced", "associated", "manual_closure", "unattributed_pr_closure"):
        with pytest.raises(ValueError):
            Resolves(issue, commit, text)
    with pytest.raises(ValueError):
        Resolves(issue, replace(commit, tenant="tenant-b"), ResolutionAttribution.ATTESTED_COMMIT_RESOLUTION)
    with pytest.raises(ValueError):
        Resolves(issue, replace(commit, source=replace(commit.source, instance_id="other")),
                 ResolutionAttribution.GITHUB_CLOSED_COMMIT)
