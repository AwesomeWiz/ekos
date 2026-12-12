"""Change-event envelope (contract C-11; proposal r1 §2.4).

A ``ChangeEvent`` states the *complete current belief* about one logical fact as reported by one
source scope: the list of version drafts that should be open after the event. An empty list is a
deletion. The ledger derives the old image from its own open versions, never from the connector.

``unknown_change`` marks a change whose content is not known (a webhook without a payload, a
truncated page). It cannot be applied; it marks the scope incomplete and triggers broad
invalidation until reconciliation supplies the authoritative state.
"""

import hashlib
from dataclasses import dataclass, field
from datetime import datetime

from .model import SourceReference, TimeBasis, _utc, validate_identifier
from .store_codec import canonical, encode_fields, to_us

SCHEMA_VERSION = 1
OPERATIONS = ("upsert", "delete", "unknown_change")


class EventValidationError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class VersionDraft:
    """A fact version before the ledger assigns its transaction interval."""

    version: str
    fields: object
    valid_from: datetime
    valid_to: datetime | None
    resource_id: str
    source: SourceReference
    time_basis: TimeBasis
    additional_resources: tuple[str, ...] = ()
    additional_sources: tuple[SourceReference, ...] = ()

    def __post_init__(self) -> None:
        validate_identifier(self.version)
        validate_identifier(self.resource_id)
        encode_fields(self.fields)  # rejects unsupported payload types early
        object.__setattr__(self, "valid_from", _utc(self.valid_from))
        if self.valid_to is not None:
            object.__setattr__(self, "valid_to", _utc(self.valid_to))
            if self.valid_to <= self.valid_from:
                raise EventValidationError("Valid-time interval must have positive width.")
        if not isinstance(self.time_basis, TimeBasis) or not isinstance(self.source, SourceReference):
            raise EventValidationError("A draft needs a time basis and versioned provenance.")

    def digest(self) -> dict:
        encoded = encode_fields(self.fields)
        return {"version": self.version, "relation": encoded.relation, "fields": encoded.fields,
                "valid_from": to_us(self.valid_from), "valid_to": to_us(self.valid_to),
                "resource_id": self.resource_id,
                "source": [self.source.source_id, self.source.version, self.source.resource_id],
                "time_basis": self.time_basis.value, "additional_resources": sorted(self.additional_resources),
                "additional_sources": sorted([s.source_id, s.version, s.resource_id] for s in self.additional_sources)}


@dataclass(frozen=True, slots=True)
class ChangeEvent:
    tenant: str
    event_id: str
    source_instance: str
    source_scope: str
    source_sequence: int
    operation: str
    fact_id: str
    relation: str
    observed_at: datetime
    drafts: tuple[VersionDraft, ...] = ()
    schema_version: int = SCHEMA_VERSION
    metadata: dict = field(default_factory=dict, compare=False)

    def __post_init__(self) -> None:
        for value in (self.tenant, self.event_id, self.source_instance, self.source_scope, self.fact_id, self.relation):
            validate_identifier(value)
        if self.schema_version != SCHEMA_VERSION:
            raise EventValidationError(f"Unsupported change-event schema {self.schema_version}.")
        if type(self.source_sequence) is not int or self.source_sequence < 1:
            raise EventValidationError("Source sequences are positive integers.")
        if self.operation not in OPERATIONS:
            raise EventValidationError(f"Unknown operation {self.operation!r}.")
        object.__setattr__(self, "observed_at", _utc(self.observed_at))
        drafts = tuple(self.drafts)
        if self.operation == "upsert" and not drafts:
            raise EventValidationError("An upsert needs at least one version draft.")
        if self.operation != "upsert" and drafts:
            raise EventValidationError(f"A {self.operation} carries no drafts.")
        for draft in drafts:
            if encode_fields(draft.fields).relation != self.relation:
                raise EventValidationError("Every draft must belong to the event's relation.")
        if len({draft.version for draft in drafts}) != len(drafts):
            raise EventValidationError("Draft versions must be distinct.")
        object.__setattr__(self, "drafts", drafts)

    def payload_hash(self) -> str:
        return hashlib.sha256(canonical({
            "schema_version": self.schema_version, "tenant": self.tenant, "event_id": self.event_id,
            "source_instance": self.source_instance, "source_scope": self.source_scope,
            "source_sequence": self.source_sequence, "operation": self.operation, "fact_id": self.fact_id,
            "relation": self.relation, "observed_at": to_us(self.observed_at),
            "drafts": [draft.digest() for draft in self.drafts],
        }).encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class EventReceipt:
    tenant: str
    event_id: str
    committed_epoch: int
    status: str        # 'applied' | 'duplicate'
    disposition: str   # 'applied' | 'applied_after_gap' | 'late_not_applied' | 'unknown_change'
    dirty_count: int
