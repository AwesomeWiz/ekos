"""Provisional immutable parent/derivative lineage for the document pilot."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from threading import RLock

from .locators import SourceLocator, validate_locator
from .source_revisions import (ExtractionIdentity, RevisionIdentity, SourceIdentity,
                               SourceRevision, SourceRevisionRepository, SourceRevisionError)


class LineageDiagnosticCode(str, Enum):
    MISSING_LINEAGE = "missing_lineage"
    MISSING_PARENT = "missing_parent"
    WRONG_REVISION = "wrong_revision"
    CROSS_TENANT = "cross_tenant"
    CYCLE = "cycle"
    DUPLICATE_DERIVATIVE = "duplicate_derivative"
    INCONSISTENT_TRANSFORMATION = "inconsistent_transformation"
    INVALID_LOCATOR_MAPPING = "invalid_locator_mapping"


@dataclass(frozen=True, slots=True)
class LineageDiagnostic:
    code: LineageDiagnosticCode
    message: str
    tenant_id: str | None = None
    derivative_identity: str | None = None


class LineageError(ValueError):
    def __init__(self, diagnostic: LineageDiagnostic):
        super().__init__(diagnostic.message)
        self.diagnostic = diagnostic


@dataclass(frozen=True, slots=True)
class DerivativeIdentity:
    """Opaque, provisionally supplied derivative token, distinct from all other IDs."""
    value: str


@dataclass(frozen=True, slots=True)
class LineageParent:
    tenant_id: str
    source_identity: SourceIdentity
    revision_identity: RevisionIdentity
    extraction_identity: ExtractionIdentity
    derivative_identity: DerivativeIdentity | None = None


class MappingStatus(str, Enum):
    PRESERVED = "preserved"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class DerivativeLocator:
    """Opaque derivative evidence location; intentionally distinct from source locator."""
    tenant_id: str
    derivative_identity: DerivativeIdentity
    locator_id: str


@dataclass(frozen=True, slots=True)
class LocatorMapping:
    """An explicit derivative locator to original locator mapping or stated limitation."""
    parent: LineageParent
    status: MappingStatus
    derivative_locator: DerivativeLocator | None = None
    source_locator: SourceLocator | None = None
    limitation: str | None = None


@dataclass(frozen=True, slots=True)
class DerivativeRecord:
    tenant_id: str
    derivative_identity: DerivativeIdentity
    source_identity: SourceIdentity
    revision_identity: RevisionIdentity
    extraction_identity: ExtractionIdentity
    parents: tuple[LineageParent, ...]
    transformation_type: str
    transformation_metadata: tuple[tuple[str, str], ...]
    extractor_id: str
    extractor_version: str
    configuration_digest: str | None
    input_content_digests: tuple[str, ...]
    output_content_digest: str
    created_at: str
    created_by: str
    locator_mappings: tuple[LocatorMapping, ...] = ()


def _fail(code, message, tenant=None, derivative=None):
    raise LineageError(LineageDiagnostic(code, message, tenant,
                                         derivative.value if type(derivative) is DerivativeIdentity else None))


class InMemoryLineageRepository:
    """Process-local append-only repository. Each put validates before atomic insertion."""
    def __init__(self, source_revisions: SourceRevisionRepository):
        self.source_revisions = source_revisions
        self._records: dict[tuple[str, DerivativeIdentity], DerivativeRecord] = {}
        self._lock = RLock()

    def put(self, *, tenant_id: str, record: DerivativeRecord) -> DerivativeRecord:
        _validate_shape(tenant_id, record)
        with self._lock:
            key = (tenant_id, record.derivative_identity)
            if key in self._records:
                _fail(LineageDiagnosticCode.DUPLICATE_DERIVATIVE,
                      "Derivative identity already exists and records are immutable.", tenant_id,
                      record.derivative_identity)
            # Validate against a snapshot plus candidate, then make the single mutation.
            candidate = dict(self._records)
            candidate[key] = record
            _validate_record(record, self.source_revisions, candidate)
            self._records[key] = record
            return record

    def get(self, *, tenant_id: str, derivative_identity: DerivativeIdentity) -> DerivativeRecord:
        result = self._records.get((tenant_id, derivative_identity))
        if result is None:
            _fail(LineageDiagnosticCode.MISSING_PARENT, "Exact derivative identity was not found.", tenant_id,
                  derivative_identity)
        return result

    def traverse(self, *, tenant_id: str, derivative_identity: DerivativeIdentity) -> tuple[DerivativeRecord, ...]:
        """Return deterministic parent-first depth-first lineage, once per identity."""
        visited: set[DerivativeIdentity] = set()
        active: set[DerivativeIdentity] = set()
        output: list[DerivativeRecord] = []

        def visit(identity):
            if identity in active:
                _fail(LineageDiagnosticCode.CYCLE, "Cycle detected in derivative lineage.", tenant_id, identity)
            if identity in visited:
                return
            item = self.get(tenant_id=tenant_id, derivative_identity=identity)
            active.add(identity)
            for parent in sorted((p for p in item.parents if p.derivative_identity is not None),
                                 key=lambda p: p.derivative_identity.value):
                visit(parent.derivative_identity)
            active.remove(identity)
            visited.add(identity)
            output.append(item)

        visit(derivative_identity)
        return tuple(output)


def _validate_shape(tenant_id, r):
    if type(r) is not DerivativeRecord or not tenant_id or tenant_id != r.tenant_id:
        _fail(LineageDiagnosticCode.CROSS_TENANT, "Repository tenant must match typed derivative record.", tenant_id)
    d = r.derivative_identity
    if type(d) is not DerivativeIdentity or not isinstance(d.value, str) or not d.value.strip():
        _fail(LineageDiagnosticCode.INCONSISTENT_TRANSFORMATION, "Derivative identity is missing.", tenant_id)
    if (type(r.source_identity) is not SourceIdentity or type(r.revision_identity) is not RevisionIdentity
            or type(r.extraction_identity) is not ExtractionIdentity):
        _fail(LineageDiagnosticCode.INCONSISTENT_TRANSFORMATION,
              "Source, revision, and extraction references must remain distinct typed identities.", tenant_id, d)
    if (not isinstance(r.parents, tuple) or not r.parents
            or len(set(r.parents)) != len(r.parents)
            or not isinstance(r.transformation_type, str) or not r.transformation_type.strip()
            or type(r.transformation_metadata) is not tuple
            or any(type(p) is not tuple or len(p) != 2 or not all(isinstance(v, str) and v for v in p)
                   for p in r.transformation_metadata)
            or len({p[0] for p in r.transformation_metadata}) != len(r.transformation_metadata)
            or not r.extractor_id or not r.extractor_version or not r.created_at or not r.created_by
            or not r.output_content_digest
            or type(r.input_content_digests) is not tuple
            or len(r.input_content_digests) != len(r.parents)
            or any(not x for x in r.input_content_digests)
            or (r.configuration_digest is not None and not r.configuration_digest)):
        _fail(LineageDiagnosticCode.INCONSISTENT_TRANSFORMATION,
              "Required immutable transformation metadata or parent-aligned digests are inconsistent.", tenant_id, d)
    for parent in r.parents:
        if type(parent) is not LineageParent or parent.tenant_id != tenant_id:
            _fail(LineageDiagnosticCode.CROSS_TENANT, "Parent tenant differs from derivative tenant.", tenant_id, d)


def _validate_record(r, sources, records):
    for parent, input_digest in zip(r.parents, r.input_content_digests):
        if parent.derivative_identity is None:
            try:
                source = sources.get(tenant_id=r.tenant_id, source_identity=parent.source_identity,
                                     revision_identity=parent.revision_identity)
            except SourceRevisionError as e:
                has_source = getattr(sources, "has_source", None)
                exists = bool(has_source(tenant_id=r.tenant_id, source_identity=parent.source_identity)) if has_source else False
                code = LineageDiagnosticCode.WRONG_REVISION if exists else LineageDiagnosticCode.MISSING_PARENT
                _fail(code, "Exact parent source revision is missing.", r.tenant_id, r.derivative_identity)
            if source.extraction_identity != parent.extraction_identity:
                _fail(LineageDiagnosticCode.WRONG_REVISION, "Parent extraction identity does not match exact revision.",
                      r.tenant_id, r.derivative_identity)
            if input_digest != source.content_digest:
                _fail(LineageDiagnosticCode.INCONSISTENT_TRANSFORMATION,
                      "Input content digest does not match the exact source parent revision.", r.tenant_id,
                      r.derivative_identity)
        else:
            if parent.derivative_identity == r.derivative_identity:
                _fail(LineageDiagnosticCode.CYCLE, "Derivative cannot be its own parent.", r.tenant_id,
                      r.derivative_identity)
            target = records.get((r.tenant_id, parent.derivative_identity))
            if target is None:
                _fail(LineageDiagnosticCode.MISSING_LINEAGE, "Declared derivative parent lineage is missing.", r.tenant_id,
                      r.derivative_identity)
            if (target.source_identity, target.revision_identity, target.extraction_identity) != (
                    parent.source_identity, parent.revision_identity, parent.extraction_identity):
                _fail(LineageDiagnosticCode.WRONG_REVISION, "Derivative parent reference is inconsistent.",
                      r.tenant_id, r.derivative_identity)
            if input_digest != target.output_content_digest:
                _fail(LineageDiagnosticCode.INCONSISTENT_TRANSFORMATION,
                      "Input content digest does not match the exact derivative parent output.", r.tenant_id,
                      r.derivative_identity)
            if _reaches(records, parent.derivative_identity, r.derivative_identity, r.tenant_id):
                _fail(LineageDiagnosticCode.CYCLE, "Write would create a derivative lineage cycle.", r.tenant_id,
                      r.derivative_identity)
    for mapping in r.locator_mappings:
        if mapping.parent not in r.parents:
            _fail(LineageDiagnosticCode.INVALID_LOCATOR_MAPPING, "Locator mapping parent is not declared.",
                  r.tenant_id, r.derivative_identity)
        if mapping.status is MappingStatus.PRESERVED:
            if mapping.source_locator is None or mapping.derivative_locator is None:
                _fail(LineageDiagnosticCode.INVALID_LOCATOR_MAPPING, "Preserved mapping requires both locators.",
                      r.tenant_id, r.derivative_identity)
            if (mapping.source_locator.tenant_id != r.tenant_id
                    or mapping.source_locator.source_identity != mapping.parent.source_identity
                    or mapping.source_locator.revision_identity != mapping.parent.revision_identity):
                _fail(LineageDiagnosticCode.INVALID_LOCATOR_MAPPING, "Source locator does not match declared parent.",
                      r.tenant_id, r.derivative_identity)
            if mapping.parent.derivative_identity is None:
                source = sources.get(tenant_id=r.tenant_id, source_identity=mapping.parent.source_identity,
                                     revision_identity=mapping.parent.revision_identity)
                try:
                    validate_locator(mapping.source_locator, source)
                except Exception as e:
                    _fail(LineageDiagnosticCode.INVALID_LOCATOR_MAPPING, "Source locator cannot be validated.",
                          r.tenant_id, r.derivative_identity)
            if mapping.derivative_locator.tenant_id != r.tenant_id:
                _fail(LineageDiagnosticCode.INVALID_LOCATOR_MAPPING, "Derivative locator tenant mismatch.",
                      r.tenant_id, r.derivative_identity)
            if (type(mapping.derivative_locator) is not DerivativeLocator
                    or mapping.derivative_locator.derivative_identity != r.derivative_identity
                    or not mapping.derivative_locator.locator_id):
                _fail(LineageDiagnosticCode.INVALID_LOCATOR_MAPPING,
                      "Derivative locator must identify this derivative and an explicit locator token.",
                      r.tenant_id, r.derivative_identity)
        elif mapping.status is MappingStatus.UNAVAILABLE:
            if not mapping.limitation or mapping.source_locator is not None or mapping.derivative_locator is not None:
                _fail(LineageDiagnosticCode.INVALID_LOCATOR_MAPPING, "Unavailable mapping requires a limitation only.",
                      r.tenant_id, r.derivative_identity)
        else:
            _fail(LineageDiagnosticCode.INVALID_LOCATOR_MAPPING, "Unknown locator mapping status.",
                  r.tenant_id, r.derivative_identity)


def _reaches(records, start, target, tenant):
    pending = [start]
    seen = set()
    while pending:
        identity = pending.pop()
        if identity == target:
            return True
        if identity in seen:
            continue
        seen.add(identity)
        item = records.get((tenant, identity))
        if item:
            pending.extend(p.derivative_identity for p in item.parents if p.derivative_identity is not None)
    return False
