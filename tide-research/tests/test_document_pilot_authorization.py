from dataclasses import FrozenInstanceError

import pytest

from tide.document_pilot import (
    DerivativeIdentity, ExtractionIdentity, LineageParent, RevisionIdentity, SourceIdentity,
)
from tide.document_pilot.authorization import (
    AuthorizationAction, AuthorizationBoundary, AuthorizationContext,
    AuthorizationOutcome, InMemoryAuditSink, PolicyDecision, ResourceIdentity, ResourceKind,
)


TENANT = "tenant-a"
SUBJECT = "subject-a"
SOURCE = SourceIdentity("source-token")
REVISION = RevisionIdentity("revision-token")
EXTRACTION = ExtractionIdentity("extractor", "v1", "input-digest", "output-digest")
DERIVATIVE = DerivativeIdentity("derivative-token")
CONTEXT = AuthorizationContext(TENANT, SUBJECT, "request-17", "policy-v4")
SOURCE_RESOURCE = ResourceIdentity(TENANT, ResourceKind.SOURCE_REVISION, "source-resource",
                                   SOURCE, REVISION, EXTRACTION)
DERIVATIVE_RESOURCE = ResourceIdentity(TENANT, ResourceKind.DERIVATIVE, "derived-resource",
                                       SOURCE, REVISION, EXTRACTION, DERIVATIVE)
PARENT = LineageParent(TENANT, SOURCE, REVISION, EXTRACTION)
PARENT_DERIVATIVE = LineageParent(TENANT, SOURCE, REVISION, EXTRACTION, DerivativeIdentity("parent-d"))


class Adapter:
    adapter_id = "fixture-policy"
    adapter_version = "3"

    def __init__(self, outcome=AuthorizationOutcome.ALLOW, reason="granted"):
        self.outcome, self.reason = outcome, reason
        self.requests = []

    def evaluate(self, request):
        self.requests.append(request)
        return PolicyDecision(self.outcome, self.reason, request.context.policy_version)


def boundary(adapter=None, sink=None):
    return AuthorizationBoundary(adapter=adapter, audit_sink=sink or InMemoryAuditSink())


def test_explicit_allow_deny_and_indeterminate_are_structured_and_audited():
    for outcome, allowed in ((AuthorizationOutcome.ALLOW, True),
                             (AuthorizationOutcome.DENY, False),
                             (AuthorizationOutcome.INDETERMINATE, False)):
        sink = InMemoryAuditSink()
        result = boundary(Adapter(outcome), sink).authorize_source_revision(
            context=CONTEXT, resource=SOURCE_RESOURCE)
        assert result.outcome is outcome
        assert result.allowed is allowed
        assert result.audit.action is AuthorizationAction.READ_SOURCE_REVISION
        assert result.audit.adapter_id == "fixture-policy"
        assert result.audit.adapter_version == "3"
        assert result.audit.reason_code in ("granted", "denied", "indeterminate")
        assert sink.records == (result.audit,)


def test_missing_context_adapter_exception_and_malformed_result_fail_closed():
    result = boundary(Adapter()).authorize_source_revision(context=None, resource=SOURCE_RESOURCE)
    assert result.outcome is AuthorizationOutcome.DENY
    assert result.reason_code == "missing_or_malformed_context"

    missing = boundary().authorize_source_revision(context=CONTEXT, resource=SOURCE_RESOURCE)
    assert not missing.allowed and missing.reason_code == "policy_adapter_missing"

    class Broken(Adapter):
        def evaluate(self, _request):
            raise RuntimeError("private policy internals")

    failed = boundary(Broken()).authorize_source_revision(context=CONTEXT, resource=SOURCE_RESOURCE)
    assert failed.outcome is AuthorizationOutcome.INDETERMINATE and not failed.allowed
    assert failed.reason_code == "policy_evaluation_error"
    assert "private policy internals" not in repr(failed.audit)

    class Malformed(Adapter):
        def evaluate(self, _request):
            return {"allow": True}

    malformed = boundary(Malformed()).authorize_source_revision(context=CONTEXT, resource=SOURCE_RESOURCE)
    assert malformed.outcome is AuthorizationOutcome.INDETERMINATE and not malformed.allowed
    assert malformed.reason_code == "malformed_policy_decision"

    class StalePolicy(Adapter):
        def evaluate(self, request):
            return PolicyDecision(AuthorizationOutcome.ALLOW, "granted", "older-policy")

    stale = boundary(StalePolicy()).authorize_source_revision(context=CONTEXT, resource=SOURCE_RESOURCE)
    assert stale.outcome is AuthorizationOutcome.INDETERMINATE and not stale.allowed
    assert stale.reason_code == "policy_view_mismatch"


def test_audit_sink_failure_denies_and_marks_record_unpersisted():
    class BrokenSink:
        def record(self, _record):
            raise OSError("audit backend unavailable")

    result = boundary(Adapter(), BrokenSink()).authorize_source_revision(
        context=CONTEXT, resource=SOURCE_RESOURCE)
    assert result.outcome is AuthorizationOutcome.DENY
    assert result.reason_code == "audit_write_failed"
    assert not result.audit_recorded


def test_cross_tenant_ambiguous_resource_and_action_mismatch_deny_before_adapter():
    adapter = Adapter()
    auth = boundary(adapter)
    cross = auth.authorize_source_revision(
        context=AuthorizationContext("tenant-b", SUBJECT, "ctx", "pv"), resource=SOURCE_RESOURCE)
    assert cross.reason_code == "cross_tenant"
    malformed = ResourceIdentity(TENANT, ResourceKind.SOURCE_REVISION, "ambiguous", SOURCE)
    assert auth.authorize(context=CONTEXT, resource=malformed,
                          action=AuthorizationAction.READ_SOURCE_REVISION).reason_code == "ambiguous_or_malformed_resource"
    mismatch = auth.authorize(context=CONTEXT, resource=SOURCE_RESOURCE,
                              action=AuthorizationAction.PREVIEW)
    assert mismatch.reason_code == "resource_action_mismatch"
    assert adapter.requests == []


def test_derivative_is_independently_evaluated_and_parent_access_can_deny():
    adapter = Adapter(AuthorizationOutcome.ALLOW)
    auth = boundary(adapter)
    assert auth.authorize_source_revision(context=CONTEXT, resource=SOURCE_RESOURCE).allowed
    derivative = auth.authorize_derivative(context=CONTEXT, resource=DERIVATIVE_RESOURCE,
                                            lineage=(PARENT, PARENT_DERIVATIVE))
    assert derivative.allowed
    assert adapter.requests[-1].action is AuthorizationAction.READ_DERIVATIVE
    assert adapter.requests[-1].lineage == (PARENT, PARENT_DERIVATIVE)
    assert len(adapter.requests) == 2  # Separate decisions; no permission copy.

    class ParentRevoked(Adapter):
        def evaluate(self, request):
            self.requests.append(request)
            if any(p.source_identity == SOURCE for p in request.lineage):
                return PolicyDecision(AuthorizationOutcome.DENY, "parent_inaccessible",
                                      request.context.policy_version)
            return PolicyDecision(AuthorizationOutcome.ALLOW, "derived_allowed",
                                  request.context.policy_version)

    denied = boundary(ParentRevoked()).authorize_derivative(
        context=CONTEXT, resource=DERIVATIVE_RESOURCE, lineage=(PARENT, PARENT_DERIVATIVE))
    assert not denied.allowed and denied.reason_code == "parent_inaccessible"
    assert denied.audit.lineage == (PARENT, PARENT_DERIVATIVE)


@pytest.mark.parametrize("method,kind,identity", [
    ("authorize_ingestion", ResourceKind.INGESTION, {}),
    ("authorize_source_revision", ResourceKind.SOURCE_REVISION,
     {"source_identity": SOURCE, "revision_identity": REVISION, "extraction_identity": EXTRACTION}),
    ("authorize_derivative", ResourceKind.DERIVATIVE,
     {"source_identity": SOURCE, "revision_identity": REVISION, "extraction_identity": EXTRACTION,
      "derivative_identity": DERIVATIVE}),
    ("authorize_lineage", ResourceKind.LINEAGE, {"derivative_identity": DERIVATIVE}),
    ("authorize_citation", ResourceKind.CITATION,
     {"source_identity": SOURCE, "revision_identity": REVISION}),
    ("authorize_preview", ResourceKind.PREVIEW,
     {"derivative_identity": DERIVATIVE}),
])
def test_all_policy_neutral_operation_interfaces_dispatch_exact_action(method, kind, identity):
    adapter = Adapter()
    auth = boundary(adapter)
    resource = ResourceIdentity(TENANT, kind, f"resource-{kind.value}", **identity)
    kwargs = {"context": CONTEXT, "resource": resource}
    if method in ("authorize_derivative", "authorize_lineage"):
        kwargs["lineage"] = (PARENT,)
    result = getattr(auth, method)(**kwargs)
    assert result.allowed
    assert adapter.requests[-1].resource == resource


def test_multiple_parent_relationships_policy_version_and_audit_no_content_leakage():
    sink = InMemoryAuditSink()
    adapter = Adapter()
    auth = boundary(adapter, sink)
    second_parent = LineageParent(TENANT, SourceIdentity("source-2"),
                                  RevisionIdentity("revision-2"),
                                  ExtractionIdentity("extractor", "v1", "in-2", "out-2"))
    lineage = (PARENT, second_parent)
    first = auth.authorize_derivative(context=CONTEXT, resource=DERIVATIVE_RESOURCE, lineage=lineage)
    context_v5 = AuthorizationContext(TENANT, SUBJECT, "request-18", "policy-v5")
    second = auth.authorize_derivative(context=context_v5, resource=DERIVATIVE_RESOURCE, lineage=lineage)
    assert first.audit.decision_id != second.audit.decision_id
    assert first.audit.adapter_version == second.audit.adapter_version == "3"
    assert first.audit.lineage == lineage
    assert dict(second.audit.evaluation_metadata)["context_policy_version"] == "policy-v5"
    assert len(sink.records) == 2
    assert "parent bytes" not in repr(sink.records)
    with pytest.raises(FrozenInstanceError):
        first.audit.reason_code = "modified"
