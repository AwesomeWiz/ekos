"""Provisional exact-revision locator and extraction provenance layer."""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from .source_revisions import ExtractionIdentity, RevisionIdentity, SourceIdentity, SourceRevision
from .normalize import NormalizationError, NormalizedExtraction, validate_normalized_extraction


class LocatorTarget(str, Enum):
    PAGE = "page"
    REGION = "region"
    TEXT_BLOCK = "text_block"


class OffsetSpace(str, Enum):
    ORIGINAL = "original"
    NORMALIZED = "normalized"


class LocatorDiagnosticCode(str, Enum):
    MALFORMED_LOCATOR = "malformed_locator"
    MALFORMED_EXTRACTION = "malformed_extraction"
    INVALID_BOUNDARY = "invalid_boundary"
    AMBIGUOUS_LOCATOR = "ambiguous_locator"
    STALE_LOCATOR = "stale_locator"
    CROSS_REVISION = "cross_revision"
    CROSS_TENANT = "cross_tenant"
    PROVENANCE_MISMATCH = "provenance_mismatch"


@dataclass(frozen=True, slots=True)
class LocatorDiagnostic:
    code: LocatorDiagnosticCode
    message: str
    tenant_id: str | None = None
    source_identity: str | None = None
    revision_identity: str | None = None


class LocatorError(ValueError):
    def __init__(self, diagnostic: LocatorDiagnostic):
        super().__init__(diagnostic.message)
        self.diagnostic = diagnostic


@dataclass(frozen=True, slots=True)
class SourceLocator:
    """Immutable explicit locator bound to tenant and exact revision tokens."""

    tenant_id: str
    source_identity: SourceIdentity
    revision_identity: RevisionIdentity
    target: LocatorTarget
    page_id: str
    page_index: int
    target_id: str | None = None
    offset_space: OffsetSpace = OffsetSpace.ORIGINAL
    text_start: int | None = None
    text_end: int | None = None


@dataclass(frozen=True, slots=True)
class ResolvedLocator:
    locator: SourceLocator
    original_start: int
    original_end: int
    normalized_start: int
    normalized_end: int
    extraction_identity: ExtractionIdentity


@dataclass(frozen=True, slots=True)
class LocatorProvenance:
    """One locator's independent link to its exact document revision/extractor."""

    locator: SourceLocator
    extraction_identity: ExtractionIdentity
    original_start: int
    original_end: int
    normalized_start: int
    normalized_end: int


@dataclass(frozen=True, slots=True)
class EvidenceProvenance:
    """Ordered provenance links for one evidence item; links are never coalesced."""

    tenant_id: str
    evidence_id: str
    source_identity: SourceIdentity
    revision_identity: RevisionIdentity
    locators: tuple[LocatorProvenance, ...]


class LocatorEncoder(Protocol):
    """Provisional deterministic encoding seam; not a shared canonical codec."""

    def encode(self, locator: SourceLocator) -> bytes: ...


class ProvisionalJsonLocatorEncoder:
    """Local deterministic JSON encoding for pilot use only; no decode contract."""

    def encode(self, locator: SourceLocator) -> bytes:
        _shape(locator)
        value = {
            "tenant_id": locator.tenant_id,
            "source_identity": locator.source_identity.value,
            "revision_identity": locator.revision_identity.value,
            "target": locator.target.value,
            "page_id": locator.page_id,
            "page_index": locator.page_index,
            "target_id": locator.target_id,
            "offset_space": locator.offset_space.value,
            "text_start": locator.text_start,
            "text_end": locator.text_end,
        }
        try:
            return json.dumps(value, ensure_ascii=False, sort_keys=True,
                              separators=(",", ":"), allow_nan=False).encode("utf-8", errors="strict")
        except (TypeError, ValueError, UnicodeEncodeError) as error:
            raise _error(LocatorDiagnosticCode.MALFORMED_LOCATOR,
                         "Locator cannot be encoded by the provisional JSON encoder.", locator) from error


def validate_locator(locator: SourceLocator, revision: SourceRevision) -> ResolvedLocator:
    """Validate exact tenant/revision and resolve offsets in both M1.1 spaces."""

    _shape(locator)
    if type(revision) is not SourceRevision:
        raise _error(LocatorDiagnosticCode.MALFORMED_EXTRACTION,
                     "A typed source revision is required to resolve a locator.", locator)
    if locator.tenant_id != revision.tenant_id:
        raise _error(LocatorDiagnosticCode.CROSS_TENANT,
                     "Locator tenant does not match the exact source revision.", locator)
    if (locator.source_identity != revision.source_identity
            or locator.revision_identity != revision.revision_identity):
        raise _error(LocatorDiagnosticCode.CROSS_REVISION,
                     "Locator is bound to a different source or exact revision.", locator)
    try:
        normalized = revision.extraction
        validate_normalized_extraction(normalized)
    except Exception as error:
        raise _error(LocatorDiagnosticCode.MALFORMED_EXTRACTION,
                     "Source revision contains malformed extraction or normalization maps.", locator) from error

    original_page = _find_page(normalized.source_result.pages, locator)
    normalized_page = _find_page(normalized.result.pages, locator)
    mapped_page = _find_page(normalized.pages, locator)
    if original_page is None or normalized_page is None or mapped_page is None:
        raise _error(LocatorDiagnosticCode.STALE_LOCATOR,
                     "Page identifier/index is absent from this exact extraction revision.", locator)

    if locator.target is LocatorTarget.PAGE:
        if locator.target_id is not None or locator.text_start is not None or locator.text_end is not None:
            raise _error(LocatorDiagnosticCode.MALFORMED_LOCATOR,
                         "Page locator cannot include a target ID or text offsets.", locator)
        original_span = (0, len(original_page.text))
        normalized_span = (0, len(normalized_page.text))
    else:
        if locator.text_start is None or locator.text_end is None:
            raise _error(LocatorDiagnosticCode.INVALID_BOUNDARY,
                         "Region and text-block locators require a half-open text span.", locator)
        start, end = locator.text_start, locator.text_end
        text = original_page.text if locator.offset_space is OffsetSpace.ORIGINAL else normalized_page.text
        if type(start) is not int or type(end) is not int or start < 0 or end <= start or end > len(text):
            raise _error(LocatorDiagnosticCode.INVALID_BOUNDARY,
                         "Locator span is empty, malformed, or outside the page text.", locator)
        items = (original_page.regions if locator.target is LocatorTarget.REGION
                 and locator.offset_space is OffsetSpace.ORIGINAL else
                 normalized_page.regions if locator.target is LocatorTarget.REGION else
                 original_page.blocks if locator.offset_space is OffsetSpace.ORIGINAL else normalized_page.blocks)
        get_id = (lambda item: item.region_id) if locator.target is LocatorTarget.REGION else (lambda item: item.block_id)
        if locator.target_id is None:
            matches = [item for item in items if start >= item.text_start and end <= item.text_end]
            if len(matches) > 1:
                raise _error(LocatorDiagnosticCode.AMBIGUOUS_LOCATOR,
                             "Span-only locator is contained by multiple overlapping targets.", locator)
        elif not isinstance(locator.target_id, str) or not locator.target_id:
            raise _error(LocatorDiagnosticCode.MALFORMED_LOCATOR,
                         "Target ID must be a non-empty string when supplied.", locator)
        else:
            matches = [item for item in items if get_id(item) == locator.target_id]
        if not matches:
            raise _error(LocatorDiagnosticCode.STALE_LOCATOR,
                         "Region or text-block identifier is absent from this exact page revision.", locator)
        if len(matches) != 1:
            raise _error(LocatorDiagnosticCode.AMBIGUOUS_LOCATOR,
                         "Target identifier resolves to multiple extraction spans.", locator)
        target = matches[0]
        target_start, target_end = target.text_start, target.text_end
        if start < target_start or end > target_end:
            raise _error(LocatorDiagnosticCode.INVALID_BOUNDARY,
                         "Locator span extends outside its named region or text block.", locator)
        try:
            if locator.offset_space is OffsetSpace.ORIGINAL:
                original_span = (start, end)
                normalized_span = mapped_page.offset_map.map_original_span(start, end)
            else:
                normalized_span = (start, end)
                original_span = mapped_page.offset_map.map_normalized_span(start, end)
        except NormalizationError as error:
            raise _error(LocatorDiagnosticCode.INVALID_BOUNDARY,
                         "Locator span cannot be mapped through the page normalization boundaries.", locator) from error

    return ResolvedLocator(locator, *original_span, *normalized_span,
                           revision.extraction_identity)


def make_evidence_provenance(*, evidence_id: str, tenant_id: str,
                             revision: SourceRevision,
                             locators: tuple[SourceLocator, ...]) -> EvidenceProvenance:
    """Validate each locator and retain a one-to-one provenance link for each."""

    if not isinstance(evidence_id, str) or not evidence_id or evidence_id.strip() != evidence_id:
        raise _error(LocatorDiagnosticCode.PROVENANCE_MISMATCH,
                     "Evidence identifier must be a non-empty string.")
    if type(revision) is not SourceRevision:
        raise _error(LocatorDiagnosticCode.MALFORMED_EXTRACTION,
                     "A typed source revision is required for evidence provenance.")
    if tenant_id != revision.tenant_id:
        raise _error(LocatorDiagnosticCode.CROSS_TENANT,
                     "Evidence tenant does not match its parent source revision.")
    if type(locators) is not tuple or not locators:
        raise _error(LocatorDiagnosticCode.PROVENANCE_MISMATCH,
                     "Evidence provenance requires a non-empty tuple of locators.")
    links = []
    for locator in locators:
        resolved = validate_locator(locator, revision)
        links.append(LocatorProvenance(locator, resolved.extraction_identity,
                                       resolved.original_start, resolved.original_end,
                                       resolved.normalized_start, resolved.normalized_end))
    return EvidenceProvenance(tenant_id, evidence_id, revision.source_identity,
                              revision.revision_identity, tuple(links))


def validate_evidence_provenance(value: EvidenceProvenance,
                                 revision: SourceRevision) -> None:
    """Re-resolve all links and reject missing, stale, or inconsistent provenance."""

    if type(value) is not EvidenceProvenance or type(revision) is not SourceRevision:
        raise _error(LocatorDiagnosticCode.PROVENANCE_MISMATCH,
                     "Typed evidence provenance and source revision are required.")
    if value.tenant_id != revision.tenant_id:
        raise _error(LocatorDiagnosticCode.CROSS_TENANT,
                     "Evidence provenance tenant does not match its source revision.")
    if (not isinstance(value.evidence_id, str) or not value.evidence_id
            or value.evidence_id.strip() != value.evidence_id
            or value.source_identity != revision.source_identity
            or value.revision_identity != revision.revision_identity or type(value.locators) is not tuple
            or not value.locators):
        raise _error(LocatorDiagnosticCode.PROVENANCE_MISMATCH,
                     "Evidence provenance is missing or bound to a different source revision.")
    for link in value.locators:
        if type(link) is not LocatorProvenance:
            raise _error(LocatorDiagnosticCode.PROVENANCE_MISMATCH,
                         "Evidence provenance contains a malformed locator link.")
        resolved = validate_locator(link.locator, revision)
        expected = (resolved.extraction_identity, resolved.original_start, resolved.original_end,
                    resolved.normalized_start, resolved.normalized_end)
        actual = (link.extraction_identity, link.original_start, link.original_end,
                  link.normalized_start, link.normalized_end)
        if actual != expected:
            raise _error(LocatorDiagnosticCode.PROVENANCE_MISMATCH,
                         "Locator provenance disagrees with the exact extraction and normalization maps.",
                         link.locator)


def _find_page(pages: tuple, locator: SourceLocator):
    matches = [page for page in pages
               if page.page_id == locator.page_id and page.page_index == locator.page_index]
    if len(matches) > 1:
        raise _error(LocatorDiagnosticCode.AMBIGUOUS_LOCATOR,
                     "Page ID/index pair resolves to multiple extraction pages.", locator)
    return matches[0] if matches else None


def _shape(locator: SourceLocator) -> None:
    if type(locator) is not SourceLocator:
        raise _error(LocatorDiagnosticCode.MALFORMED_LOCATOR,
                     "A typed immutable source locator is required.")
    if (not isinstance(locator.tenant_id, str) or not locator.tenant_id
            or type(locator.source_identity) is not SourceIdentity
            or not isinstance(locator.source_identity.value, str) or not locator.source_identity.value
            or type(locator.revision_identity) is not RevisionIdentity
            or not isinstance(locator.revision_identity.value, str) or not locator.revision_identity.value
            or type(locator.target) is not LocatorTarget
            or not isinstance(locator.page_id, str) or not locator.page_id
            or type(locator.page_index) is not int or locator.page_index < 0
            or type(locator.offset_space) is not OffsetSpace):
        raise _error(LocatorDiagnosticCode.MALFORMED_LOCATOR,
                     "Locator identity, target, page, or offset space is malformed.", locator)


def _error(code: LocatorDiagnosticCode, message: str,
           locator: SourceLocator | None = None) -> LocatorError:
    return LocatorError(LocatorDiagnostic(
        code, message,
        locator.tenant_id if type(locator) is SourceLocator and isinstance(locator.tenant_id, str) else None,
        locator.source_identity.value if type(locator) is SourceLocator and type(locator.source_identity) is SourceIdentity else None,
        locator.revision_identity.value if type(locator) is SourceLocator and type(locator.revision_identity) is RevisionIdentity else None,
    ))
