"""Preview sessions with per-request authorization rechecks for the document pilot."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from threading import Lock

from .authorization import (
    AuthorizationBoundary, AuthorizationContext, AuthorizationOutcome,
    ResourceIdentity, ResourceKind,
)
from .citations import CitationIdentity, CitationRecord, CitationResolver, CitationStatus
from .lineage import DerivativeIdentity, DerivativeLocator, LineageParent
from .locators import SourceLocator
from .source_revisions import ExtractionIdentity, RevisionIdentity, SourceIdentity


@dataclass(frozen=True, slots=True)
class OriginalAuthorizationReference:
    """Correlation reference only; it is never treated as current authorization."""
    decision_id: str
    policy_version: str


@dataclass(frozen=True, slots=True)
class PreviewRequestMetadata:
    request_id: str
    requested_at: str
    original_authorization: OriginalAuthorizationReference


@dataclass(frozen=True, slots=True)
class PreviewRequest:
    tenant_id: str
    source_identity: SourceIdentity
    revision_identity: RevisionIdentity
    citation_identity: CitationIdentity
    extraction_identity: ExtractionIdentity
    locator: SourceLocator
    derivative_identity: DerivativeIdentity | None
    derivative_locator: DerivativeLocator | None
    parent_lineage: tuple[LineageParent, ...]
    metadata: PreviewRequestMetadata


@dataclass(frozen=True, slots=True)
class PreviewSession:
    """Immutable authorization-time binding for a single exact-resource preview."""
    session_id: str
    tenant_id: str
    subject_id: str
    source_identity: SourceIdentity
    revision_identity: RevisionIdentity
    citation_identity: CitationIdentity
    extraction_identity: ExtractionIdentity
    locator: SourceLocator
    derivative_identity: DerivativeIdentity | None
    derivative_locator: DerivativeLocator | None
    parent_lineage: tuple[LineageParent, ...]
    original_authorization: OriginalAuthorizationReference
    request_id: str
    requested_at: str
    evaluated_policy_version: str


class PreviewStatus(str, Enum):
    RESOLVED = "resolved"
    DENIED = "denied"
    INDETERMINATE = "indeterminate"
    INVALID = "invalid"


class PreviewDiagnosticCode(str, Enum):
    INVALID_REQUEST = "invalid_request"
    REQUEST_RESOURCE_MISMATCH = "request_resource_mismatch"
    SESSION_REPLAY_MISMATCH = "session_replay_mismatch"
    AUTHORIZATION_DENIED = "authorization_denied"
    AUTHORIZATION_INDETERMINATE = "authorization_indeterminate"
    CITATION_UNAVAILABLE = "citation_unavailable"
    AUDIT_UNAVAILABLE = "audit_unavailable"


@dataclass(frozen=True, slots=True)
class PreviewDiagnostic:
    code: PreviewDiagnosticCode
    message: str


@dataclass(frozen=True, slots=True)
class PreviewResult:
    status: PreviewStatus
    session: PreviewSession | None = None
    excerpt: str | None = None
    diagnostics: tuple[PreviewDiagnostic, ...] = ()


class PreviewService:
    """Reauthorize exact resources before producing each preview result."""

    def __init__(self, *, authorization: AuthorizationBoundary,
                 citation_resolver: CitationResolver, session_id_factory=None) -> None:
        self.authorization = authorization
        self.citation_resolver = citation_resolver
        self._session_id_factory = session_id_factory or _LocalSessionIds()

    def preview(self, *, context: AuthorizationContext | None, request: PreviewRequest,
                citation: CitationRecord) -> PreviewResult:
        if not _valid_request(request) or not _valid_citation_binding(request, citation):
            return _failure(PreviewStatus.INVALID, PreviewDiagnosticCode.REQUEST_RESOURCE_MISMATCH,
                            "Preview request does not match one exact citation resource.")
        # Early preview check prevents even internal citation resolution without preview permission.
        initial = self._reauthorize(context, request)
        if initial is not None:
            return initial

        citation_result = self.citation_resolver.resolve(context=context, citation=citation)
        if citation_result.status is CitationStatus.INACCESSIBLE:
            code = (PreviewDiagnosticCode.AUTHORIZATION_INDETERMINATE
                    if citation_result.diagnostics and citation_result.diagnostics[0].code.value
                    == "authorization_indeterminate" else PreviewDiagnosticCode.AUTHORIZATION_DENIED)
            return _failure(PreviewStatus.INDETERMINATE if code is PreviewDiagnosticCode.AUTHORIZATION_INDETERMINATE
                            else PreviewStatus.DENIED, code,
                            "Preview authorization was not definitive.")
        if citation_result.status is not CitationStatus.RESOLVED or citation_result.excerpt is None:
            return _failure(PreviewStatus.INVALID, PreviewDiagnosticCode.CITATION_UNAVAILABLE,
                            "The exact citation is invalid or unavailable.")

        # Recheck at the pilot release boundary after exact citation resolution.
        final = self._reauthorize(context, request)
        if final is not None:
            return final
        try:
            session_id = self._session_id_factory()
        except Exception:
            return _failure(PreviewStatus.DENIED, PreviewDiagnosticCode.AUDIT_UNAVAILABLE,
                            "Preview could not create a safely identified session.")
        if not _nonempty(session_id):
            return _failure(PreviewStatus.DENIED, PreviewDiagnosticCode.AUDIT_UNAVAILABLE,
                            "Preview could not create a safely identified session.")
        session = PreviewSession(
            session_id, request.tenant_id, context.subject_id, request.source_identity,
            request.revision_identity, request.citation_identity, request.extraction_identity,
            request.locator, request.derivative_identity, request.derivative_locator,
            request.parent_lineage, request.metadata.original_authorization,
            request.metadata.request_id, request.metadata.requested_at, context.policy_version,
        )
        return PreviewResult(PreviewStatus.RESOLVED, session, citation_result.excerpt, ())

    def preview_session(self, *, context: AuthorizationContext | None, session: PreviewSession,
                        citation: CitationRecord) -> PreviewResult:
        """Reopen a prior session only for its exact binding, then authorize afresh."""
        if type(session) is not PreviewSession or not _valid_session(session):
            return _failure(PreviewStatus.INVALID, PreviewDiagnosticCode.SESSION_REPLAY_MISMATCH,
                            "Preview session is invalid.")
        request = PreviewRequest(
            session.tenant_id, session.source_identity, session.revision_identity,
            session.citation_identity, session.extraction_identity, session.locator,
            session.derivative_identity, session.derivative_locator, session.parent_lineage,
            PreviewRequestMetadata(session.request_id, session.requested_at,
                                   session.original_authorization),
        )
        if (type(context) is not AuthorizationContext or context.tenant_id != session.tenant_id
                or context.subject_id != session.subject_id):
            # Re-evaluate the session-bound resource for an auditable fail-closed replay rejection.
            self._reauthorize(context, request)
            return _failure(PreviewStatus.DENIED, PreviewDiagnosticCode.SESSION_REPLAY_MISMATCH,
                            "Preview session does not match this tenant and subject.")
        if not _valid_citation_binding(request, citation):
            # Evaluate the original exact binding, never the replayed replacement resource.
            self._reauthorize(context, request)
            return _failure(PreviewStatus.INVALID, PreviewDiagnosticCode.SESSION_REPLAY_MISMATCH,
                            "Preview session is bound to a different exact citation resource.")
        return self.preview(context=context, request=request, citation=citation)

    def _reauthorize(self, context, request):
        preview_resource = ResourceIdentity(
            request.tenant_id, ResourceKind.PREVIEW, request.metadata.request_id,
            request.source_identity, request.revision_identity, request.extraction_identity,
        )
        checks = [self.authorization.authorize_preview(context=context, resource=preview_resource)]
        source_resource = ResourceIdentity(
            request.tenant_id, ResourceKind.SOURCE_REVISION, request.revision_identity.value,
            request.source_identity, request.revision_identity, request.extraction_identity,
        )
        checks.append(self.authorization.authorize_source_revision(context=context, resource=source_resource))
        if request.derivative_identity is not None:
            derivative_resource = ResourceIdentity(
                request.tenant_id, ResourceKind.DERIVATIVE, request.derivative_identity.value,
                request.source_identity, request.revision_identity, request.extraction_identity,
                request.derivative_identity,
            )
            checks.append(self.authorization.authorize_derivative(
                context=context, resource=derivative_resource, lineage=request.parent_lineage))
            lineage_resource = ResourceIdentity(
                request.tenant_id, ResourceKind.LINEAGE, request.derivative_identity.value,
                derivative_identity=request.derivative_identity,
            )
            checks.append(self.authorization.authorize_lineage(
                context=context, resource=lineage_resource, lineage=request.parent_lineage))
        if any(not result.audit_recorded for result in checks):
            return _failure(PreviewStatus.DENIED, PreviewDiagnosticCode.AUDIT_UNAVAILABLE,
                            "Preview authorization could not be audited.")
        if any(result.outcome is AuthorizationOutcome.INDETERMINATE for result in checks):
            return _failure(PreviewStatus.INDETERMINATE,
                            PreviewDiagnosticCode.AUTHORIZATION_INDETERMINATE,
                            "Preview authorization was not definitive.")
        if any(not result.allowed for result in checks):
            return _failure(PreviewStatus.DENIED, PreviewDiagnosticCode.AUTHORIZATION_DENIED,
                            "Preview authorization was denied.")
        return None


class _LocalSessionIds:
    def __init__(self):
        self._next = 0
        self._lock = Lock()

    def __call__(self):
        with self._lock:
            self._next += 1
            return f"document-pilot-preview-{self._next}"


def _valid_request(request):
    return (type(request) is PreviewRequest and _nonempty(request.tenant_id)
            and type(request.source_identity) is SourceIdentity and _nonempty(request.source_identity.value)
            and type(request.revision_identity) is RevisionIdentity and _nonempty(request.revision_identity.value)
            and type(request.citation_identity) is CitationIdentity and _nonempty(request.citation_identity.value)
            and type(request.extraction_identity) is ExtractionIdentity
            and all(_nonempty(v) for v in (request.extraction_identity.extractor_id,
                request.extraction_identity.extractor_version, request.extraction_identity.input_digest,
                request.extraction_identity.output_digest))
            and type(request.locator) is SourceLocator
            and request.locator.tenant_id == request.tenant_id
            and request.locator.source_identity == request.source_identity
            and request.locator.revision_identity == request.revision_identity
            and type(request.parent_lineage) is tuple
            and type(request.metadata) is PreviewRequestMetadata
            and _nonempty(request.metadata.request_id) and _nonempty(request.metadata.requested_at)
            and type(request.metadata.original_authorization) is OriginalAuthorizationReference
            and _nonempty(request.metadata.original_authorization.decision_id)
            and _nonempty(request.metadata.original_authorization.policy_version)
            and ((request.derivative_identity is None and request.derivative_locator is None
                  and not request.parent_lineage)
                 or (type(request.derivative_identity) is DerivativeIdentity
                     and _nonempty(request.derivative_identity.value)
                     and type(request.derivative_locator) is DerivativeLocator
                     and request.derivative_locator.tenant_id == request.tenant_id
                     and request.derivative_locator.derivative_identity == request.derivative_identity
                     and _nonempty(request.derivative_locator.locator_id)
                     and bool(request.parent_lineage)
                     and all(type(parent) is LineageParent and parent.tenant_id == request.tenant_id
                             for parent in request.parent_lineage))))


def _valid_session(session):
    request = PreviewRequest(session.tenant_id, session.source_identity, session.revision_identity,
        session.citation_identity, session.extraction_identity, session.locator,
        session.derivative_identity, session.derivative_locator, session.parent_lineage,
        PreviewRequestMetadata(session.request_id, session.requested_at, session.original_authorization))
    return (_nonempty(session.session_id) and _nonempty(session.subject_id)
            and _nonempty(session.evaluated_policy_version) and _valid_request(request))


def _valid_citation_binding(request, citation):
    return (type(citation) is CitationRecord and request.tenant_id == citation.tenant_id
            and request.citation_identity == citation.citation_identity
            and request.source_identity == citation.source_identity
            and request.revision_identity == citation.revision_identity
            and request.extraction_identity == citation.extraction_identity
            and request.locator == citation.locator
            and request.derivative_identity == citation.derivative_identity
            and request.derivative_locator == citation.derivative_locator
            and request.parent_lineage == citation.parent_lineage)


def _failure(status, code, message):
    return PreviewResult(status, None, None, (PreviewDiagnostic(code, message),))


def _nonempty(value):
    return isinstance(value, str) and bool(value) and value.strip() == value
