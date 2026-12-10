"""Pinned mapping manifests and certified issue snapshot inputs."""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from types import MappingProxyType
from typing import Protocol

from .issue_model import (
    Author, CommitWithAuthor, CountOpenHighPriorityQuery, EntityId, EntityKind, Issue,
    IssueFactVersion, IssuePriority, IssueQuery, IssueRelation, IssueResolversQuery, IssueStatus,
    OpenHighPriorityQuery, Resolves,
)
from .model import SnapshotPoint, _epoch, _utc, validate_identifier


@dataclass(frozen=True, slots=True)
class MappingIdentity:
    revision: str
    digest: str


@dataclass(frozen=True, slots=True)
class WorkflowMapping:
    scope: EntityId
    revision: str
    status: Mapping[str, IssueStatus]
    priority: Mapping[str, IssuePriority]
    valid_from: datetime | None = None
    valid_to: datetime | None = None
    tx_from: int = 0
    tx_to: int | None = None
    identity: MappingIdentity = field(init=False)

    def __post_init__(self) -> None:
        if not isinstance(self.scope, EntityId) or self.scope.kind not in (EntityKind.PROJECT, EntityKind.REPOSITORY):
            raise ValueError("A workflow mapping requires a canonical project or repository scope.")
        validate_identifier(self.revision)
        for name, enum in (("status", IssueStatus), ("priority", IssuePriority)):
            entries = dict(getattr(self, name))
            for token, value in entries.items():
                validate_identifier(token)
                if not isinstance(value, enum):
                    raise ValueError("Mapping entries require values from their canonical enum.")
            object.__setattr__(self, name, MappingProxyType(entries))
        for name in ("valid_from", "valid_to"):
            instant = getattr(self, name)
            if instant is not None:
                object.__setattr__(self, name, _utc(instant))
        if self.valid_from is not None and self.valid_to is not None and self.valid_from >= self.valid_to:
            raise ValueError("Mapping valid-time interval must have positive width.")
        _epoch(self.tx_from)
        if self.tx_to is not None:
            _epoch(self.tx_to)
            if self.tx_from >= self.tx_to:
                raise ValueError("Mapping transaction interval must have positive width.")

        manifest = {
            "tenant": self.scope.tenant,
            "scope": self.scope.token,
            "revision": self.revision,
            "status": dict(self.status),
            "priority": dict(self.priority),
            "valid_from": None if self.valid_from is None else self.valid_from.isoformat(),
            "valid_to": None if self.valid_to is None else self.valid_to.isoformat(),
            "tx_from": self.tx_from,
            "tx_to": self.tx_to,
        }
        encoded = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")
        object.__setattr__(self, "identity", MappingIdentity(self.revision, hashlib.sha256(encoded).hexdigest()))

    def active_at(self, point: SnapshotPoint) -> bool:
        return (
            (self.valid_from is None or self.valid_from <= point.valid_at)
            and (self.valid_to is None or point.valid_at < self.valid_to)
            and self.tx_from <= point.known_epoch
            and (self.tx_to is None or point.known_epoch < self.tx_to)
        )


IssueFact = IssueFactVersion[Issue | Resolves | CommitWithAuthor | Author]


@dataclass(frozen=True, slots=True)
class IssueSnapshot:
    tenant: str
    covered_query: IssueQuery
    point: SnapshotPoint
    covered_relations: frozenset[IssueRelation]
    facts: tuple[IssueFact, ...]
    snapshot_id: str = field(kw_only=True)
    committed_epoch: int = field(kw_only=True)
    mapping: WorkflowMapping | None = field(default=None, kw_only=True)

    def __post_init__(self) -> None:
        validate_identifier(self.tenant)
        validate_identifier(self.snapshot_id)
        _epoch(self.committed_epoch)
        query_types = (OpenHighPriorityQuery, CountOpenHighPriorityQuery, IssueResolversQuery)
        if not isinstance(self.covered_query, query_types) or not isinstance(self.point, SnapshotPoint):
            raise ValueError("An issue snapshot requires a supported issue query and resolved point.")
        if self.mapping is not None and not isinstance(self.mapping, WorkflowMapping):
            raise ValueError("An issue snapshot mapping must be a typed workflow manifest.")
        relations = frozenset(self.covered_relations)
        if any(not isinstance(relation, IssueRelation) for relation in relations):
            raise ValueError("Snapshot coverage requires typed relation names.")
        facts = tuple(self.facts)
        if any(not isinstance(fact, IssueFactVersion) for fact in facts):
            raise ValueError("An issue snapshot requires typed issue fact versions.")
        object.__setattr__(self, "covered_relations", relations)
        object.__setattr__(self, "facts", facts)


class IssueSnapshotReader(Protocol):
    def __call__(self, *, tenant: str, query: IssueQuery, point: SnapshotPoint) -> IssueSnapshot:
        ...
