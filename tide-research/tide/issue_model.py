"""Typed identities, bitemporal facts and bindings for the issue templates."""

from dataclasses import dataclass, field
from enum import Enum
from typing import ClassVar, Generic, Literal, TypeVar

from .model import TemporalFact, validate_identifier


class EntityKind(str, Enum):
    PROJECT = "project"
    REPOSITORY = "repository"
    ISSUE = "issue"
    PULL_REQUEST = "pull_request"
    COMMIT = "commit"
    ACCOUNT = "account"


def _token_component(value: str) -> None:
    validate_identifier(value)
    if ":" in value or any(character.isspace() for character in value):
        raise ValueError("A canonical identifier component cannot contain whitespace or separators.")


@dataclass(frozen=True, slots=True)
class SourceInstance:
    system: Literal["jira", "github"]
    instance_id: str

    def __post_init__(self) -> None:
        if self.system not in ("jira", "github"):
            raise ValueError("Unsupported issue source system.")
        _token_component(self.instance_id)


@dataclass(frozen=True, slots=True)
class EntityId:
    tenant: str
    source: SourceInstance
    kind: EntityKind
    native_id: str
    repository_id: str | None = None

    def __post_init__(self) -> None:
        validate_identifier(self.tenant)
        _token_component(self.native_id)
        if not isinstance(self.source, SourceInstance) or not isinstance(self.kind, EntityKind):
            raise ValueError("Canonical identities require a source instance and entity kind.")
        if self.kind is EntityKind.COMMIT:
            _token_component(self.repository_id)
        elif self.repository_id is not None:
            raise ValueError("Only commit identities carry a repository qualifier.")
        if self.kind is EntityKind.PROJECT and self.source.system != "jira":
            raise ValueError("A project scope requires a Jira source instance.")
        if self.kind in (EntityKind.REPOSITORY, EntityKind.COMMIT) and self.source.system != "github":
            raise ValueError("Repository and commit identities require a GitHub source instance.")

    @classmethod
    def parse(cls, tenant: str, token: str) -> "EntityId":
        validate_identifier(token)
        parts = token.split(":")
        if len(parts) < 4:
            raise ValueError("Expected a source-qualified native identifier.")
        system, instance_id, kind_name, *native = parts
        kind = EntityKind(kind_name)
        if kind is EntityKind.COMMIT and len(native) == 2:
            return cls(tenant, SourceInstance(system, instance_id), kind, native[1], native[0])
        if kind is not EntityKind.COMMIT and len(native) == 1:
            return cls(tenant, SourceInstance(system, instance_id), kind, native[0])
        raise ValueError("Invalid qualifiers for the canonical identity kind.")

    @property
    def token(self) -> str:
        base = (self.source.system, self.source.instance_id, self.kind.value)
        qualifiers = (self.repository_id, self.native_id) if self.repository_id is not None else (self.native_id,)
        return ":".join((*base, *qualifiers))


def _require_kind(identity: EntityId, *kinds: EntityKind) -> None:
    if not isinstance(identity, EntityId) or identity.kind not in kinds:
        raise ValueError("Unexpected canonical identity kind.")


@dataclass(frozen=True, slots=True)
class MembershipQuery:
    project_id: str
    template: ClassVar[str]
    version: ClassVar[Literal[1]] = 1

    def __post_init__(self) -> None:
        self.scope_for("binding")

    def scope_for(self, tenant: str) -> EntityId:
        scope = EntityId.parse(tenant, self.project_id)
        _require_kind(scope, EntityKind.PROJECT, EntityKind.REPOSITORY)
        return scope

    def to_payload(self) -> dict:
        return {"template": self.template, "template_version": self.version, "params": {"project_id": self.project_id}}


@dataclass(frozen=True, slots=True)
class OpenHighPriorityQuery(MembershipQuery):
    template: ClassVar[str] = "open_high_priority"


@dataclass(frozen=True, slots=True)
class CountOpenHighPriorityQuery(MembershipQuery):
    template: ClassVar[str] = "count_open_high_priority"


@dataclass(frozen=True, slots=True)
class IssueResolversQuery:
    issue_id: str
    template: ClassVar[str] = "issue_resolvers"
    version: ClassVar[Literal[1]] = 1

    def __post_init__(self) -> None:
        self.issue_for("binding")

    def issue_for(self, tenant: str) -> EntityId:
        issue = EntityId.parse(tenant, self.issue_id)
        _require_kind(issue, EntityKind.ISSUE)
        return issue

    def to_payload(self) -> dict:
        return {"template": self.template, "template_version": self.version, "params": {"issue_id": self.issue_id}}


IssueQuery = OpenHighPriorityQuery | CountOpenHighPriorityQuery | IssueResolversQuery


class IssueStatus(str, Enum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"


class IssuePriority(str, Enum):
    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class ValueState(str, Enum):
    KNOWN = "known"
    MISSING = "missing"
    UNKNOWN = "unknown"
    UNMAPPED = "unmapped"
    UNSUPPORTED = "unsupported"


CanonicalValue = TypeVar("CanonicalValue", IssueStatus, IssuePriority)


@dataclass(frozen=True, slots=True)
class IssueValue(Generic[CanonicalValue]):
    state: ValueState
    raw: str | None = None
    value: CanonicalValue | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.state, ValueState):
            raise ValueError("An issue value requires an explicit value state.")
        if self.raw is not None:
            validate_identifier(self.raw)
        if self.state is ValueState.KNOWN:
            if self.raw is None or not isinstance(self.value, (IssueStatus, IssuePriority)):
                raise ValueError("A known value requires a native token and canonical value.")
        elif self.value is not None:
            raise ValueError("Unresolved source values cannot carry a canonical classification.")


class RecordKind(str, Enum):
    ISSUE = "ISSUE"
    PULL_REQUEST = "PULL_REQUEST"


@dataclass(frozen=True, slots=True)
class Issue:
    issue_id: EntityId
    project_id: EntityId | None = None
    record_kind: RecordKind = RecordKind.ISSUE
    status: IssueValue[IssueStatus] = IssueValue(ValueState.MISSING)
    priority: IssueValue[IssuePriority] = IssueValue(ValueState.MISSING)
    mapping_revision: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.record_kind, RecordKind):
            raise ValueError("Issue assertions require a record kind.")
        expected_kind = EntityKind.ISSUE if self.record_kind is RecordKind.ISSUE else EntityKind.PULL_REQUEST
        _require_kind(self.issue_id, expected_kind)
        if self.project_id is not None:
            _require_kind(self.project_id, EntityKind.PROJECT, EntityKind.REPOSITORY)
            if (self.project_id.tenant, self.project_id.source) != (self.issue_id.tenant, self.issue_id.source):
                raise ValueError("Issue membership requires a project in the same tenant and source instance.")
        for item, value_type in ((self.status, IssueStatus), (self.priority, IssuePriority)):
            if not isinstance(item, IssueValue) or (item.value is not None and not isinstance(item.value, value_type)):
                raise ValueError("Issue status and priority must use their canonical value types.")
        if self.mapping_revision is not None:
            validate_identifier(self.mapping_revision)


class ResolutionAttribution(str, Enum):
    GITHUB_CLOSED_COMMIT = "github_closed_commit"
    ATTESTED_COMMIT_RESOLUTION = "attested_commit_resolution"


@dataclass(frozen=True, slots=True)
class Resolves:
    """An admitted resolution episode backed by a verified commit-specific source event."""

    issue_id: EntityId
    commit_id: EntityId
    attribution: ResolutionAttribution

    def __post_init__(self) -> None:
        _require_kind(self.issue_id, EntityKind.ISSUE)
        _require_kind(self.commit_id, EntityKind.COMMIT)
        if self.issue_id.tenant != self.commit_id.tenant:
            raise ValueError("A resolution link cannot cross tenants.")
        if not isinstance(self.attribution, ResolutionAttribution):
            raise ValueError("A resolution link requires verified commit-specific attribution.")
        if self.attribution is ResolutionAttribution.GITHUB_CLOSED_COMMIT and self.issue_id.source != self.commit_id.source:
            raise ValueError("A GitHub closure must identify a commit in the same GitHub instance.")


@dataclass(frozen=True, slots=True)
class CommitWithAuthor:
    commit_id: EntityId
    author_id: EntityId | None

    def __post_init__(self) -> None:
        _require_kind(self.commit_id, EntityKind.COMMIT)
        if self.author_id is not None:
            _require_kind(self.author_id, EntityKind.ACCOUNT)
            if (self.author_id.tenant, self.author_id.source) != (self.commit_id.tenant, self.commit_id.source):
                raise ValueError("Commit authors must use stable account IDs in the commit's source instance.")


@dataclass(frozen=True, slots=True)
class Author:
    author_id: EntityId

    def __post_init__(self) -> None:
        _require_kind(self.author_id, EntityKind.ACCOUNT)


IssueFields = TypeVar("IssueFields", bound=Issue | Resolves | CommitWithAuthor | Author)


@dataclass(frozen=True, slots=True)
class IssueFactVersion(TemporalFact[IssueFields]):
    def __post_init__(self) -> None:
        TemporalFact.__post_init__(self)
        if isinstance(self.fields, (Issue, Resolves)):
            identity = self.fields.issue_id
        elif isinstance(self.fields, CommitWithAuthor):
            identity = self.fields.commit_id
        elif isinstance(self.fields, Author):
            identity = self.fields.author_id
        else:
            raise ValueError("Unexpected issue fact type.")
        if identity.tenant != self.key.tenant:
            raise ValueError("Fact tenant must match its canonical identities.")


class IssueRelation(str, Enum):
    ISSUE = "issue"
    RESOLVES = "resolves"
    COMMIT_WITH_AUTHOR = "commit_with_author"
    AUTHOR = "author"
