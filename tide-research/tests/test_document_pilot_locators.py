"""M1.3 adversarial acceptance tests for exact-revision locators and provenance."""

from dataclasses import FrozenInstanceError, replace
from hashlib import sha256

import pytest

from tide.document_pilot import (
    ExtractionIdentity,
    ExtractionStatus,
    LocatorDiagnosticCode,
    LocatorError,
    LocatorTarget,
    OffsetSpace,
    PageContent,
    ProvisionalJsonLocatorEncoder,
    RevisionIdentity,
    SourceIdentity,
    SourceLocator,
    SourceRevision,
    TextBlock,
    TextRegion,
    make_evidence_provenance,
    make_extraction_result,
    normalize_extraction,
    validate_evidence_provenance,
    validate_locator,
)

ORIGINAL = "alpha\r\nsame same"


def revision(*, overlapping=False):
    raw = b"source revision bytes"
    spans = [TextRegion("alpha", 0, 5), TextRegion("newline", 5, 7),
             TextRegion("copy-a", 7, 11), TextRegion("copy-b", 12, 16)]
    if overlapping:
        spans.append(TextRegion("overlap", 8, 10))
        spans.sort(key=lambda region: (region.text_start, region.text_end, region.region_id))
    page = PageContent("page-1", 0, ORIGINAL, tuple(spans), "1",
                       (TextBlock("block-1", 0, 0, len(ORIGINAL)),))
    result = make_extraction_result(
        input_digest=sha256(raw).hexdigest(), extractor_id="pilot-parser",
        extractor_version="1", status=ExtractionStatus.COMPLETE, pages=(page,),
    )
    normalized = normalize_extraction(result)
    return SourceRevision(
        "tenant-a", "test-system", "test-instance", "native-1",
        SourceIdentity("test-source"), RevisionIdentity("rev-1"), raw,
        sha256(raw).hexdigest(),
        ExtractionIdentity(result.extractor_id, result.extractor_version,
                           result.input_digest, result.output_digest),
        (), normalized,
    )


def locator(rev, *, target=LocatorTarget.REGION, target_id="alpha", start=0, end=5,
            offset_space=OffsetSpace.ORIGINAL, tenant="tenant-a", source=None, revision_id=None,
            page_id="page-1", page_index=0):
    return SourceLocator(tenant, source or rev.source_identity,
                         revision_id or rev.revision_identity, target, page_id, page_index,
                         target_id, offset_space, start, end)


def assert_code(code, fn):
    with pytest.raises(LocatorError) as error:
        fn()
    assert error.value.diagnostic.code is code


def test_page_region_and_text_block_locators_resolve_exact_boundaries():
    rev = revision()
    page = validate_locator(SourceLocator("tenant-a", rev.source_identity, rev.revision_identity,
                                          LocatorTarget.PAGE, "page-1", 0), rev)
    region = validate_locator(locator(rev), rev)
    block = validate_locator(locator(rev, target=LocatorTarget.TEXT_BLOCK, target_id="block-1",
                                     start=0, end=len(ORIGINAL)), rev)

    assert (page.original_start, page.original_end) == (0, len(ORIGINAL))
    assert (page.normalized_start, page.normalized_end) == (0, len("alpha\nsame same"))
    assert (region.original_start, region.original_end) == (0, 5)
    assert (region.normalized_start, region.normalized_end) == (0, 5)
    assert (block.original_start, block.original_end) == (0, len(ORIGINAL))


@pytest.mark.parametrize("start,end", [(0, 0), (-1, 2), (2, 99), (4, 2)])
def test_empty_negative_and_out_of_range_spans_are_rejected(start, end):
    rev = revision()
    assert_code(LocatorDiagnosticCode.INVALID_BOUNDARY,
                lambda: validate_locator(locator(rev, start=start, end=end), rev))


def test_crlf_boundary_mapping_is_preserved_in_both_directions():
    rev = revision()
    original = validate_locator(locator(rev, target_id="newline", start=5, end=7), rev)
    normalized = validate_locator(locator(rev, target_id="newline", start=5, end=6,
                                          offset_space=OffsetSpace.NORMALIZED), rev)

    assert (original.original_start, original.original_end) == (5, 7)
    assert (original.normalized_start, original.normalized_end) == (5, 6)
    assert (normalized.original_start, normalized.original_end) == (5, 7)
    assert (normalized.normalized_start, normalized.normalized_end) == (5, 6)


def test_repeated_identical_text_has_distinct_region_provenance():
    rev = revision()
    first = validate_locator(locator(rev, target_id="copy-a", start=7, end=11), rev)
    second = validate_locator(locator(rev, target_id="copy-b", start=12, end=16), rev)

    assert rev.extraction.result.pages[0].text[first.normalized_start:first.normalized_end] == "same"
    assert rev.extraction.result.pages[0].text[second.normalized_start:second.normalized_end] == "same"
    evidence = make_evidence_provenance(evidence_id="ev-1", tenant_id="tenant-a", revision=rev,
                                        locators=(first.locator, second.locator))
    assert len(evidence.locators) == 2
    assert tuple(link.locator.target_id for link in evidence.locators) == ("copy-a", "copy-b")


def test_overlapping_span_only_region_locator_is_ambiguous_but_named_locator_is_valid():
    rev = revision(overlapping=True)
    assert_code(LocatorDiagnosticCode.AMBIGUOUS_LOCATOR,
                lambda: validate_locator(locator(rev, target_id=None, start=8, end=9), rev))
    named = validate_locator(locator(rev, target_id="copy-a", start=8, end=9), rev)
    assert (named.original_start, named.original_end) == (8, 9)


def test_missing_page_or_region_is_stale_for_exact_revision():
    rev = revision()
    assert_code(LocatorDiagnosticCode.STALE_LOCATOR,
                lambda: validate_locator(locator(rev, page_id="removed-page"), rev))
    assert_code(LocatorDiagnosticCode.STALE_LOCATOR,
                lambda: validate_locator(locator(rev, target_id="removed-region"), rev))


def test_wrong_revision_and_cross_tenant_are_explicit():
    rev = revision()
    assert_code(LocatorDiagnosticCode.CROSS_REVISION,
                lambda: validate_locator(locator(rev, revision_id=RevisionIdentity("rev-old")), rev))
    assert_code(LocatorDiagnosticCode.CROSS_TENANT,
                lambda: validate_locator(locator(rev, tenant="tenant-b"), rev))


def test_provenance_rejects_missing_or_inconsistent_parent_metadata():
    rev = revision()
    region = locator(rev)
    provenance = make_evidence_provenance(evidence_id="ev-1", tenant_id="tenant-a", revision=rev,
                                          locators=(region,))
    validate_evidence_provenance(provenance, rev)
    changed_link = replace(provenance.locators[0], normalized_end=provenance.locators[0].normalized_end + 1)
    inconsistent = replace(provenance, locators=(changed_link,))
    assert_code(LocatorDiagnosticCode.PROVENANCE_MISMATCH,
                lambda: validate_evidence_provenance(inconsistent, rev))
    assert_code(LocatorDiagnosticCode.PROVENANCE_MISMATCH,
                lambda: validate_evidence_provenance(replace(provenance, locators=()), rev))
    assert_code(LocatorDiagnosticCode.CROSS_TENANT,
                lambda: make_evidence_provenance(evidence_id="ev-1", tenant_id="tenant-b", revision=rev,
                                                 locators=(region,)))


def test_malformed_normalized_extraction_is_rejected_structurally():
    rev = revision()
    bad_map = replace(rev.extraction.pages[0].offset_map,
                      normalized_to_original=(0,))
    bad_page = replace(rev.extraction.pages[0], offset_map=bad_map)
    bad_extraction = replace(rev.extraction, pages=(bad_page,))
    malformed = replace(rev, extraction=bad_extraction)
    assert_code(LocatorDiagnosticCode.MALFORMED_EXTRACTION,
                lambda: validate_locator(locator(rev), malformed))


def test_provisional_encoder_is_deterministic_and_record_is_immutable():
    rev = revision()
    item = locator(rev)
    encoder = ProvisionalJsonLocatorEncoder()
    assert encoder.encode(item) == encoder.encode(item)
    assert b"\"revision_identity\":\"rev-1\"" in encoder.encode(item)
    with pytest.raises(FrozenInstanceError):
        item.page_id = "other"
