"""Contract-isolated M1.2 source revision foundation.

All identity, digest, revision generation, and lifecycle choices are provisional
injected interfaces. The reference repository is process-local and non-durable.
This module defines no production authorization, retention, dependency, or wire
contract.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from threading import RLock
from typing import Protocol

from .normalize import NormalizedExtraction, validate_normalized_extraction


class RevisionDiagnosticCode(str, Enum):
    MISSING_IDENTITY = "missing_identity"
    INVALID_DIGEST = "invalid_digest"
    CONFLICTING_REVISION_METADATA = "conflicting_revision_metadata"
    CROSS_TENANT_ACCESS = "cross_tenant_access"
    REVISION_NOT_FOUND = "revision_not_found"
    POLICY_REJECTED = "policy_rejected"


@dataclass(frozen=True, slots=True)
class RevisionDiagnostic:
    code: RevisionDiagnosticCode
    message: str
    tenant_id: str | None = None
    source_identity: str | None = None
    revision_identity: str | None = None


class SourceRevisionError(ValueError):
    def __init__(self, diagnostic: RevisionDiagnostic):
        super().__init__(diagnostic.message)
        self.diagnostic = diagnostic


@dataclass(frozen=True, slots=True)
class SourceIdentity:
    """Opaque strategy-produced identity value; not a canonical key contract."""

    value: str


@dataclass(frozen=True, slots=True)
class RevisionIdentity:
    """Opaque strategy-produced exact revision value."""

    value: str


@dataclass(frozen=True, slots=True)
class ExtractionIdentity:
    extractor_id: str
    extractor_version: str
    input_digest: str
    output_digest: str


@dataclass(frozen=True, slots=True)
class SourceRevision:
    """Immutable in-memory revision record, including complete extraction locators."""

    tenant_id: str
    source_system: str
    source_instance: str
    native_source_id: str
    source_identity: SourceIdentity
    revision_identity: RevisionIdentity
    content: bytes
    content_digest: str
    extraction_identity: ExtractionIdentity
    metadata: tuple[tuple[str, str], ...]
    extraction: NormalizedExtraction


class SourceIdentityStrategy(Protocol):
    """Provisionally maps explicit source fields to an opaque identity value."""

    def identify(self, *, tenant_id: str, source_system: str, source_instance: str,
                 native_source_id: str) -> SourceIdentity: ...


class ContentDigestStrategy(Protocol):
    """Provisionally computes and validates the chosen content digest representation."""

    def compute(self, content: bytes) -> str: ...

    def is_valid(self, digest: str) -> bool: ...


class RevisionIdentityStrategy(Protocol):
    """Provisionally chooses an exact revision identity from supplied inputs."""

    def identify_revision(self, *, tenant_id: str, source_identity: SourceIdentity,
                          content_digest: str, prior_revision: RevisionIdentity | None) -> RevisionIdentity: ...


class Decision(str, Enum):
    STORE = "store"
    RETURN_EXISTING = "return_existing"
    REJECT = "reject"


class SameContentRedeliveryPolicy(Protocol):
    def decide(self, existing: SourceRevision, incoming: SourceRevision) -> Decision: ...


class ChangedContentPolicy(Protocol):
    def decide(self, prior: SourceRevision, incoming: SourceRevision) -> Decision: ...


class ConflictingIdentityPolicy(Protocol):
    def decide(self, existing: SourceRevision, incoming: SourceRevision) -> Decision: ...


class SourceRevisionRepository(Protocol):
    """Exact-revision repository; every method carries explicit tenant context."""

    def put(self, *, tenant_id: str, revision: SourceRevision) -> SourceRevision: ...

    def get(self, *, tenant_id: str, source_identity: SourceIdentity,
            revision_identity: RevisionIdentity) -> SourceRevision: ...


class InMemorySourceRevisionRepository:
    """Thread-safe process-local reference repository; no durability implied."""

    def __init__(self) -> None:
        self._records: dict[tuple[str, SourceIdentity, RevisionIdentity], SourceRevision] = {}
        self._lock = RLock()

    def put(self, *, tenant_id: str, revision: SourceRevision) -> SourceRevision:
        _tenant(tenant_id)
        if type(revision) is not SourceRevision:
            raise _error(RevisionDiagnosticCode.MISSING_IDENTITY, "A typed source revision is required.", tenant_id)
        if revision.tenant_id != tenant_id:
            raise _error(RevisionDiagnosticCode.CROSS_TENANT_ACCESS,
                         "Repository tenant does not match the revision tenant.", tenant_id,
                         revision.source_identity.value, revision.revision_identity.value)
        _validate_record(revision)
        key = (tenant_id, revision.source_identity, revision.revision_identity)
        with self._lock:
            previous = self._records.get(key)
            if previous is not None and previous != revision:
                raise _error(RevisionDiagnosticCode.CONFLICTING_REVISION_METADATA,
                             "Exact revision identity already contains different immutable metadata.", tenant_id,
                             revision.source_identity.value, revision.revision_identity.value)
            if previous is None:
                self._records[key] = revision
            return self._records[key]

    def get(self, *, tenant_id: str, source_identity: SourceIdentity,
            revision_identity: RevisionIdentity) -> SourceRevision:
        _tenant(tenant_id)
        _validate_identities(source_identity, revision_identity, tenant_id)
        key = (tenant_id, source_identity, revision_identity)
        with self._lock:
            result = self._records.get(key)
            belongs_to_other_tenant = result is None and any(
                stored_source == source_identity and stored_revision == revision_identity
                and stored_tenant != tenant_id
                for stored_tenant, stored_source, stored_revision in self._records
            )
        if belongs_to_other_tenant:
            raise _error(RevisionDiagnosticCode.CROSS_TENANT_ACCESS,
                         "Exact revision tokens are scoped to a different tenant.", tenant_id,
                         source_identity.value, revision_identity.value)
        if result is None:
            raise _error(RevisionDiagnosticCode.REVISION_NOT_FOUND,
                         "The exact tenant-scoped source revision was not found.", tenant_id,
                         source_identity.value, revision_identity.value)
        return result

    def has_source(self, *, tenant_id: str, source_identity: SourceIdentity) -> bool:
        """Pilot diagnostic helper; does not return content or revision data."""
        _tenant(tenant_id)
        with self._lock:
            return any(t == tenant_id and source == source_identity
                       for t, source, _revision in self._records)


class RevisionIngestor:
    """Experimental ingest coordinator requiring explicit provisional strategies."""

    def __init__(self, *, repository: SourceRevisionRepository,
                 identity_strategy: SourceIdentityStrategy,
                 digest_strategy: ContentDigestStrategy,
                 revision_strategy: RevisionIdentityStrategy,
                 redelivery_policy: SameContentRedeliveryPolicy,
                 changed_content_policy: ChangedContentPolicy,
                 conflict_policy: ConflictingIdentityPolicy) -> None:
        self.repository = repository
        self.identity_strategy = identity_strategy
        self.digest_strategy = digest_strategy
        self.revision_strategy = revision_strategy
        self.redelivery_policy = redelivery_policy
        self.changed_content_policy = changed_content_policy
        self.conflict_policy = conflict_policy

    def ingest(self, *, tenant_id: str, source_system: str, source_instance: str,
               native_source_id: str, content: bytes, extraction: NormalizedExtraction,
               metadata: tuple[tuple[str, str], ...] = (),
               prior_revision_identity: RevisionIdentity | None = None) -> SourceRevision:
        _tenant(tenant_id)
        _required_strings(tenant_id, source_system, source_instance, native_source_id)
        if type(content) is not bytes:
            raise _error(RevisionDiagnosticCode.INVALID_DIGEST, "Source content must be immutable bytes.", tenant_id)
        if type(extraction) is not NormalizedExtraction:
            raise _error(RevisionDiagnosticCode.MISSING_IDENTITY,
                         "A validated M1.1 normalized extraction is required.", tenant_id)
        validate_normalized_extraction(extraction)
        if type(metadata) is not tuple or any(type(item) is not tuple or len(item) != 2
                                               or not all(isinstance(v, str) and v for v in item)
                                               for item in metadata):
            raise _error(RevisionDiagnosticCode.MISSING_IDENTITY,
                         "Revision metadata must be an immutable tuple of non-empty string pairs.", tenant_id)

        source_identity = self.identity_strategy.identify(
            tenant_id=tenant_id, source_system=source_system, source_instance=source_instance,
            native_source_id=native_source_id,
        )
        _validate_identities(source_identity, RevisionIdentity("pending"), tenant_id)
        digest = self.digest_strategy.compute(content)
        if not isinstance(digest, str) or not self.digest_strategy.is_valid(digest):
            raise _error(RevisionDiagnosticCode.INVALID_DIGEST,
                         "Digest strategy returned a missing or invalid content digest.", tenant_id,
                         source_identity.value)
        revision_identity = self.revision_strategy.identify_revision(
            tenant_id=tenant_id, source_identity=source_identity, content_digest=digest,
            prior_revision=prior_revision_identity,
        )
        _validate_identities(source_identity, revision_identity, tenant_id)
        result = extraction.result
        incoming = SourceRevision(
            tenant_id, source_system, source_instance, native_source_id, source_identity,
            revision_identity, content, digest,
            ExtractionIdentity(result.extractor_id, result.extractor_version,
                               result.input_digest, result.output_digest), metadata, extraction,
        )
        _validate_record(incoming)

        existing = None
        try:
            existing = self.repository.get(tenant_id=tenant_id, source_identity=source_identity,
                                           revision_identity=revision_identity)
        except SourceRevisionError as error:
            if error.diagnostic.code is not RevisionDiagnosticCode.REVISION_NOT_FOUND:
                raise
        if existing is not None:
            if existing.content_digest == incoming.content_digest and existing == incoming:
                return _apply_policy(self.redelivery_policy.decide(existing, incoming), existing,
                                     "same-content redelivery")
            return _apply_policy(self.conflict_policy.decide(existing, incoming), existing,
                                 "conflicting exact revision identity")

        if prior_revision_identity is not None:
            prior = self.repository.get(tenant_id=tenant_id, source_identity=source_identity,
                                        revision_identity=prior_revision_identity)
            if prior.content_digest == digest:
                return _apply_policy(self.redelivery_policy.decide(prior, incoming), prior,
                                     "same-content redelivery")
            decision = self.changed_content_policy.decide(prior, incoming)
            if decision is Decision.REJECT:
                raise _error(RevisionDiagnosticCode.POLICY_REJECTED,
                             "Changed-content policy rejected this revision.", tenant_id,
                             source_identity.value, revision_identity.value)
            if decision is Decision.RETURN_EXISTING:
                return prior
            if decision is not Decision.STORE:
                raise _error(RevisionDiagnosticCode.POLICY_REJECTED, "Changed-content policy returned an invalid decision.", tenant_id)

        return self.repository.put(tenant_id=tenant_id, revision=incoming)


def _apply_policy(decision: Decision, existing: SourceRevision, label: str) -> SourceRevision:
    if decision is Decision.RETURN_EXISTING:
        return existing
    raise _error(RevisionDiagnosticCode.CONFLICTING_REVISION_METADATA,
                 f"Policy rejected {label}.", existing.tenant_id, existing.source_identity.value,
                 existing.revision_identity.value)


def _tenant(value: str) -> None:
    if not isinstance(value, str) or not value or value.strip() != value:
        raise _error(RevisionDiagnosticCode.MISSING_IDENTITY, "A non-empty explicit tenant ID is required.")


def _required_strings(tenant_id: str, *values: str) -> None:
    for value in values:
        if not isinstance(value, str) or not value or value.strip() != value:
            raise _error(RevisionDiagnosticCode.MISSING_IDENTITY,
                         "Tenant and source identity fields must be non-empty strings.", tenant_id)


def _validate_identities(source: SourceIdentity, revision: RevisionIdentity, tenant_id: str) -> None:
    if type(source) is not SourceIdentity or not isinstance(source.value, str) or not source.value.strip():
        raise _error(RevisionDiagnosticCode.MISSING_IDENTITY, "Source identity strategy returned no identity.", tenant_id)
    if type(revision) is not RevisionIdentity or not isinstance(revision.value, str) or not revision.value.strip():
        raise _error(RevisionDiagnosticCode.MISSING_IDENTITY, "Revision strategy returned no identity.", tenant_id,
                     source.value)


def _validate_record(record: SourceRevision) -> None:
    _tenant(record.tenant_id)
    _required_strings(record.tenant_id, record.source_system, record.source_instance, record.native_source_id)
    _validate_identities(record.source_identity, record.revision_identity, record.tenant_id)
    if not isinstance(record.content_digest, str) or not record.content_digest:
        raise _error(RevisionDiagnosticCode.INVALID_DIGEST, "Content digest is missing.", record.tenant_id,
                     record.source_identity.value, record.revision_identity.value)
    if type(record.content) is not bytes:
        raise _error(RevisionDiagnosticCode.INVALID_DIGEST, "Revision content must be immutable bytes.",
                     record.tenant_id, record.source_identity.value, record.revision_identity.value)
    if type(record.metadata) is not tuple or any(
        type(item) is not tuple or len(item) != 2
        or not all(isinstance(value, str) and value for value in item)
        for item in record.metadata
    ):
        raise _error(RevisionDiagnosticCode.MISSING_IDENTITY,
                     "Revision metadata must be an immutable tuple of non-empty string pairs.",
                     record.tenant_id, record.source_identity.value, record.revision_identity.value)
    if type(record.extraction_identity) is not ExtractionIdentity or not all((
        isinstance(record.extraction_identity.extractor_id, str) and bool(record.extraction_identity.extractor_id),
        isinstance(record.extraction_identity.extractor_version, str) and bool(record.extraction_identity.extractor_version),
        isinstance(record.extraction_identity.input_digest, str) and bool(record.extraction_identity.input_digest),
        isinstance(record.extraction_identity.output_digest, str) and bool(record.extraction_identity.output_digest),
    )):
        raise _error(RevisionDiagnosticCode.MISSING_IDENTITY, "Extraction identity metadata is incomplete.", record.tenant_id)
    validate_normalized_extraction(record.extraction)


def _error(code: RevisionDiagnosticCode, message: str, tenant: str | None = None,
           source: str | None = None, revision: str | None = None) -> SourceRevisionError:
    return SourceRevisionError(RevisionDiagnostic(code, message, tenant, source, revision))
