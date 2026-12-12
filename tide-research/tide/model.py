"""Immutable temporal and authorization contracts for TIDE."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import ClassVar, Generic, Literal, Protocol, TypedDict, TypeVar


def validate_identifier(value: str) -> None:
    """Check an opaque identifier while preserving spelling and case."""
    if not isinstance(value, str) or not value or value.strip() != value:
        raise ValueError("Expected a non-empty identifier without surrounding whitespace.")
    if any(ord(character) < 32 or ord(character) == 127 for character in value):
        raise ValueError("Identifiers cannot contain ASCII control characters.")


def _epoch(value: int) -> None:
    if type(value) is not int or value < 0:
        raise ValueError("Epochs must be non-negative integers.")


def _utc(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("Valid time requires a timezone-aware datetime.")
    return value.astimezone(timezone.utc)


class ServiceOwnersParameters(TypedDict):
    service_id: str


class ServiceOwnersPayload(TypedDict):
    template: Literal["service_owners"]
    template_version: Literal[1]
    params: ServiceOwnersParameters


@dataclass(frozen=True, slots=True)
class ServiceOwnersQuery:
    service_id: str

    template: ClassVar[Literal["service_owners"]] = "service_owners"
    version: ClassVar[Literal[1]] = 1

    def __post_init__(self) -> None:
        validate_identifier(self.service_id)

    def to_payload(self) -> ServiceOwnersPayload:
        """Return the versioned query parameters without execution context."""
        return {
            "template": self.template,
            "template_version": self.version,
            "params": {"service_id": self.service_id},
        }


class TimeBasis(str, Enum):
    EFFECTIVE = "effective"
    OBSERVED = "observed"


@dataclass(frozen=True, slots=True)
class Principal:
    tenant: str
    principal_id: str

    def __post_init__(self) -> None:
        validate_identifier(self.tenant)
        validate_identifier(self.principal_id)


@dataclass(frozen=True, slots=True)
class AuthorizationContext:
    principal: Principal
    policy_epoch: int

    def __post_init__(self) -> None:
        if not isinstance(self.principal, Principal):
            raise ValueError("A verified principal is required.")
        _epoch(self.policy_epoch)


@dataclass(frozen=True, slots=True)
class EvaluationFailure:
    status: Literal["insufficient_data", "unavailable"]


@dataclass(frozen=True, order=True, slots=True)
class FactReference:
    tenant: str
    fact_id: str
    version: str

    def __post_init__(self) -> None:
        for value in (self.tenant, self.fact_id, self.version):
            validate_identifier(value)


@dataclass(frozen=True, slots=True)
class SourceReference:
    source_id: str
    version: str
    resource_id: str

    def __post_init__(self) -> None:
        for value in (self.source_id, self.version, self.resource_id):
            validate_identifier(value)


@dataclass(frozen=True, slots=True)
class FactWitness:
    fact: FactReference
    source: SourceReference
    additional_sources: tuple[SourceReference, ...] = ()


@dataclass(frozen=True, slots=True)
class Ownership:
    service_id: str
    owner_id: str

    def __post_init__(self) -> None:
        validate_identifier(self.service_id)
        validate_identifier(self.owner_id)


Fields = TypeVar("Fields")


@dataclass(frozen=True, slots=True)
class TemporalFact(Generic[Fields]):
    key: FactReference
    fields: Fields
    valid_from: datetime
    valid_to: datetime | None
    tx_from: int
    tx_to: int | None
    resource_id: str
    source: SourceReference
    time_basis: TimeBasis
    additional_resources: tuple[str, ...] = field(default=(), kw_only=True)
    additional_sources: tuple[SourceReference, ...] = field(default=(), kw_only=True)

    def __post_init__(self) -> None:
        if not isinstance(self.key, FactReference):
            raise ValueError("A fact requires a version key.")
        if not isinstance(self.source, SourceReference) or not isinstance(self.time_basis, TimeBasis):
            raise ValueError("A fact requires versioned provenance and a time basis.")
        validate_identifier(self.resource_id)
        resources = tuple(self.additional_resources)
        for resource in resources:
            validate_identifier(resource)
        sources = tuple(self.additional_sources)
        if any(not isinstance(source, SourceReference) for source in sources):
            raise ValueError("Supporting sources require versioned provenance.")
        object.__setattr__(self, "additional_resources", tuple(sorted(set(resources))))
        object.__setattr__(self, "additional_sources", tuple(sorted(
            set(sources) - {self.source}, key=lambda source: (source.source_id, source.version, source.resource_id)
        )))
        _epoch(self.tx_from)
        if self.tx_to is not None:
            _epoch(self.tx_to)
            if self.tx_to <= self.tx_from:
                raise ValueError("Transaction interval must have positive width.")
        object.__setattr__(self, "valid_from", _utc(self.valid_from))
        if self.valid_to is not None:
            object.__setattr__(self, "valid_to", _utc(self.valid_to))
            if self.valid_to <= self.valid_from:
                raise ValueError("Valid-time interval must have positive width.")

    def known_at(self, epoch: int) -> bool:
        return self.tx_from <= epoch and (self.tx_to is None or epoch < self.tx_to)

    def effective_at(self, instant: datetime) -> bool:
        return (
            self.time_basis is TimeBasis.EFFECTIVE
            and self.valid_from <= instant
            and (self.valid_to is None or instant < self.valid_to)
        )

    def witness(self) -> FactWitness:
        return FactWitness(self.key, self.source, self.additional_sources)


@dataclass(frozen=True, slots=True)
class FactVersion(TemporalFact[Ownership]):
    """A typed ownership assertion with half-open temporal intervals."""

    def __post_init__(self) -> None:
        if not isinstance(self.fields, Ownership):
            raise ValueError("An ownership fact requires typed ownership fields.")
        TemporalFact.__post_init__(self)


@dataclass(frozen=True, slots=True)
class SnapshotPoint:
    valid_at: datetime
    known_epoch: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "valid_at", _utc(self.valid_at))
        _epoch(self.known_epoch)


@dataclass(frozen=True, slots=True)
class Snapshot:
    """Store-supplied facts and completeness for a tenant, query and resolved point."""

    tenant: str
    covered_query: ServiceOwnersQuery
    point: SnapshotPoint
    complete: bool
    facts: tuple[FactVersion, ...]
    snapshot_id: str = field(kw_only=True)
    committed_epoch: int = field(kw_only=True)

    def __post_init__(self) -> None:
        validate_identifier(self.tenant)
        validate_identifier(self.snapshot_id)
        _epoch(self.committed_epoch)
        if not isinstance(self.covered_query, ServiceOwnersQuery) or not isinstance(self.point, SnapshotPoint):
            raise ValueError("A snapshot requires a bound query and a resolved point.")
        if type(self.complete) is not bool:
            raise ValueError("Snapshot completeness must be explicit.")

        facts = tuple(self.facts)
        if any(not isinstance(fact, FactVersion) for fact in facts):
            raise ValueError("A snapshot requires typed fact versions.")
        object.__setattr__(self, "facts", facts)


class SnapshotReader(Protocol):
    """Read one atomic snapshot for a resolved, tenant-scoped ownership request."""

    def __call__(self, *, tenant: str, query: ServiceOwnersQuery, point: SnapshotPoint) -> Snapshot:
        ...
