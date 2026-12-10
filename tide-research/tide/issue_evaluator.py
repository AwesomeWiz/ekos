"""Deterministic reference evaluation of authorized issue evidence."""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from typing import ClassVar, Literal, TypeVar

from .issue_model import (
    Author, CommitWithAuthor, CountOpenHighPriorityQuery, EntityId, Issue, IssueFactVersion,
    IssuePriority, IssueQuery, IssueRelation, IssueResolversQuery, IssueStatus, IssueValue,
    MembershipQuery, RecordKind, Resolves, ValueState,
)
from .issue_snapshot import IssueSnapshot, MappingIdentity, WorkflowMapping
from .model import AuthorizationContext, EvaluationFailure, FactWitness, SnapshotPoint, TimeBasis
from .visibility import ReadPolicy, ReadUnavailable, visible_versions


@dataclass(frozen=True, slots=True)
class IssueRow:
    issue_id: EntityId
    witnesses: tuple[FactWitness, ...]


@dataclass(frozen=True, slots=True)
class IssueResultContext:
    query: IssueQuery
    point: SnapshotPoint
    authorization: AuthorizationContext
    snapshot_id: str
    status: ClassVar[Literal["exact"]] = "exact"


@dataclass(frozen=True, slots=True)
class IssueListResult(IssueResultContext):
    mapping: MappingIdentity
    rows: tuple[IssueRow, ...]


@dataclass(frozen=True, slots=True)
class IssueCountResult(IssueResultContext):
    mapping: MappingIdentity
    visible_count: int
    evidence: tuple[IssueRow, ...]


ResolverWitness = tuple[FactWitness, FactWitness, FactWitness, FactWitness]


@dataclass(frozen=True, slots=True)
class ResolverRow:
    commit_id: EntityId
    author_id: EntityId
    witnesses: tuple[ResolverWitness, ...]


@dataclass(frozen=True, slots=True)
class IssueResolverResult(IssueResultContext):
    rows: tuple[ResolverRow, ...]


IssueResult = IssueListResult | IssueCountResult | IssueResolverResult | EvaluationFailure
_MEMBERSHIP_RELATIONS = frozenset({IssueRelation.ISSUE})
_RESOLVER_RELATIONS = frozenset(IssueRelation)
_OPEN = frozenset({IssueStatus.OPEN})
_HIGH = frozenset({IssuePriority.HIGH, IssuePriority.CRITICAL})


def evaluate_issue(
    query: IssueQuery, snapshot: IssueSnapshot, authorization: AuthorizationContext,
    can_read: ReadPolicy, *, requested_point: SnapshotPoint, requested_mapping: MappingIdentity | None,
) -> IssueResult:
    tenant = authorization.principal.tenant
    required_relations = _RESOLVER_RELATIONS if isinstance(query, IssueResolversQuery) else _MEMBERSHIP_RELATIONS
    if (snapshot.tenant != tenant or snapshot.covered_query != query
            or not required_relations.issubset(snapshot.covered_relations)):
        return EvaluationFailure("insufficient_data")
    if snapshot.point != requested_point or requested_point.known_epoch > snapshot.committed_epoch:
        return EvaluationFailure("unavailable")

    context = (query, requested_point, authorization, snapshot.snapshot_id)
    try:
        if isinstance(query, IssueResolversQuery):
            rows = _resolve(query.issue_for(tenant), snapshot, authorization, can_read)
            return rows if isinstance(rows, EvaluationFailure) else IssueResolverResult(*context, rows)

        scope = query.scope_for(tenant)
        mapping = snapshot.mapping
        if requested_mapping is None or mapping is None:
            return EvaluationFailure("insufficient_data")
        if mapping.scope != scope or mapping.identity != requested_mapping:
            return EvaluationFailure("unavailable")
        if mapping.tx_from > snapshot.committed_epoch or (
            mapping.tx_to is not None and mapping.tx_to > snapshot.committed_epoch
        ):
            return EvaluationFailure("unavailable")
        if not mapping.active_at(requested_point):
            return EvaluationFailure("insufficient_data")
        rows = _membership(scope, snapshot, mapping, authorization, can_read)
        if isinstance(rows, EvaluationFailure):
            return rows
        if isinstance(query, CountOpenHighPriorityQuery):
            return IssueCountResult(*context, mapping.identity, len(rows), rows)
        return IssueListResult(*context, mapping.identity, rows)
    except ReadUnavailable:
        return EvaluationFailure("unavailable")


Value = TypeVar("Value", IssueStatus, IssuePriority)


def _matches(value: IssueValue[Value], mapping: Mapping[str, Value], allowed: frozenset[Value]) -> bool | None:
    if value.state is not ValueState.KNOWN:
        return None
    canonical = mapping.get(value.raw)
    return canonical in allowed if canonical is not None and canonical is value.value else None


def _membership(
    scope: EntityId, snapshot: IssueSnapshot, mapping: WorkflowMapping, authorization: AuthorizationContext,
    can_read: ReadPolicy,
) -> tuple[IssueRow, ...] | EvaluationFailure:
    candidates = (
        fact for fact in snapshot.facts
        if isinstance(fact.fields, Issue) and fact.fields.record_kind is RecordKind.ISSUE
        and fact.fields.issue_id.source == scope.source
        and (fact.fields.project_id in (None, scope) or fact.time_basis is TimeBasis.OBSERVED)
    )
    facts = visible_versions(candidates, snapshot.point, snapshot.committed_epoch, authorization, can_read)
    by_issue: dict[EntityId, list[FactWitness]] = defaultdict(list)
    excluded: set[EntityId] = set()
    for fact in facts:
        issue = fact.fields
        decision = _issue_membership(issue, fact.time_basis, mapping)
        if decision is None:
            return EvaluationFailure("insufficient_data")
        if decision:
            by_issue[issue.issue_id].append(fact.witness())
        else:
            excluded.add(issue.issue_id)

    if excluded.intersection(by_issue):
        return EvaluationFailure("insufficient_data")
    return tuple(
        IssueRow(identity, tuple(sorted(witnesses, key=lambda witness: witness.fact)))
        for identity, witnesses in sorted(by_issue.items(), key=lambda entry: entry[0].token)
    )


def _issue_membership(issue: Issue, basis: TimeBasis, mapping: WorkflowMapping) -> bool | None:
    if basis is TimeBasis.OBSERVED or issue.mapping_revision != mapping.revision:
        return None
    status = _matches(issue.status, mapping.status, _OPEN)
    priority = _matches(issue.priority, mapping.priority, _HIGH)
    if status is False or priority is False:
        return False
    return True if status is True and priority is True and issue.project_id == mapping.scope else None


def _resolve(
    issue_id: EntityId, snapshot: IssueSnapshot, authorization: AuthorizationContext, can_read: ReadPolicy,
) -> tuple[ResolverRow, ...] | EvaluationFailure:
    roots, links, commit_facts, author_facts = [], [], [], []
    for fact in snapshot.facts:
        if fact.key.tenant != issue_id.tenant:
            continue
        fields = fact.fields
        if isinstance(fields, Issue) and fields.issue_id == issue_id:
            roots.append(fact)
        elif isinstance(fields, Resolves) and fields.issue_id == issue_id:
            links.append(fact)
        elif isinstance(fields, CommitWithAuthor):
            commit_facts.append(fact)
        elif isinstance(fields, Author):
            author_facts.append(fact)

    visible_roots = visible_versions(roots, snapshot.point, snapshot.committed_epoch, authorization, can_read)
    if not visible_roots:
        return ()
    visible_links = visible_versions(links, snapshot.point, snapshot.committed_epoch, authorization, can_read)
    linked_commits = {link.fields.commit_id for link in visible_links}
    commits = visible_versions((fact for fact in commit_facts if fact.fields.commit_id in linked_commits),
                               snapshot.point, snapshot.committed_epoch, authorization, can_read)
    by_commit = defaultdict(list)
    for commit in commits:
        if commit.fields.author_id is None:
            return EvaluationFailure("insufficient_data")
        by_commit[commit.fields.commit_id].append(commit)

    author_ids = {commit.fields.author_id for commit in commits}
    authors = visible_versions((fact for fact in author_facts if fact.fields.author_id in author_ids),
                               snapshot.point, snapshot.committed_epoch, authorization, can_read)
    seen_ids: set[str] = set()
    for relation in (visible_roots, visible_links, commits, authors):
        fact_ids = {fact.key.fact_id for fact in relation}
        if seen_ids.intersection(fact_ids):
            return EvaluationFailure("unavailable")
        seen_ids.update(fact_ids)
    by_author = defaultdict(list)
    for author in authors:
        by_author[author.fields.author_id].append(author)

    grouped: dict[tuple[EntityId, EntityId], list[ResolverWitness]] = defaultdict(list)
    for link in visible_links:
        commit_id = link.fields.commit_id
        for commit in by_commit.get(commit_id, ()):
            author_id = commit.fields.author_id
            for author in by_author.get(author_id, ()):
                for root in visible_roots:
                    path = (root, link, commit, author)
                    if any(fact.time_basis is TimeBasis.OBSERVED for fact in path):
                        return EvaluationFailure("insufficient_data")
                    grouped[commit_id, author_id].append(
                        (root.witness(), link.witness(), commit.witness(), author.witness())
                    )
    return tuple(
        ResolverRow(commit, author, tuple(sorted(witnesses, key=lambda path: tuple(atom.fact for atom in path))))
        for (commit, author), witnesses in sorted(grouped.items(), key=lambda entry: tuple(key.token for key in entry[0]))
    )
