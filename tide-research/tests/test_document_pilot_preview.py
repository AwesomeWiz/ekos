from dataclasses import replace
from hashlib import sha256

from tide.document_pilot import (
    AuthorizationAction, AuthorizationBoundary, AuthorizationContext, AuthorizationOutcome,
    CitationIdentity, CitationRecord, CitationResolver, CitationStatus, DerivativeIdentity,
    DerivativeLocator, DerivativeRecord, ExtractionIdentity, ExtractionStatus,
    InMemoryAuditSink, InMemoryLineageRepository, InMemorySourceRevisionRepository,
    LineageParent, LocatorMapping, LocatorTarget, MappingStatus, OriginalAuthorizationReference,
    PageContent, PolicyDecision, PreviewDiagnosticCode, PreviewRequest, PreviewRequestMetadata,
    PreviewService, PreviewStatus, RevisionIdentity, SourceIdentity, SourceLocator, SourceRevision,
    TextBlock, TextRegion, make_extraction_result, normalize_extraction,
)
from tide.document_pilot.source_revisions import (
    RevisionDiagnostic, RevisionDiagnosticCode as SourceRevisionDiagnosticCode, SourceRevisionError,
)

TENANT = "tenant-a"
SOURCE = SourceIdentity("source-a")
CONTEXT = AuthorizationContext(TENANT, "person-a", "preview-context-1", "policy-v1")


def revision(revision_id="revision-1"):
    content = b"pilot source bytes"
    text = "preview secret excerpt"
    page = PageContent("page-1", 0, text, (TextRegion("region-1", 0, len(text)),),
                       blocks=(TextBlock("block-1", 0, 0, len(text)),))
    extracted = make_extraction_result(input_digest=sha256(content).hexdigest(),
        extractor_id="extractor", extractor_version="1", status=ExtractionStatus.COMPLETE,
        pages=(page,))
    normalized = normalize_extraction(extracted)
    return SourceRevision(TENANT, "system", "instance", "native", SOURCE,
        RevisionIdentity(revision_id), content, sha256(content).hexdigest(),
        ExtractionIdentity("extractor", "1", extracted.input_digest, extracted.output_digest),
        (), normalized)


class Policy:
    adapter_id = "preview-policy"
    adapter_version = "pilot-v1"

    def __init__(self):
        self.version = "policy-v1"
        self.denied_actions = set()
        self.denied_lineage = False
        self.fail = False
        self.requests = []

    def evaluate(self, request):
        self.requests.append(request)
        if self.fail:
            raise RuntimeError("private policy detail")
        if request.action in self.denied_actions:
            return PolicyDecision(AuthorizationOutcome.DENY, "revoked", self.version)
        if self.denied_lineage and request.lineage:
            return PolicyDecision(AuthorizationOutcome.DENY, "parent_revoked", self.version)
        return PolicyDecision(AuthorizationOutcome.ALLOW, "permitted", self.version)


def setup(policy=None, *, source_revision=None, source_repo=None):
    item = source_revision or revision()
    repo = source_repo or InMemorySourceRevisionRepository()
    if source_repo is None:
        repo.put(tenant_id=TENANT, revision=item)
    lineage = InMemoryLineageRepository(repo)
    audit = InMemoryAuditSink()
    policy = policy or Policy()
    auth = AuthorizationBoundary(adapter=policy, audit_sink=audit)
    citations = CitationResolver(source_revisions=repo, lineage_repository=lineage,
                                 authorization=auth)
    preview = PreviewService(authorization=auth, citation_resolver=citations)
    return item, repo, lineage, audit, policy, auth, citations, preview


def citation(item, *, cite_id="citation-1", derivative=None, derivative_locator=None,
             parents=(), locator=None):
    locator = locator or SourceLocator(TENANT, SOURCE, item.revision_identity,
        LocatorTarget.TEXT_BLOCK, "page-1", 0, "block-1", text_start=0,
        text_end=len(item.extraction.source_result.pages[0].text))
    return CitationRecord(TENANT, CitationIdentity(cite_id), SOURCE, item.revision_identity,
        item.extraction_identity, locator, derivative, derivative_locator, tuple(parents),
        "2026-12-20T00:00:00Z", "answer-service")


def request_for(cite, *, request_id="preview-req-1", original_id="answer-auth-9"):
    return PreviewRequest(TENANT, cite.source_identity, cite.revision_identity,
        cite.citation_identity, cite.extraction_identity, cite.locator,
        cite.derivative_identity, cite.derivative_locator, cite.parent_lineage,
        PreviewRequestMetadata(request_id, "2026-12-20T10:00:00Z",
            OriginalAuthorizationReference(original_id, "policy-at-answer")))


def derivative_citation(item, *, derivative_id="derivative-1"):
    parent = LineageParent(TENANT, SOURCE, item.revision_identity, item.extraction_identity)
    derivative = DerivativeIdentity(derivative_id)
    dloc = DerivativeLocator(TENANT, derivative, "derived-block-1")
    sloc = citation(item).locator
    mapping = LocatorMapping(parent, MappingStatus.PRESERVED, dloc, sloc)
    record = DerivativeRecord(TENANT, derivative, SOURCE, item.revision_identity,
        item.extraction_identity, (parent,), "text-extract", (), "tool", "1", None,
        (item.content_digest,), "derivative-output", "2026-12-20T00:00:00Z", "system",
        (mapping,))
    cite = citation(item, derivative=derivative, derivative_locator=dloc, parents=(parent,))
    return cite, record, parent


def test_authorized_preview_is_bound_to_exact_citation_and_reauthorizes_each_resource():
    item, _, _, audit, policy, _, _, service = setup()
    cite = citation(item)
    # Model the original answer generation and retain its decision only as correlation metadata.
    generated = service.citation_resolver.resolve(context=CONTEXT, citation=cite)
    original_decision_id = audit.records[-1].decision_id
    request = request_for(cite, original_id=original_decision_id)
    result = service.preview(context=CONTEXT, request=request, citation=cite)
    assert generated.status is CitationStatus.RESOLVED
    assert result.status is PreviewStatus.RESOLVED
    assert result.excerpt == "preview secret excerpt"
    assert result.session.revision_identity == item.revision_identity
    assert result.session.original_authorization.decision_id == original_decision_id
    assert result.session.evaluated_policy_version == "policy-v1"
    actions = [entry.action for entry in audit.records]
    assert actions.count(AuthorizationAction.PREVIEW) == 2
    assert actions.count(AuthorizationAction.READ_SOURCE_REVISION) >= 2
    assert len(policy.requests) >= 6


def test_revoked_source_after_answer_generation_denies_without_leakage():
    item, _, _, audit, policy, _, citations, service = setup()
    cite = citation(item)
    assert citations.resolve(context=CONTEXT, citation=cite).status is CitationStatus.RESOLVED
    original_id = audit.records[-1].decision_id
    policy.denied_actions.add(AuthorizationAction.READ_SOURCE_REVISION)
    result = service.preview(context=CONTEXT, request=request_for(cite, original_id=original_id), citation=cite)
    assert result.status is PreviewStatus.DENIED
    assert result.session is None and result.excerpt is None
    assert "preview secret excerpt" not in repr(result)


def test_withdrawn_parent_or_derivative_access_denies_preview():
    item, _, lineage, _, policy, _, _, service = setup()
    cite, record, _ = derivative_citation(item)
    lineage.put(tenant_id=TENANT, record=record)
    request = request_for(cite)
    policy.denied_lineage = True
    parent_denied = service.preview(context=CONTEXT, request=request, citation=cite)
    assert parent_denied.status is PreviewStatus.DENIED and parent_denied.excerpt is None
    assert "preview secret excerpt" not in repr(parent_denied)

    policy.denied_lineage = False
    policy.denied_actions.add(AuthorizationAction.READ_DERIVATIVE)
    derivative_denied = service.preview(context=CONTEXT, request=request, citation=cite)
    assert derivative_denied.status is PreviewStatus.DENIED and derivative_denied.excerpt is None


def test_policy_version_change_is_reevaluated_and_pinned_by_new_session():
    item, _, _, _, policy, _, _, service = setup()
    cite = citation(item)
    request = request_for(cite)
    policy.version = "policy-v2"
    context = replace(CONTEXT, policy_version="policy-v2")
    result = service.preview(context=context, request=request, citation=cite)
    assert result.status is PreviewStatus.RESOLVED
    assert result.session.evaluated_policy_version == "policy-v2"


def test_missing_adapter_and_policy_error_fail_closed():
    item = revision()
    # Missing adapter is represented by the same boundary with no policy implementation.
    _, _, lineage, audit, _, _, _, _ = setup(source_revision=item)
    from tide.document_pilot import AuthorizationBoundary, CitationResolver, InMemoryAuditSink
    missing_audit = InMemoryAuditSink()
    auth = AuthorizationBoundary(adapter=None, audit_sink=missing_audit)
    resolver = CitationResolver(source_revisions=InMemorySourceRevisionRepository(),
                                lineage_repository=lineage, authorization=auth)
    # Empty repository is safe too; authorization is rejected before it is read.
    service = PreviewService(authorization=auth, citation_resolver=resolver)
    cite = citation(item)
    result = service.preview(context=CONTEXT, request=request_for(cite), citation=cite)
    assert result.status is PreviewStatus.DENIED and result.excerpt is None

    policy = Policy()
    policy.fail = True
    _, _, _, _, _, _, _, broken = setup(policy)
    failed = broken.preview(context=CONTEXT, request=request_for(cite), citation=cite)
    assert failed.status is PreviewStatus.INDETERMINATE and failed.excerpt is None
    assert "private policy detail" not in repr(failed)


def test_tenant_or_resource_replay_and_wrong_citation_revision_are_rejected():
    item, _, _, _, _, _, _, service = setup()
    cite = citation(item)
    valid = service.preview(context=CONTEXT, request=request_for(cite), citation=cite)
    assert valid.status is PreviewStatus.RESOLVED
    cross_context = replace(CONTEXT, tenant_id="tenant-b")
    cross = service.preview_session(context=cross_context, session=valid.session, citation=cite)
    assert cross.status is PreviewStatus.DENIED and cross.excerpt is None

    changed_citation = replace(cite, citation_identity=CitationIdentity("citation-other"))
    replay = service.preview_session(context=CONTEXT, session=valid.session, citation=changed_citation)
    assert replay.status is PreviewStatus.INVALID and replay.excerpt is None

    wrong_revision = replace(cite, revision_identity=RevisionIdentity("revision-new"),
                             locator=replace(cite.locator, revision_identity=RevisionIdentity("revision-new")))
    mismatch = service.preview(context=CONTEXT, request=request_for(cite), citation=wrong_revision)
    assert mismatch.status is PreviewStatus.INVALID and mismatch.excerpt is None


def test_stale_locator_and_unavailable_exact_revision_never_disclose():
    item, _, _, _, _, _, _, service = setup()
    stale_locator = replace(citation(item).locator, target_id="missing-block")
    stale_cite = citation(item, locator=stale_locator)
    stale = service.preview(context=CONTEXT, request=request_for(stale_cite), citation=stale_cite)
    assert stale.status is PreviewStatus.INVALID and stale.excerpt is None
    assert "preview secret excerpt" not in repr(stale)

    class Unavailable:
        def get(self, **_kwargs):
            diagnostic = RevisionDiagnostic(SourceRevisionDiagnosticCode.REVISION_NOT_FOUND,
                                            "not available")
            raise SourceRevisionError(diagnostic)

        def has_source(self, **_kwargs):
            return True

    auth = service.authorization
    resolver = CitationResolver(source_revisions=Unavailable(), lineage_repository=service.citation_resolver.lineage_repository,
                                authorization=auth)
    unavailable_service = PreviewService(authorization=auth, citation_resolver=resolver)
    unavailable = unavailable_service.preview(context=CONTEXT,
        request=request_for(citation(item)), citation=citation(item))
    assert unavailable.status is PreviewStatus.INVALID and unavailable.excerpt is None


def test_denial_audit_metadata_is_deterministic_and_contains_no_source_content():
    item, _, _, audit, policy, _, _, service = setup()
    policy.denied_actions.add(AuthorizationAction.PREVIEW)
    cite = citation(item)
    request = request_for(cite)
    first = service.preview(context=CONTEXT, request=request, citation=cite)
    second = service.preview(context=CONTEXT, request=request, citation=cite)
    assert first.status is second.status is PreviewStatus.DENIED
    assert first.excerpt is second.excerpt is None
    records = audit.records
    matching = [entry for entry in records if entry.action is AuthorizationAction.PREVIEW]
    assert len(matching) == 2  # One fail-closed preview decision per rejected request.
    assert matching[0].resource == matching[1].resource
    assert matching[0].tenant_id == matching[1].tenant_id == TENANT
    assert matching[0].adapter_version == matching[1].adapter_version == "pilot-v1"
    assert "preview secret excerpt" not in repr(records)
