"""Fresh reference evaluation over a complete, fixed TIDE snapshot."""

from collections import defaultdict
from dataclasses import dataclass
from typing import ClassVar, Literal

from .issue_evaluator import IssueResult, evaluate_issue
from .issue_model import IssueQuery
from .issue_snapshot import IssueSnapshot, MappingIdentity
from .model import (
    AuthorizationContext,
    EvaluationFailure,
    FactWitness as OwnershipWitness,
    ServiceOwnersQuery,
    Snapshot,
    SnapshotPoint,
    TimeBasis,
)
from .visibility import ReadPolicy, ReadUnavailable, visible_versions


@dataclass(frozen=True, slots=True)
class OwnerRow:
    owner_id: str
    witnesses: tuple[OwnershipWitness, ...]


@dataclass(frozen=True, slots=True)
class ExactResult:
    query: ServiceOwnersQuery
    point: SnapshotPoint
    authorization: AuthorizationContext
    rows: tuple[OwnerRow, ...]
    snapshot_id: str

    status: ClassVar[Literal["exact"]] = "exact"


def evaluate(
    query: ServiceOwnersQuery | IssueQuery,
    snapshot: Snapshot | IssueSnapshot,
    authorization: AuthorizationContext,
    can_read: ReadPolicy,
    *,
    requested_point: SnapshotPoint,
    requested_mapping: MappingIdentity | None = None,
    requested_snapshot_id: str | None = None,
) -> ExactResult | IssueResult:
    """Evaluate a bound template against the matching certified input."""
    if requested_snapshot_id is not None and snapshot.snapshot_id != requested_snapshot_id:
        return EvaluationFailure("unavailable")
    if not isinstance(query, ServiceOwnersQuery):
        if not isinstance(snapshot, IssueSnapshot):
            return EvaluationFailure("insufficient_data")
        return evaluate_issue(query, snapshot, authorization, can_read,
                              requested_point=requested_point, requested_mapping=requested_mapping)
    if not isinstance(snapshot, Snapshot):
        return EvaluationFailure("insufficient_data")
    tenant = authorization.principal.tenant
    if not snapshot.complete or snapshot.tenant != tenant or snapshot.covered_query != query:
        return EvaluationFailure("insufficient_data")
    if snapshot.point != requested_point or requested_point.known_epoch > snapshot.committed_epoch:
        return EvaluationFailure("unavailable")

    candidates = (fact for fact in snapshot.facts if fact.fields.service_id == query.service_id)
    try:
        facts = visible_versions(candidates, requested_point, snapshot.committed_epoch, authorization, can_read)
    except ReadUnavailable:
        return EvaluationFailure("unavailable")
    by_owner: dict[str, list[OwnershipWitness]] = defaultdict(list)
    for fact in facts:
        if fact.time_basis is TimeBasis.OBSERVED:
            return EvaluationFailure("insufficient_data")
        by_owner[fact.fields.owner_id].append(fact.witness())

    rows = tuple(
        OwnerRow(owner_id, tuple(sorted(witnesses, key=lambda witness: witness.fact)))
        for owner_id, witnesses in sorted(by_owner.items())
    )
    return ExactResult(query, requested_point, authorization, rows, snapshot.snapshot_id)
