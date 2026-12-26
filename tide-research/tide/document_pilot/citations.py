"""Exact-revision citation records and authorized resolution for the pilot."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .authorization import (
    AuthorizationBoundary, AuthorizationContext, AuthorizationOutcome,
    ResourceIdentity, ResourceKind,
)
from .lineage import DerivativeIdentity, DerivativeLocator, LineageError, LineageParent, MappingStatus
from .locators import LocatorDiagnosticCode, LocatorError, LocatorTarget, SourceLocator, validate_locator
from .source_revisions import (
    ExtractionIdentity, RevisionIdentity, SourceIdentity, SourceRevisionError,
    SourceRevisionRepository,
)


@dataclass(frozen=True, slots=True)
class CitationIdentity:
    """Opaque citation token, distinct from source, revision, extraction and derivative IDs."""
    value: str


@dataclass(frozen=True, slots=True)
class CitationRecord:
    tenant_id: str
    citation_identity: CitationIdentity
    source_identity: SourceIdentity
    revision_identity: RevisionIdentity
    extraction_identity: ExtractionIdentity
    locator: SourceLocator
    derivative_identity: DerivativeIdentity | None
    derivative_locator: DerivativeLocator | None
    parent_lineage: tuple[LineageParent, ...]
    created_at: str
    created_by: str


class CitationStatus(str, Enum):
    RESOLVED = "resolved"
    MISSING = "missing"
    INVALID = "invalid"
    INACCESSIBLE = "inaccessible"


class CitationDiagnosticCode(str, Enum):
    INVALID_CITATION = "invalid_citation"
    MISSING_SOURCE = "missing_source"
    MISSING_REVISION = "missing_revision"
    MISSING_LOCATOR = "missing_locator"
    STALE_LOCATOR = "stale_locator"
    AMBIGUOUS_LOCATOR = "ambiguous_locator"
    WRONG_EXTRACTION = "wrong_extraction"
    BROKEN_LINEAGE = "broken_lineage"
    UNAVAILABLE_MAPPING = "unavailable_mapping"
    CROSS_TENANT = "cross_tenant"
    AUTHORIZATION_DENIED = "authorization_denied"
    AUTHORIZATION_INDETERMINATE = "authorization_indeterminate"


@dataclass(frozen=True, slots=True)
class CitationDiagnostic:
    code: CitationDiagnosticCode
    message: str


@dataclass(frozen=True, slots=True)
class CitationResult:
    citation_identity: CitationIdentity | None
    status: CitationStatus
    source_identity: SourceIdentity | None = None
    revision_identity: RevisionIdentity | None = None
    extraction_identity: ExtractionIdentity | None = None
    locator: SourceLocator | None = None
    derivative_identity: DerivativeIdentity | None = None
    parent_lineage: tuple[LineageParent, ...] = ()
    excerpt: str | None = None
    diagnostics: tuple[CitationDiagnostic, ...] = ()


class CitationResolver:
    """Resolve immutable citations without latest fallback and authorize before output."""

    def __init__(self, *, source_revisions: SourceRevisionRepository,
                 lineage_repository, authorization: AuthorizationBoundary) -> None:
        self.source_revisions = source_revisions
        self.lineage_repository = lineage_repository
        self.authorization = authorization

    def resolve(self, *, context: AuthorizationContext | None,
                citation: CitationRecord) -> CitationResult:
        if not _valid_citation(citation):
            return _result(citation if type(citation) is CitationRecord else None,
                           CitationStatus.INVALID, CitationDiagnosticCode.INVALID_CITATION,
                           "Citation identity or exact references are malformed.", include_metadata=False)

        # Authenticate the citation and every referenced content resource before lookup
        # results, excerpts, or source metadata can be returned.
        citation_resource = ResourceIdentity(
            citation.tenant_id, ResourceKind.CITATION, citation.citation_identity.value,
            citation.source_identity, citation.revision_identity, citation.extraction_identity,
        )
        checks = [self.authorization.authorize_citation(
            context=context, resource=citation_resource, lineage=citation.parent_lineage)]
        source_resource = ResourceIdentity(
            citation.tenant_id, ResourceKind.SOURCE_REVISION, citation.revision_identity.value,
            citation.source_identity, citation.revision_identity, citation.extraction_identity,
        )
        checks.append(self.authorization.authorize_source_revision(context=context, resource=source_resource))
        if citation.derivative_identity is not None:
            derivative_resource = ResourceIdentity(
                citation.tenant_id, ResourceKind.DERIVATIVE, citation.derivative_identity.value,
                citation.source_identity, citation.revision_identity, citation.extraction_identity,
                citation.derivative_identity,
            )
            checks.append(self.authorization.authorize_derivative(
                context=context, resource=derivative_resource, lineage=citation.parent_lineage))
        for decision in checks:
            if not decision.allowed:
                code = (CitationDiagnosticCode.AUTHORIZATION_INDETERMINATE
                        if decision.outcome is AuthorizationOutcome.INDETERMINATE
                        else CitationDiagnosticCode.AUTHORIZATION_DENIED)
                return _result(citation, CitationStatus.INACCESSIBLE, code,
                               "Citation is unavailable under the current authorization decision.")

        try:
            revision = self.source_revisions.get(
                tenant_id=citation.tenant_id, source_identity=citation.source_identity,
                revision_identity=citation.revision_identity)
        except SourceRevisionError as error:
            if error.diagnostic.code.value == "cross_tenant_access":
                return _result(citation, CitationStatus.INACCESSIBLE, CitationDiagnosticCode.CROSS_TENANT,
                               "Citation is unavailable.")
            has_source = getattr(self.source_revisions, "has_source", None)
            exists = bool(has_source(tenant_id=citation.tenant_id,
                                     source_identity=citation.source_identity)) if has_source else False
            if exists:
                return _result(citation, CitationStatus.INVALID, CitationDiagnosticCode.MISSING_REVISION,
                               "The exact cited revision is unavailable; no newer revision was substituted.")
            return _result(citation, CitationStatus.MISSING, CitationDiagnosticCode.MISSING_SOURCE,
                           "The exact cited source is unavailable.")
        except Exception:
            return _result(citation, CitationStatus.INVALID, CitationDiagnosticCode.INVALID_CITATION,
                           "Citation resolution is unavailable.")

        if revision.extraction_identity != citation.extraction_identity:
            return _result(citation, CitationStatus.INVALID, CitationDiagnosticCode.WRONG_EXTRACTION,
                           "Citation extraction identity does not match the exact source revision.")
        try:
            resolved = validate_locator(citation.locator, revision)
        except LocatorError as error:
            code = {
                LocatorDiagnosticCode.AMBIGUOUS_LOCATOR: CitationDiagnosticCode.AMBIGUOUS_LOCATOR,
                LocatorDiagnosticCode.STALE_LOCATOR: CitationDiagnosticCode.MISSING_LOCATOR,
                LocatorDiagnosticCode.CROSS_TENANT: CitationDiagnosticCode.CROSS_TENANT,
                LocatorDiagnosticCode.CROSS_REVISION: CitationDiagnosticCode.MISSING_REVISION,
            }.get(error.diagnostic.code, CitationDiagnosticCode.STALE_LOCATOR)
            status = CitationStatus.INACCESSIBLE if code is CitationDiagnosticCode.CROSS_TENANT else CitationStatus.INVALID
            return _result(citation, status, code, "Citation locator is invalid for the exact source revision.")
        except Exception:
            return _result(citation, CitationStatus.INVALID, CitationDiagnosticCode.STALE_LOCATOR,
                           "Citation locator is invalid for the exact source revision.")

        if citation.derivative_identity is not None:
            lineage_error = self._validate_derivative(citation)
            if lineage_error is not None:
                return _result(citation, CitationStatus.INVALID, lineage_error[0], lineage_error[1])

        page = next((page for page in revision.extraction.source_result.pages
                     if page.page_id == citation.locator.page_id
                     and page.page_index == citation.locator.page_index), None)
        if page is None:
            return _result(citation, CitationStatus.INVALID, CitationDiagnosticCode.MISSING_LOCATOR,
                           "Citation page is absent from the exact extraction.")
        excerpt = page.text[resolved.original_start:resolved.original_end]
        return CitationResult(citation.citation_identity, CitationStatus.RESOLVED,
                              citation.source_identity, citation.revision_identity,
                              citation.extraction_identity, citation.locator,
                              citation.derivative_identity, citation.parent_lineage, excerpt, ())

    def _validate_derivative(self, citation):
        try:
            derivative = self.lineage_repository.get(
                tenant_id=citation.tenant_id, derivative_identity=citation.derivative_identity)
            # Traversal checks all declared derivative-parent links and returns a stable path.
            self.lineage_repository.traverse(
                tenant_id=citation.tenant_id, derivative_identity=citation.derivative_identity)
        except Exception:
            return (CitationDiagnosticCode.BROKEN_LINEAGE,
                    "Derivative lineage is unavailable or inconsistent.")
        if derivative.parents != citation.parent_lineage:
            return (CitationDiagnosticCode.BROKEN_LINEAGE,
                    "Citation lineage does not match the exact derivative record.")
        if citation.derivative_locator.derivative_identity != citation.derivative_identity:
            return (CitationDiagnosticCode.BROKEN_LINEAGE,
                    "Derivative locator is bound to a different derivative.")
        for mapping in derivative.locator_mappings:
            if mapping.parent not in citation.parent_lineage:
                continue
            if (mapping.status is MappingStatus.UNAVAILABLE
                    and mapping.parent.source_identity == citation.source_identity
                    and mapping.parent.revision_identity == citation.revision_identity):
                return (CitationDiagnosticCode.UNAVAILABLE_MAPPING,
                        "The transformation does not preserve this source locator mapping.")
            if (mapping.status is MappingStatus.PRESERVED
                    and mapping.parent.source_identity == citation.source_identity
                    and mapping.parent.revision_identity == citation.revision_identity
                    and mapping.source_locator == citation.locator
                    and mapping.derivative_locator == citation.derivative_locator):
                return None
        return (CitationDiagnosticCode.BROKEN_LINEAGE,
                "No validated mapping links this derivative locator to the exact source locator.")


def _valid_citation(value):
    if type(value) is not CitationRecord:
        return False
    if (not _nonempty(value.tenant_id) or type(value.citation_identity) is not CitationIdentity
            or not _nonempty(value.citation_identity.value)
            or type(value.source_identity) is not SourceIdentity or not _nonempty(value.source_identity.value)
            or type(value.revision_identity) is not RevisionIdentity or not _nonempty(value.revision_identity.value)
            or type(value.extraction_identity) is not ExtractionIdentity
            or not all(_nonempty(v) for v in (value.extraction_identity.extractor_id,
                value.extraction_identity.extractor_version, value.extraction_identity.input_digest,
                value.extraction_identity.output_digest))
            or type(value.locator) is not SourceLocator
            or value.locator.tenant_id != value.tenant_id
            or value.locator.source_identity != value.source_identity
            or value.locator.revision_identity != value.revision_identity
            or not _nonempty(value.created_at) or not _nonempty(value.created_by)
            or type(value.parent_lineage) is not tuple):
        return False
    if value.derivative_identity is None:
        return value.derivative_locator is None and not value.parent_lineage
    return (type(value.derivative_identity) is DerivativeIdentity
            and _nonempty(value.derivative_identity.value)
            and type(value.derivative_locator) is DerivativeLocator
            and value.derivative_locator.tenant_id == value.tenant_id
            and value.derivative_locator.derivative_identity == value.derivative_identity
            and _nonempty(value.derivative_locator.locator_id)
            and bool(value.parent_lineage)
            and all(type(p) is LineageParent and p.tenant_id == value.tenant_id for p in value.parent_lineage))


def _result(citation, status, code, message, *, include_metadata=True):
    # Authorization failures deliberately suppress all citation and source metadata.
    if status is CitationStatus.INACCESSIBLE:
        return CitationResult(citation.citation_identity if citation else None, status,
                              diagnostics=(CitationDiagnostic(code, message),))
    if not include_metadata:
        return CitationResult(citation.citation_identity if citation else None, status,
                              diagnostics=(CitationDiagnostic(code, message),))
    return CitationResult(citation.citation_identity if citation else None, status,
                          citation.source_identity if citation else None,
                          citation.revision_identity if citation else None,
                          citation.extraction_identity if citation else None,
                          citation.locator if citation else None,
                          citation.derivative_identity if citation else None,
                          citation.parent_lineage if citation else (), None,
                          (CitationDiagnostic(code, message),))


def _nonempty(value):
    return isinstance(value, str) and bool(value) and value.strip() == value
