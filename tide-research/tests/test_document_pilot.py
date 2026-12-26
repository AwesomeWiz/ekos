"""Acceptance checks for the experimental known-document extraction harness."""

from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest

from tide.document_pilot import (
    DiagnosticSeverity,
    ExtractionDiagnostic,
    ExpectedDocument,
    ExpectedPage,
    ExpectedRegion,
    ExtractionInput,
    ExtractionResult,
    ExtractionStatus,
    ExtractionValidationError,
    PageContent,
    TextRegion,
    TextBlock,
    Utf8TextExtractor,
    compute_output_digest,
    make_extraction_result,
    normalize_extraction,
    normalize_text,
    run_extraction,
    validate_against_expected,
    validate_normalized_extraction,
)


FIXTURE = Path(__file__).parents[1] / "tide" / "document_pilot" / "fixtures" / "known_two_page.txt"
DOCUMENT_BYTES = FIXTURE.read_bytes()
EXTRACTOR_ID = "pilot-marker-fixture"
EXTRACTOR_VERSION = "1.0"

# These are hand-authored expected values. The expected offsets are literal values,
# not values obtained by running MarkerFixtureExtractor.
EXPECTED = ExpectedDocument((
    ExpectedPage(
        "northstar-cover",
        0,
        "Northstar Deployment Guide\nOwner: Alpine Team\n",
        (
            ExpectedRegion("title", 0, 26, "Northstar Deployment Guide"),
            ExpectedRegion("owner", 27, 45, "Owner: Alpine Team"),
        ),
    ),
    ExpectedPage(
        "northstar-checklist",
        1,
        "Check amber indicator before opening valve.\nRecord the pressure reading after activation.\n",
        (
            ExpectedRegion("readiness", 0, 43, "Check amber indicator before opening valve."),
            ExpectedRegion("procedure", 44, 89, "Record the pressure reading after activation."),
        ),
    ),
))


class MarkerFixtureExtractor:
    """Tiny fixture-only adapter; this is not a general document parser."""

    def extract(self, request: ExtractionInput) -> ExtractionResult:
        if request.media_type != "text/x-ekos-marker-fixture":
            raise ValueError("Unsupported fixture media type")
        lines = request.document_bytes.decode("utf-8", errors="strict").splitlines()
        pages = []
        page_id = None
        page_regions = []
        region_id = None
        region_lines = []

        def finish_region():
            nonlocal region_id, region_lines
            if region_id is None:
                raise ValueError("Unexpected region close")
            page_regions.append((region_id, "\n".join(region_lines)))
            region_id, region_lines = None, []

        def finish_page():
            nonlocal page_id, page_regions
            if page_id is None or not page_regions:
                raise ValueError("Malformed or empty page")
            text_parts = []
            regions = []
            blocks = []
            for current_region, region_text in page_regions:
                if text_parts:
                    text_parts.append("\n")
                start = sum(len(part) for part in text_parts)
                text_parts.append(region_text)
                end = start + len(region_text)
                regions.append(TextRegion(current_region, start, end))
                blocks.append(TextBlock(current_region, len(blocks), start, end))
            text = "".join(text_parts) + "\n"
            pages.append(PageContent(page_id, len(pages), text, tuple(regions), str(len(pages) + 1), tuple(blocks)))
            page_id, page_regions = None, []

        for line in lines:
            if line.startswith("@@ page "):
                if region_id is not None:
                    raise ValueError("Page started inside a region")
                if page_id is not None:
                    finish_page()
                page_id = line.removeprefix("@@ page ")
            elif line.startswith("@@ region "):
                if page_id is None or region_id is not None:
                    raise ValueError("Unexpected region start")
                region_id = line.removeprefix("@@ region ")
            elif line == "@@ endregion":
                finish_region()
            elif region_id is not None:
                region_lines.append(line)
            elif line:
                raise ValueError("Fixture content outside a region")
        if region_id is not None:
            raise ValueError("Unclosed region")
        if page_id is not None:
            finish_page()
        return make_extraction_result(
            input_digest=sha256(request.document_bytes).hexdigest(),
            extractor_id=request.extractor_id,
            extractor_version=request.extractor_version,
            status=ExtractionStatus.COMPLETE,
            pages=tuple(pages),
        )


class FixedResultExtractor:
    def __init__(self, result):
        self.result = result

    def extract(self, _request):
        return self.result


def request(version=EXTRACTOR_VERSION):
    return ExtractionInput(DOCUMENT_BYTES, "text/x-ekos-marker-fixture", EXTRACTOR_ID, version)


def accepted_result():
    result = run_extraction(MarkerFixtureExtractor(), request())
    validate_against_expected(result, EXPECTED)
    return result


def changed_result(result, **changes):
    changed = replace(result, **changes)
    return replace(changed, output_digest=compute_output_digest(
        input_digest=changed.input_digest,
        extractor_id=changed.extractor_id,
        extractor_version=changed.extractor_version,
        status=changed.status,
        pages=changed.pages,
        warnings=changed.warnings,
        diagnostics=changed.diagnostics,
    ))


def test_known_document_extraction_matches_independently_authored_pages_regions_and_offsets():
    result = accepted_result()

    assert tuple((page.page_id, page.page_index, page.text) for page in result.pages) == tuple(
        (page.page_id, page.page_index, page.text) for page in EXPECTED.pages
    )
    assert tuple(
        (page.page_id, tuple((region.region_id, region.text_start, region.text_end) for region in page.regions))
        for page in result.pages
    ) == tuple(
        (page.page_id, tuple((region.region_id, region.text_start, region.text_end) for region in page.regions))
        for page in EXPECTED.pages
    )


def test_repeated_extraction_is_deterministic():
    first = run_extraction(MarkerFixtureExtractor(), request())
    second = run_extraction(MarkerFixtureExtractor(), request())

    assert first == second


def test_repeated_normalization_is_deterministic_and_digest_tracks_version():
    first = run_extraction(MarkerFixtureExtractor(), request("2.4.1"))
    second = run_extraction(MarkerFixtureExtractor(), request("2.4.1"))
    normalized_first = normalize_extraction(first)
    normalized_second = normalize_extraction(second)
    other_version = run_extraction(MarkerFixtureExtractor(), request("2.4.2"))

    assert normalized_first == normalized_second
    assert first.output_digest == second.output_digest
    assert first.output_digest != other_version.output_digest


def test_missing_page_is_rejected_even_when_adapter_reports_complete():
    result = accepted_result()
    incomplete = changed_result(result, pages=result.pages[:1])

    with pytest.raises(ExtractionValidationError, match="page set differs"):
        validate_against_expected(incomplete, EXPECTED)


def test_duplicate_page_identifier_is_rejected():
    result = accepted_result()
    duplicate = changed_result(result, pages=(result.pages[0], replace(result.pages[1], page_id=result.pages[0].page_id)))

    with pytest.raises(ExtractionValidationError, match="Duplicate page identifier"):
        run_extraction(FixedResultExtractor(duplicate), request())


def test_missing_expected_region_is_rejected():
    result = accepted_result()
    first = replace(result.pages[0], regions=result.pages[0].regions[:1])
    missing = changed_result(result, pages=(first, *result.pages[1:]))

    with pytest.raises(ExtractionValidationError, match="Region set differs"):
        validate_against_expected(missing, EXPECTED)


def test_duplicate_or_ambiguous_regions_are_rejected():
    result = accepted_result()
    first = result.pages[0]
    duplicate_id = replace(first, regions=(first.regions[0], first.regions[0]))
    duplicated_span = replace(first, regions=(first.regions[0], TextRegion("other", 0, 26)))

    with pytest.raises(ExtractionValidationError, match="Duplicate region identifier"):
        run_extraction(FixedResultExtractor(changed_result(result, pages=(duplicate_id, result.pages[1]))), request())
    with pytest.raises(ExtractionValidationError, match="ambiguous duplicate text span"):
        run_extraction(FixedResultExtractor(changed_result(result, pages=(duplicated_span, result.pages[1]))), request())


def test_invalid_or_out_of_range_offsets_are_rejected():
    result = accepted_result()
    page = result.pages[0]
    invalid = replace(page, regions=(TextRegion("bad", 0, len(page.text) + 1),))

    with pytest.raises(ExtractionValidationError, match="out-of-range"):
        run_extraction(FixedResultExtractor(changed_result(result, pages=(invalid, result.pages[1]))), request())


def test_input_digest_mismatch_is_rejected():
    result = accepted_result()
    incorrect = replace(result, input_digest="0" * 64)

    with pytest.raises(ExtractionValidationError, match="digest does not match"):
        run_extraction(FixedResultExtractor(incorrect), request())


def test_malformed_adapter_output_is_rejected_explicitly():
    with pytest.raises(ExtractionValidationError, match="malformed result object"):
        run_extraction(FixedResultExtractor({"pages": []}), request())
    result = accepted_result()
    malformed_page = replace(result, pages=(object(), result.pages[1]))
    with pytest.raises(ExtractionValidationError, match="malformed page"):
        run_extraction(FixedResultExtractor(malformed_page), request())
    empty_page = changed_result(result, pages=(replace(result.pages[0], text="", regions=(), blocks=()),
                                                result.pages[1]))
    with pytest.raises(ExtractionValidationError, match="is empty"):
        run_extraction(FixedResultExtractor(empty_page), request())


def test_partial_extraction_cannot_pass_complete_document_acceptance():
    result = accepted_result()
    partial = changed_result(
        result,
        status=ExtractionStatus.PARTIAL,
        pages=result.pages[:1],
        diagnostics=(ExtractionDiagnostic("page_missing", "A page was not extracted."),),
    )
    validated_partial = run_extraction(FixedResultExtractor(partial), request())

    with pytest.raises(ExtractionValidationError, match="requires complete extraction status"):
        validate_against_expected(validated_partial, EXPECTED)


def test_partial_content_mislabeled_complete_is_rejected_by_expected_document():
    result = accepted_result()
    mislabeled = changed_result(result, pages=result.pages[:1], status=ExtractionStatus.COMPLETE)

    with pytest.raises(ExtractionValidationError, match="page set differs"):
        validate_against_expected(mislabeled, EXPECTED)


def test_extractor_identity_and_version_are_tracked_and_checked():
    result = run_extraction(MarkerFixtureExtractor(), request("2.4.1"))

    assert result.extractor_id == EXTRACTOR_ID
    assert result.extractor_version == "2.4.1"
    with pytest.raises(ExtractionValidationError, match="version does not match"):
        run_extraction(FixedResultExtractor(result), request("2.4.2"))


def page_with_spans(page_id, page_index, text, spans, *, label=None):
    regions = tuple(TextRegion(region_id, start, end) for region_id, start, end in spans)
    blocks = tuple(TextBlock(region.region_id, index, region.text_start, region.text_end)
                   for index, region in enumerate(regions))
    return PageContent(page_id, page_index, text, regions, label, blocks)


def result_for_pages(pages, *, status=ExtractionStatus.COMPLETE, warnings=(), diagnostics=(), version="1"):
    raw = b"M1.1 deterministic normalization test bytes"
    return make_extraction_result(
        input_digest=sha256(raw).hexdigest(),
        extractor_id="normalization-test-adapter",
        extractor_version=version,
        status=status,
        pages=tuple(pages),
        warnings=tuple(warnings),
        diagnostics=tuple(diagnostics),
    )


def test_normalization_converts_crlf_and_cr_but_preserves_lf():
    original = "first\r\nsecond\nthird\rfourth"

    normalized, _mapping = normalize_text(original)

    assert normalized == "first\nsecond\nthird\nfourth"


def test_unicode_emoji_and_non_bmp_offsets_are_preserved_and_mapped():
    original = "A🙂e\u0301🚀\r\nB"
    page = page_with_spans("unicode", 0, original, (("prefix", 0, 5), ("tail", 7, 8)))
    source = result_for_pages((page,))

    normalized = normalize_extraction(source)

    assert normalized.pages[0].text == "A🙂e\u0301🚀\nB"
    assert normalized.pages[0].text[0:5] == "A🙂e\u0301🚀"
    assert normalized.pages[0].offset_map.original_to_normalized[6].start == 5
    assert normalized.pages[0].offset_map.original_to_normalized[6].end == 6
    assert normalized.pages[0].offset_map.map_original_span(7, 8) == (6, 7)
    assert normalized.pages[0].offset_map.map_normalized_span(6, 7) == (7, 8)
    validate_normalized_extraction(normalized)


def test_normalization_preserves_spaces_tabs_punctuation_and_symbols():
    original = "Two  spaces\tstill stay! ¿Qué? #tag → 100%"

    normalized, mapping = normalize_text(original)

    assert normalized == original
    assert mapping.map_original_span(0, len(original)) == (0, len(original))


def test_normalization_preserves_page_boundaries_and_labels():
    first = page_with_spans("first", 0, "alpha\r\n", (("alpha", 0, 5),), label="Cover")
    second = page_with_spans("second", 1, "beta\r", (("beta", 0, 4),), label="B")
    source = result_for_pages((first, second))

    normalized = normalize_extraction(source)

    assert tuple((page.page_id, page.page_label, page.text) for page in normalized.result.pages) == (
        ("first", "Cover", "alpha\n"),
        ("second", "B", "beta\n"),
    )
    assert len(normalized.pages) == 2


def test_page_and_region_order_must_be_stable():
    first = page_with_spans("first", 0, "ab", (("a", 0, 1), ("b", 1, 2)))
    out_of_order_regions = replace(first, regions=tuple(reversed(first.regions)))
    raw = b"M1.1 deterministic normalization test bytes"
    with pytest.raises(ExtractionValidationError, match="stable text order"):
        run_extraction(FixedResultExtractor(result_for_pages((out_of_order_regions,))),
                       ExtractionInput(raw, "text/plain", "normalization-test-adapter", "1"))

    page_zero = page_with_spans("zero", 0, "a", (("a", 0, 1),))
    page_one = page_with_spans("one", 1, "b", (("b", 0, 1),))
    out_of_order_pages = result_for_pages((page_one, page_zero))
    with pytest.raises(ExtractionValidationError, match="invalid page index"):
        run_extraction(FixedResultExtractor(out_of_order_pages),
                       ExtractionInput(b"M1.1 deterministic normalization test bytes", "text/plain",
                                       "normalization-test-adapter", "1"))


def test_partial_and_failed_statuses_have_explicit_diagnostics_and_survive_normalization():
    partial_page = page_with_spans("known", 0, "available", (("text", 0, 9),))
    partial = result_for_pages(
        (partial_page,), status=ExtractionStatus.PARTIAL,
        diagnostics=(ExtractionDiagnostic("page_unavailable", "One page could not be parsed."),),
    )
    failed = result_for_pages(
        (), status=ExtractionStatus.FAILED,
        diagnostics=(ExtractionDiagnostic("parse_failed", "Parser rejected the document.", DiagnosticSeverity.ERROR),),
    )

    assert normalize_extraction(partial).result.status is ExtractionStatus.PARTIAL
    assert normalize_extraction(failed).result.status is ExtractionStatus.FAILED


def test_complete_extraction_with_non_contiguous_page_indexes_is_rejected():
    page = page_with_spans("late", 1, "page", (("text", 0, 4),))
    result = result_for_pages((page,))

    with pytest.raises(ExtractionValidationError, match="contiguous from zero"):
        run_extraction(FixedResultExtractor(result),
                       ExtractionInput(b"M1.1 deterministic normalization test bytes", "text/plain",
                                       "normalization-test-adapter", "1"))


def test_invalid_surrogate_output_and_missing_metadata_are_rejected():
    invalid_text_page = page_with_spans("bad", 0, "\ud800", (("bad", 0, 1),))
    invalid_text = ExtractionResult(
        sha256(b"M1.1 deterministic normalization test bytes").hexdigest(),
        "normalization-test-adapter", "1", ExtractionStatus.COMPLETE, (invalid_text_page,), "0" * 64,
    )
    with pytest.raises(ExtractionValidationError, match="invalid Unicode"):
        run_extraction(FixedResultExtractor(invalid_text),
                       ExtractionInput(b"M1.1 deterministic normalization test bytes", "text/plain",
                                       "normalization-test-adapter", "1"))

    result = result_for_pages((page_with_spans("p", 0, "x", (("x", 0, 1),)),))
    missing_version = replace(result, extractor_version="")
    with pytest.raises(ExtractionValidationError, match="extractor_version"):
        run_extraction(FixedResultExtractor(missing_version),
                       ExtractionInput(b"M1.1 deterministic normalization test bytes", "text/plain",
                                       "normalization-test-adapter", ""))


def test_output_digest_mismatch_is_rejected():
    result = result_for_pages((page_with_spans("p", 0, "x", (("x", 0, 1),)),))
    tampered = replace(result, output_digest="0" * 64)

    with pytest.raises(ExtractionValidationError, match="output digest"):
        run_extraction(FixedResultExtractor(tampered),
                       ExtractionInput(b"M1.1 deterministic normalization test bytes", "text/plain",
                                       "normalization-test-adapter", "1"))


def test_normalization_mapping_corruption_is_detected():
    page = page_with_spans("p", 0, "A\r\nB", (("whole", 0, 4),))
    normalized = normalize_extraction(result_for_pages((page,)))
    broken_map = replace(normalized.pages[0].offset_map,
                         normalized_to_original=(0, 1, 1, 4))
    broken_page = replace(normalized.pages[0], offset_map=broken_map)

    with pytest.raises(ExtractionValidationError, match="strictly monotone"):
        from tide.document_pilot import NormalizedExtraction

        validate_normalized_extraction(NormalizedExtraction(
            normalized.source_result, normalized.result, (broken_page,),
        ))


def test_plain_text_adapter_handles_utf8_and_form_feed_pages():
    raw = "Résumé 🙂\r\nKeep: [x]!\f第二页\n内容。".encode("utf-8")
    request_value = ExtractionInput(raw, "text/plain; charset=utf-8", "utf8-text", "1")
    result = run_extraction(Utf8TextExtractor(), request_value)

    assert tuple(page.page_index for page in result.pages) == (0, 1)
    assert tuple(page.page_label for page in result.pages) == ("1", "2")
    assert result.pages[0].text == "Résumé 🙂\r\nKeep: [x]!"
    assert result.pages[1].text == "第二页\n内容。"
    assert tuple(block.block_index for block in result.pages[0].blocks) == (0, 1)


def test_pdf_and_docx_are_not_claimed_as_supported_by_plain_text_adapter():
    for media_type in ("application/pdf", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"):
        with pytest.raises(ExtractionValidationError, match="text/plain only"):
            run_extraction(Utf8TextExtractor(), ExtractionInput(b"fixture", media_type, "utf8-text", "1"))
