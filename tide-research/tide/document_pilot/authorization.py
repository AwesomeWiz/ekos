"""Policy-neutral, fail-closed authorization boundary for the document pilot.

This replaceable interface does not define production policy semantics or grants.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from threading import RLock
from typing import Protocol

from .lineage import DerivativeIdentity, LineageParent
from .source_revisions import ExtractionIdentity, RevisionIdentity, SourceIdentity


class AuthorizationAction(str, Enum):
    INGEST = "document_ingestion"
    READ_SOURCE_REVISION = "source_revision_access"
    READ_DERIVATIVE = "derivative_access"
    TRAVERSE_LINEAGE = "lineage_traversal"
    RESOLVE_CITATION = "citation_resolution"
    PREVIEW = "document_preview"


class ResourceKind(str, Enum):
    INGESTION = "ingestion"
    SOURCE_REVISION = "source_revision"
    DERIVATIVE = "derivative"
    LINEAGE = "lineage"
    CITATION = "citation"
    PREVIEW = "preview"


class AuthorizationOutcome(str, Enum):
    ALLOW = "allow"
    DENY = "deny"
    INDETERMINATE = "indeterminate"


@dataclass(frozen=True, slots=True)
class AuthorizationContext:
    """Explicit caller supplied context; the adapter must establish its trust."""
    tenant_id: str
    subject_id: str
    context_id: str
    policy_version: str


@dataclass(frozen=True, slots=True)
class ResourceIdentity:
    """Exact resource identity, with typed source/revision/derivative references."""
    tenant_id: str
    kind: ResourceKind
    resource_id: str
    source_identity: SourceIdentity | None = None
    revision_identity: RevisionIdentity | None = None
    extraction_identity: ExtractionIdentity | None = None
    derivative_identity: DerivativeIdentity | None = None


@dataclass(frozen=True, slots=True)
class PolicyDecision:
    outcome: AuthorizationOutcome
    reason_code: str
    evaluated_policy_version: str | None = None


@dataclass(frozen=True, slots=True)
class AuthorizationRequest:
    context: AuthorizationContext
    resource: ResourceIdentity
    action: AuthorizationAction
    lineage: tuple[LineageParent, ...]


class PolicyAdapter(Protocol):
    adapter_id: str
    adapter_version: str

    def evaluate(self, request: AuthorizationRequest) -> PolicyDecision: ...


@dataclass(frozen=True, slots=True)
class AuthorizationAuditRecord:
    decision_id: str
    resource: ResourceIdentity | None
    tenant_id: str | None
    action: AuthorizationAction | None
    adapter_id: str | None
    adapter_version: str | None
    outcome: AuthorizationOutcome
    reason_code: str
    lineage: tuple[LineageParent, ...]
    evaluation_metadata: tuple[tuple[str, str], ...]


class AuditSink(Protocol):
    def record(self, record: AuthorizationAuditRecord) -> None: ...


class InMemoryAuditSink:
    """Process-local pilot audit sink. Records identities and outcomes, never content."""
    def __init__(self) -> None:
        self._records: list[AuthorizationAuditRecord] = []
        self._lock = RLock()

    def record(self, record: AuthorizationAuditRecord) -> None:
        if type(record) is not AuthorizationAuditRecord:
            raise TypeError("Typed authorization audit record required")
        with self._lock:
            self._records.append(record)

    @property
    def records(self) -> tuple[AuthorizationAuditRecord, ...]:
        with self._lock:
            return tuple(self._records)


@dataclass(frozen=True, slots=True)
class AuthorizationResult:
    outcome: AuthorizationOutcome
    allowed: bool
    reason_code: str
    audit: AuthorizationAuditRecord
    audit_recorded: bool


class AuthorizationBoundary:
    """Isolated adapter seam. Missing, malformed, stale, and failed policy denies."""
    def __init__(self, *, adapter: PolicyAdapter | None, audit_sink: AuditSink,
                 decision_id_factory=None) -> None:
        self.adapter = adapter
        self.audit_sink = audit_sink
        self._decision_id_factory = decision_id_factory or _LocalDecisionIds()

    def authorize(self, *, context: AuthorizationContext | None, resource: ResourceIdentity,
                  action: AuthorizationAction, lineage: tuple[LineageParent, ...] = ()) -> AuthorizationResult:
        valid_resource = type(resource) is ResourceIdentity and _valid_resource(resource)
        valid_action = type(action) is AuthorizationAction
        valid_context = type(context) is AuthorizationContext and _valid_context(context)
        tenant = resource.tenant_id if type(resource) is ResourceIdentity and _nonempty(resource.tenant_id) else None
        if not valid_resource:
            result = self._finish(resource=None, tenant=tenant, action=action if valid_action else None,
                                  lineage=(), outcome=AuthorizationOutcome.DENY,
                                  reason="ambiguous_or_malformed_resource")
            return result
        normalized_lineage = lineage if _valid_lineage(lineage, resource.tenant_id) else None
        if not valid_action or normalized_lineage is None:
            return self._finish(resource=resource, tenant=resource.tenant_id,
                                action=action if valid_action else None, lineage=(),
                                outcome=AuthorizationOutcome.DENY,
                                reason="ambiguous_or_malformed_request")
        if not valid_context:
            return self._finish(resource=resource, tenant=resource.tenant_id, action=action,
                                lineage=lineage, outcome=AuthorizationOutcome.DENY,
                                reason="missing_or_malformed_context")
        if context.tenant_id != resource.tenant_id:
            return self._finish(resource=resource, tenant=resource.tenant_id, action=action,
                                lineage=lineage, outcome=AuthorizationOutcome.DENY,
                                reason="cross_tenant")
        if not _action_matches(resource.kind, action):
            return self._finish(resource=resource, tenant=resource.tenant_id, action=action,
                                lineage=lineage, outcome=AuthorizationOutcome.DENY,
                                reason="resource_action_mismatch")
        if self.adapter is None:
            return self._finish(resource=resource, tenant=resource.tenant_id, action=action,
                                lineage=lineage, outcome=AuthorizationOutcome.DENY,
                                reason="policy_adapter_missing")
        adapter_id = getattr(self.adapter, "adapter_id", None)
        adapter_version = getattr(self.adapter, "adapter_version", None)
        if not _nonempty(adapter_id) or not _nonempty(adapter_version):
            return self._finish(resource=resource, tenant=resource.tenant_id, action=action,
                                lineage=lineage, outcome=AuthorizationOutcome.INDETERMINATE,
                                reason="policy_adapter_identity_invalid")
        try:
            decision = self.adapter.evaluate(AuthorizationRequest(context, resource, action, lineage))
        except Exception:
            return self._finish(resource=resource, tenant=resource.tenant_id, action=action,
                                lineage=lineage, adapter_id=adapter_id, adapter_version=adapter_version,
                                outcome=AuthorizationOutcome.INDETERMINATE, reason="policy_evaluation_error")
        if (type(decision) is not PolicyDecision or type(decision.outcome) is not AuthorizationOutcome
                or not _valid_reason(decision.reason_code)
                or not _nonempty(decision.evaluated_policy_version)):
            return self._finish(resource=resource, tenant=resource.tenant_id, action=action,
                                lineage=lineage, adapter_id=adapter_id, adapter_version=adapter_version,
                                outcome=AuthorizationOutcome.INDETERMINATE, reason="malformed_policy_decision")
        if decision.evaluated_policy_version != context.policy_version:
            return self._finish(resource=resource, tenant=resource.tenant_id, action=action,
                                lineage=lineage, adapter_id=adapter_id, adapter_version=adapter_version,
                                outcome=AuthorizationOutcome.INDETERMINATE, reason="policy_view_mismatch",
                                context=context)
        return self._finish(resource=resource, tenant=resource.tenant_id, action=action,
                            lineage=lineage, adapter_id=adapter_id, adapter_version=adapter_version,
                            outcome=decision.outcome, reason=decision.reason_code, context=context)

    def authorize_ingestion(self, *, context, resource):
        return self.authorize(context=context, resource=resource, action=AuthorizationAction.INGEST)

    def authorize_source_revision(self, *, context, resource):
        return self.authorize(context=context, resource=resource,
                              action=AuthorizationAction.READ_SOURCE_REVISION)

    def authorize_derivative(self, *, context, resource, lineage):
        return self.authorize(context=context, resource=resource,
                              action=AuthorizationAction.READ_DERIVATIVE, lineage=lineage)

    def authorize_lineage(self, *, context, resource, lineage):
        return self.authorize(context=context, resource=resource,
                              action=AuthorizationAction.TRAVERSE_LINEAGE, lineage=lineage)

    def authorize_citation(self, *, context, resource, lineage=()):
        return self.authorize(context=context, resource=resource,
                              action=AuthorizationAction.RESOLVE_CITATION, lineage=lineage)

    def authorize_preview(self, *, context, resource, lineage=()):
        return self.authorize(context=context, resource=resource,
                              action=AuthorizationAction.PREVIEW, lineage=lineage)

    def _finish(self, *, resource, tenant, action, lineage, outcome, reason,
                adapter_id=None, adapter_version=None, context=None):
        try:
            decision_id = self._decision_id_factory()
            if not _nonempty(decision_id):
                raise ValueError("Invalid decision identifier")
        except Exception:
            decision_id = "decision-id-unavailable"
            outcome, reason = AuthorizationOutcome.DENY, "audit_identity_error"
        metadata = ()
        if context is not None:
            metadata = (("context_id", context.context_id),
                        ("context_policy_version", context.policy_version),
                        ("lineage_parent_count", str(len(lineage))))
        entry = AuthorizationAuditRecord(decision_id, resource, tenant, action, adapter_id,
                                          adapter_version, outcome, reason, lineage, metadata)
        try:
            self.audit_sink.record(entry)
            audit_recorded = True
        except Exception:
            # A decision that cannot be audited is not an authorization grant.
            entry = AuthorizationAuditRecord(decision_id, resource, tenant, action, adapter_id,
                                             adapter_version, AuthorizationOutcome.DENY,
                                             "audit_write_failed", lineage, metadata)
            outcome = AuthorizationOutcome.DENY
            audit_recorded = False
        return AuthorizationResult(outcome, outcome is AuthorizationOutcome.ALLOW,
                                   entry.reason_code, entry, audit_recorded)


class _LocalDecisionIds:
    def __init__(self):
        self._next = 0
        self._lock = RLock()

    def __call__(self):
        with self._lock:
            self._next += 1
            return f"document-pilot-decision-{self._next}"


def _nonempty(value):
    return isinstance(value, str) and bool(value) and value.strip() == value and not any(ord(c) < 32 for c in value)


def _valid_context(context):
    return all(_nonempty(x) for x in (context.tenant_id, context.subject_id,
                                      context.context_id, context.policy_version))


def _valid_resource(resource):
    if not (_nonempty(resource.tenant_id) and _nonempty(resource.resource_id)
            and type(resource.kind) is ResourceKind):
        return False
    source_pair = resource.source_identity is not None and resource.revision_identity is not None
    partial_source = (resource.source_identity is None) != (resource.revision_identity is None)
    if partial_source or (resource.extraction_identity is not None and not source_pair):
        return False
    if resource.source_identity is not None and type(resource.source_identity) is not SourceIdentity:
        return False
    if resource.source_identity is not None and not _nonempty(resource.source_identity.value):
        return False
    if resource.revision_identity is not None and type(resource.revision_identity) is not RevisionIdentity:
        return False
    if resource.revision_identity is not None and not _nonempty(resource.revision_identity.value):
        return False
    if resource.extraction_identity is not None and type(resource.extraction_identity) is not ExtractionIdentity:
        return False
    if resource.extraction_identity is not None and not all(_nonempty(value) for value in (
            resource.extraction_identity.extractor_id, resource.extraction_identity.extractor_version,
            resource.extraction_identity.input_digest, resource.extraction_identity.output_digest)):
        return False
    if resource.derivative_identity is not None and type(resource.derivative_identity) is not DerivativeIdentity:
        return False
    if resource.derivative_identity is not None and not _nonempty(resource.derivative_identity.value):
        return False
    if resource.kind is ResourceKind.SOURCE_REVISION:
        return source_pair and resource.derivative_identity is None
    if resource.kind in (ResourceKind.DERIVATIVE, ResourceKind.LINEAGE):
        return resource.derivative_identity is not None
    if resource.kind in (ResourceKind.CITATION, ResourceKind.PREVIEW):
        return (source_pair != (resource.derivative_identity is not None))
    return resource.kind is ResourceKind.INGESTION and not source_pair and resource.derivative_identity is None


def _action_matches(kind, action):
    expected = {
        ResourceKind.INGESTION: AuthorizationAction.INGEST,
        ResourceKind.SOURCE_REVISION: AuthorizationAction.READ_SOURCE_REVISION,
        ResourceKind.DERIVATIVE: AuthorizationAction.READ_DERIVATIVE,
        ResourceKind.LINEAGE: AuthorizationAction.TRAVERSE_LINEAGE,
        ResourceKind.CITATION: AuthorizationAction.RESOLVE_CITATION,
        ResourceKind.PREVIEW: AuthorizationAction.PREVIEW,
    }
    return expected.get(kind) is action


def _valid_lineage(lineage, tenant):
    return (type(lineage) is tuple and all(type(parent) is LineageParent
            and parent.tenant_id == tenant and type(parent.source_identity) is SourceIdentity
            and type(parent.revision_identity) is RevisionIdentity
            and type(parent.extraction_identity) is ExtractionIdentity
            and _nonempty(parent.source_identity.value) and _nonempty(parent.revision_identity.value)
            and all(_nonempty(value) for value in (parent.extraction_identity.extractor_id,
                parent.extraction_identity.extractor_version, parent.extraction_identity.input_digest,
                parent.extraction_identity.output_digest))
            and (parent.derivative_identity is None or type(parent.derivative_identity) is DerivativeIdentity)
            and (parent.derivative_identity is None or _nonempty(parent.derivative_identity.value))
            for parent in lineage))


def _valid_reason(value):
    return (_nonempty(value) and len(value) <= 96
            and all(c.isascii() and (c.isalnum() or c in "._-") for c in value))
