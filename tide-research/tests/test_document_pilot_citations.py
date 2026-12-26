from dataclasses import replace
from hashlib import sha256

from tide.document_pilot import (
    AuthorizationAction, AuthorizationBoundary, AuthorizationContext, AuthorizationOutcome,
    CitationDiagnosticCode, CitationIdentity, CitationRecord, CitationResolver,
    CitationStatus, DerivativeIdentity, DerivativeLocator, DerivativeRecord,
    ExtractionIdentity, ExtractionStatus, InMemoryAuditSink, InMemoryLineageRepository,
    InMemorySourceRevisionRepository, LineageParent, LocatorMapping, LocatorTarget,
    MappingStatus, PageContent, PolicyDecision, RevisionIdentity, SourceIdentity,
    SourceLocator, SourceRevision, TextBlock, TextRegion, make_extraction_result,
    normalize_extraction,
)

TENANT = "tenant-a"
SOURCE = SourceIdentity("source-a")
CONTEXT = AuthorizationContext(TENANT, "subject-a", "ctx-1", "policy-v1")


def make_revision(revision="r1", *, source=SOURCE, tenant=TENANT, text="alpha beta",
                  regions=None, blocks=None):
    content = f"bytes-{revision}".encode()
    regions = regions if regions is not None else (TextRegion("region-1", 0, len(text)),)
    blocks = blocks if blocks is not None else (TextBlock("block-1", 0, 0, len(text)),)
    page = PageContent("page-1", 0, text, tuple(regions), "1", tuple(blocks))
    extracted = make_extraction_result(input_digest=sha256(content).hexdigest(),
        extractor_id="extractor", extractor_version="v1", status=ExtractionStatus.COMPLETE,
        pages=(page,))
    normalized = normalize_extraction(extracted)
    return SourceRevision(tenant, "test", "instance", "native", source,
        RevisionIdentity(revision), content, sha256(content).hexdigest(),
        ExtractionIdentity("extractor", "v1", extracted.input_digest, extracted.output_digest),
        (), normalized)


class Adapter:
    adapter_id = "citation-test-policy"
    adapter_version = "1"

    def __init__(self, deny_action=None, fail=False):
        self.deny_action, self.fail, self.requests = deny_action, fail, []

    def evaluate(self, request):
        self.requests.append(request)
        if self.fail:
            raise RuntimeError("sensitive policy error details")
        if self.deny_action is request.action:
            return PolicyDecision(AuthorizationOutcome.DENY, "not_permitted",
                                  request.context.policy_version)
        return PolicyDecision(AuthorizationOutcome.ALLOW, "permitted", request.context.policy_version)


def make_stack(*, revisions=(), adapter=None):
    sources = InMemorySourceRevisionRepository()
    for revision in revisions:
        sources.put(tenant_id=revision.tenant_id, revision=revision)
    lineage = InMemoryLineageRepository(sources)
    audit = InMemoryAuditSink()
    policy = adapter or Adapter()
    authorization = AuthorizationBoundary(adapter=policy, audit_sink=audit)
    resolver = CitationResolver(source_revisions=sources, lineage_repository=lineage,
                                authorization=authorization)
    return sources, lineage, audit, policy, resolver


def make_citation(revision, *, citation_id="citation-1", locator=None,
                  derivative=None, derivative_locator=None, lineage=()):
    locator = locator or SourceLocator(revision.tenant_id, revision.source_identity,
        revision.revision_identity, LocatorTarget.TEXT_BLOCK, "page-1", 0, "block-1",
        text_start=0, text_end=len(revision.extraction.source_result.pages[0].text))
    return CitationRecord(revision.tenant_id, CitationIdentity(citation_id), revision.source_identity,
        revision.revision_identity, revision.extraction_identity, locator, derivative,
        derivative_locator, tuple(lineage), "2026-12-20T00:00:00Z", "pilot-user")


def test_valid_page_region_and_text_block_citations_return_exact_excerpts():
    revision = make_revision()
    _, _, _, _, resolver = make_stack(revisions=(revision,))
    block_result = resolver.resolve(context=CONTEXT, citation=make_citation(revision))
    assert block_result.status is CitationStatus.RESOLVED and block_result.excerpt == "alpha beta"
    page = SourceLocator(TENANT, SOURCE, revision.revision_identity, LocatorTarget.PAGE, "page-1", 0)
    region = SourceLocator(TENANT, SOURCE, revision.revision_identity, LocatorTarget.REGION,
                           "page-1", 0, "region-1", text_start=0, text_end=5)
    assert resolver.resolve(context=CONTEXT, citation=make_citation(revision, citation_id="page", locator=page)).excerpt == "alpha beta"
    assert resolver.resolve(context=CONTEXT, citation=make_citation(revision, citation_id="region", locator=region)).excerpt == "alpha"


def test_exact_revision_only_and_newer_revision_never_substitutes():
    old, newer = make_revision("r1", text="old text"), make_revision("r2", text="newer text")
    _, _, _, _, resolver = make_stack(revisions=(old, newer))
    result = resolver.resolve(context=CONTEXT, citation=make_citation(old))
    assert result.revision_identity == old.revision_identity and result.excerpt == "old text"
    stale = make_citation(old, citation_id="stale")
    stale = replace(stale, revision_identity=RevisionIdentity("r3"),
                    locator=replace(stale.locator, revision_identity=RevisionIdentity("r3")))
    missing = resolver.resolve(context=CONTEXT, citation=stale)
    assert missing.status is CitationStatus.INVALID
    assert missing.diagnostics[0].code is CitationDiagnosticCode.MISSING_REVISION
    assert missing.excerpt is None


def test_missing_source_locator_wrong_extraction_and_ambiguous_locator_are_distinct():
    revision = make_revision()
    _, _, _, _, resolver = make_stack(revisions=(revision,))
    unknown = make_revision(source=SourceIdentity("unknown-source"))
    missing_source = resolver.resolve(context=CONTEXT, citation=make_citation(unknown))
    assert missing_source.status is CitationStatus.MISSING
    assert missing_source.diagnostics[0].code is CitationDiagnosticCode.MISSING_SOURCE
    absent = SourceLocator(TENANT, SOURCE, revision.revision_identity, LocatorTarget.REGION,
                           "page-1", 0, "absent-region", text_start=0, text_end=3)
    missing_locator = resolver.resolve(context=CONTEXT, citation=make_citation(revision, locator=absent))
    assert missing_locator.diagnostics[0].code is CitationDiagnosticCode.MISSING_LOCATOR
    wrong = replace(make_citation(revision),
                    extraction_identity=ExtractionIdentity("other", "v9", "in", "out"))
    assert resolver.resolve(context=CONTEXT, citation=wrong).diagnostics[0].code is CitationDiagnosticCode.WRONG_EXTRACTION
    malformed = replace(make_citation(revision),
                        locator=replace(make_citation(revision).locator, tenant_id="tenant-b"))
    malformed_result = resolver.resolve(context=CONTEXT, citation=malformed)
    assert malformed_result.status is CitationStatus.INVALID
    assert malformed_result.source_identity is None and malformed_result.locator is None
    overlap = make_revision("overlap", regions=(TextRegion("wide", 0, 8), TextRegion("inner", 1, 5)))
    _, _, _, _, overlap_resolver = make_stack(revisions=(overlap,))
    ambiguous = SourceLocator(TENANT, SOURCE, overlap.revision_identity, LocatorTarget.REGION,
                              "page-1", 0, None, text_start=2, text_end=4)
    result = overlap_resolver.resolve(context=CONTEXT, citation=make_citation(overlap, locator=ambiguous))
    assert result.diagnostics[0].code is CitationDiagnosticCode.AMBIGUOUS_LOCATOR


def make_derivative(revision, derivative_id="d1", *, parents=None, mappings=(), input_digests=None):
    parent = LineageParent(TENANT, revision.source_identity, revision.revision_identity,
                           revision.extraction_identity)
    parents = tuple(parents or (parent,))
    return DerivativeRecord(TENANT, DerivativeIdentity(derivative_id), revision.source_identity,
        revision.revision_identity, revision.extraction_identity, parents, "extract", (), "tool", "v1",
        None, tuple(input_digests or (revision.content_digest for _ in parents)), "derivative-digest",
        "2026-12-20T00:00:00Z", "pilot", tuple(mappings))


def test_derivative_citation_requires_valid_exact_lineage_and_locator_mapping():
    revision = make_revision()
    parent = LineageParent(TENANT, SOURCE, revision.revision_identity, revision.extraction_identity)
    derivative_id = DerivativeIdentity("d1")
    derivative_locator = DerivativeLocator(TENANT, derivative_id, "derived-block-1")
    source_locator = make_citation(revision).locator
    mapping = LocatorMapping(parent, MappingStatus.PRESERVED, derivative_locator, source_locator)
    _, lineage, _, adapter, resolver = make_stack(revisions=(revision,))
    lineage.put(tenant_id=TENANT, record=make_derivative(revision, mappings=(mapping,)))
    citation = make_citation(revision, derivative=derivative_id,
                             derivative_locator=derivative_locator, lineage=(parent,))
    result = resolver.resolve(context=CONTEXT, citation=citation)
    assert result.status is CitationStatus.RESOLVED and result.excerpt == "alpha beta"
    assert result.parent_lineage == (parent,)
    assert any(request.action is AuthorizationAction.READ_DERIVATIVE for request in adapter.requests)
    assert adapter.requests[-1].lineage == (parent,)
    # Claimed relationships and unavailable mappings cannot be used to invent lineage.
    wrong_parent = replace(parent, revision_identity=RevisionIdentity("other"))
    mismatch = resolver.resolve(context=CONTEXT, citation=replace(citation, parent_lineage=(wrong_parent,)))
    assert mismatch.diagnostics[0].code is CitationDiagnosticCode.BROKEN_LINEAGE


def test_multiple_parent_lineage_is_explicit_and_broken_mapping_is_rejected():
    first = make_revision("r1")
    second = make_revision("r2", source=SourceIdentity("source-b"))
    p1 = LineageParent(TENANT, first.source_identity, first.revision_identity, first.extraction_identity)
    p2 = LineageParent(TENANT, second.source_identity, second.revision_identity, second.extraction_identity)
    derivative_id = DerivativeIdentity("multi")
    derivative_locator = DerivativeLocator(TENANT, derivative_id, "combined-block")
    mapping = LocatorMapping(p1, MappingStatus.PRESERVED, derivative_locator, make_citation(first).locator)
    _, lineage, _, _, resolver = make_stack(revisions=(first, second))
    multi = make_derivative(first, "multi", parents=(p1, p2), mappings=(mapping,),
                            input_digests=(first.content_digest, second.content_digest))
    lineage.put(tenant_id=TENANT, record=multi)
    citation = make_citation(first, derivative=derivative_id, derivative_locator=derivative_locator,
                             lineage=(p1, p2))
    result = resolver.resolve(context=CONTEXT, citation=citation)
    assert result.status is CitationStatus.RESOLVED and result.parent_lineage == (p1, p2)

    unavailable = replace(mapping, status=MappingStatus.UNAVAILABLE,
                           derivative_locator=None, source_locator=None,
                           limitation="Transformation has no source locator correspondence")
    _, unavailable_lineage, _, _, unavailable_resolver = make_stack(revisions=(first, second))
    unavailable_lineage.put(tenant_id=TENANT, record=make_derivative(
        first, "multi", parents=(p1, p2), mappings=(unavailable,),
        input_digests=(first.content_digest, second.content_digest)))
    unavailable_result = unavailable_resolver.resolve(context=CONTEXT, citation=citation)
    assert unavailable_result.status is CitationStatus.INVALID
    assert unavailable_result.diagnostics[0].code is CitationDiagnosticCode.UNAVAILABLE_MAPPING


def test_unauthorized_source_derivative_cross_tenant_and_policy_errors_disclose_nothing():
    revision = make_revision()
    citation = make_citation(revision)
    _, _, audit, _, resolver = make_stack(revisions=(revision,),
        adapter=Adapter(deny_action=AuthorizationAction.READ_SOURCE_REVISION))
    denied = resolver.resolve(context=CONTEXT, citation=citation)
    assert denied.status is CitationStatus.INACCESSIBLE and denied.excerpt is None
    assert denied.source_identity is None and denied.locator is None
    assert denied.diagnostics[0].code is CitationDiagnosticCode.AUTHORIZATION_DENIED
    assert "alpha beta" not in repr(denied) and "alpha beta" not in repr(audit.records)

    parent = LineageParent(TENANT, SOURCE, revision.revision_identity, revision.extraction_identity)
    derivative_id = DerivativeIdentity("d2")
    derivative_locator = DerivativeLocator(TENANT, derivative_id, "derived-block")
    mapping = LocatorMapping(parent, MappingStatus.PRESERVED, derivative_locator, citation.locator)
    sources, lineage, _, _, _ = make_stack(revisions=(revision,))
    lineage.put(tenant_id=TENANT, record=make_derivative(revision, "d2", mappings=(mapping,)))
    auth = AuthorizationBoundary(adapter=Adapter(deny_action=AuthorizationAction.READ_DERIVATIVE),
                                 audit_sink=InMemoryAuditSink())
    derivative_resolver = CitationResolver(source_revisions=sources, lineage_repository=lineage,
                                           authorization=auth)
    dc = make_citation(revision, derivative=derivative_id,
                       derivative_locator=derivative_locator, lineage=(parent,))
    denied_derivative = derivative_resolver.resolve(context=CONTEXT, citation=dc)
    assert denied_derivative.status is CitationStatus.INACCESSIBLE
    assert denied_derivative.excerpt is None and denied_derivative.source_identity is None

    cross = resolver.resolve(context=AuthorizationContext("tenant-b", "subject-a", "ctx", "policy-v1"),
                             citation=citation)
    assert cross.status is CitationStatus.INACCESSIBLE and cross.excerpt is None
    _, _, _, _, broken_resolver = make_stack(revisions=(revision,), adapter=Adapter(fail=True))
    failed = broken_resolver.resolve(context=CONTEXT, citation=citation)
    assert failed.status is CitationStatus.INACCESSIBLE and failed.excerpt is None
    assert failed.diagnostics[0].code is CitationDiagnosticCode.AUTHORIZATION_INDETERMINATE
    assert "sensitive policy error details" not in repr(failed)

    missing_context = resolver.resolve(context=None, citation=citation)
    assert missing_context.status is CitationStatus.INACCESSIBLE
    assert missing_context.excerpt is None and missing_context.source_identity is None


def test_citation_results_are_deterministic():
    revision = make_revision()
    _, _, _, _, resolver = make_stack(revisions=(revision,))
    citation = make_citation(revision)
    assert resolver.resolve(context=CONTEXT, citation=citation) == resolver.resolve(context=CONTEXT, citation=citation)
