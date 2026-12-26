"""Strict structural and expected-output validation for extraction results."""

from .models import (
    DiagnosticSeverity,
    ExpectedDocument,
    ExpectedPage,
    ExpectedRegion,
    ExtractionDiagnostic,
    ExtractionResult,
    ExtractionStatus,
    PageContent,
    TextBlock,
    TextRegion,
    compute_output_digest,
)


class ExtractionValidationError(ValueError):
    """An extractor result is malformed, mismatched, incomplete, or ambiguous."""


def _non_empty_string(value: object, field: str) -> None:
    if not isinstance(value, str) or not value or value.strip() != value:
        raise ExtractionValidationError(f"{field} must be a non-empty string without surrounding whitespace.")
    try:
        value.encode("utf-8", errors="strict")
    except UnicodeEncodeError as error:
        raise ExtractionValidationError(f"{field} contains invalid Unicode surrogate code points.") from error


def _valid_text(value: object, field: str) -> None:
    if not isinstance(value, str):
        raise ExtractionValidationError(f"{field} must be text.")
    try:
        value.encode("utf-8", errors="strict")
    except UnicodeEncodeError as error:
        raise ExtractionValidationError(f"{field} contains invalid Unicode surrogate code points.") from error


def _validate_regions(regions: object, text: str, *, expected: bool = False) -> None:
    if type(regions) is not tuple:
        raise ExtractionValidationError("Page regions must be a tuple.")
    seen_ids: set[str] = set()
    seen_spans: set[tuple[int, int]] = set()
    for region in regions:
        if expected:
            if type(region) is not ExpectedRegion:
                raise ExtractionValidationError("Expected document contains a malformed region.")
            region_id, start, end, region_text = (
                region.region_id, region.text_start, region.text_end, region.text
            )
            if not isinstance(region_text, str):
                raise ExtractionValidationError("Expected region text must be a string.")
        else:
            if type(region) is not TextRegion:
                raise ExtractionValidationError("Extraction contains a malformed region.")
            region_id, start, end = region.region_id, region.text_start, region.text_end

        _non_empty_string(region_id, "region_id")
        if region_id in seen_ids:
            raise ExtractionValidationError(f"Duplicate region identifier: {region_id}.")
        seen_ids.add(region_id)
        if type(start) is not int or type(end) is not int or start < 0 or end <= start or end > len(text):
            raise ExtractionValidationError(f"Region {region_id} has invalid or out-of-range text offsets.")
        span = (start, end)
        if span in seen_spans:
            raise ExtractionValidationError("Distinct regions have an ambiguous duplicate text span.")
        seen_spans.add(span)
        if expected and text[start:end] != region_text:
            raise ExtractionValidationError(f"Expected region {region_id} does not match its page text span.")
    ordered_spans = [(region.text_start, region.text_end, region.region_id) for region in regions]
    if ordered_spans != sorted(ordered_spans):
        raise ExtractionValidationError("Page regions are not in stable text order.")


def _validate_blocks(blocks: object, text: str) -> None:
    if type(blocks) is not tuple or not blocks:
        raise ExtractionValidationError("Non-empty page text requires an ordered block tuple.")
    previous_start = -1
    seen_ids: set[str] = set()
    for expected_index, block in enumerate(blocks):
        if type(block) is not TextBlock:
            raise ExtractionValidationError("Extraction contains a malformed text block.")
        _non_empty_string(block.block_id, "block_id")
        if block.block_id in seen_ids:
            raise ExtractionValidationError(f"Duplicate block identifier: {block.block_id}.")
        seen_ids.add(block.block_id)
        if type(block.block_index) is not int or block.block_index != expected_index:
            raise ExtractionValidationError("Text blocks are not in stable page order.")
        if (type(block.text_start) is not int or type(block.text_end) is not int
                or block.text_start < previous_start or block.text_start < 0
                or block.text_end <= block.text_start or block.text_end > len(text)):
            raise ExtractionValidationError(f"Block {block.block_id} has invalid or out-of-range text offsets.")
        previous_start = block.text_start


def validate_result(
    result: object,
    *,
    input_digest: str,
    extractor_id: str,
    extractor_version: str,
) -> None:
    """Validate result structure and bind it to the requested bytes and adapter."""

    if type(result) is not ExtractionResult:
        raise ExtractionValidationError("Extractor returned a malformed result object.")
    _non_empty_string(result.input_digest, "input_digest")
    _non_empty_string(result.extractor_id, "extractor_id")
    _non_empty_string(result.extractor_version, "extractor_version")
    if result.input_digest != input_digest:
        raise ExtractionValidationError("Extractor input digest does not match the supplied document bytes.")
    if result.extractor_id != extractor_id:
        raise ExtractionValidationError("Extractor identity does not match the requested adapter.")
    if result.extractor_version != extractor_version:
        raise ExtractionValidationError("Extractor version does not match the requested adapter version.")
    if len(result.input_digest) != 64 or any(character not in "0123456789abcdef" for character in result.input_digest):
        raise ExtractionValidationError("input_digest must be a lowercase SHA-256 hexadecimal digest.")
    if type(result.status) is not ExtractionStatus:
        raise ExtractionValidationError("Extraction status is malformed.")
    if type(result.pages) is not tuple:
        raise ExtractionValidationError("Extracted pages must be a tuple.")
    if type(result.warnings) is not tuple or any(not isinstance(warning, str) for warning in result.warnings):
        raise ExtractionValidationError("Extraction warnings must be a tuple of strings.")
    for warning in result.warnings:
        _non_empty_string(warning, "warning")
    if type(result.diagnostics) is not tuple or any(type(item) is not ExtractionDiagnostic for item in result.diagnostics):
        raise ExtractionValidationError("Extraction diagnostics must be a tuple of typed diagnostics.")
    for diagnostic in result.diagnostics:
        _non_empty_string(diagnostic.code, "diagnostic code")
        _non_empty_string(diagnostic.message, "diagnostic message")
        if type(diagnostic.severity) is not DiagnosticSeverity:
            raise ExtractionValidationError("Diagnostic severity is malformed.")
    errors = [item for item in result.diagnostics if item.severity is DiagnosticSeverity.ERROR]
    if result.status is ExtractionStatus.FAILED:
        if result.pages or not errors:
            raise ExtractionValidationError("Failed extraction requires no pages and at least one error diagnostic.")
    elif not result.pages:
        raise ExtractionValidationError("Complete or partial extraction must contain at least one page.")
    if result.status is ExtractionStatus.PARTIAL and not (result.warnings or result.diagnostics):
        raise ExtractionValidationError("Partial extraction requires a warning or diagnostic explaining incompleteness.")
    if result.status is ExtractionStatus.COMPLETE and errors:
        raise ExtractionValidationError("Complete extraction cannot contain an error diagnostic.")

    page_ids: set[str] = set()
    page_indexes: set[int] = set()
    previous_page_index = -1
    for page in result.pages:
        if type(page) is not PageContent:
            raise ExtractionValidationError("Extraction contains a malformed page.")
        _non_empty_string(page.page_id, "page_id")
        if type(page.page_index) is not int or page.page_index < 0 or page.page_index <= previous_page_index:
            raise ExtractionValidationError(f"Page {page.page_id} has an invalid page index.")
        if page.page_id in page_ids:
            raise ExtractionValidationError(f"Duplicate page identifier: {page.page_id}.")
        if page.page_index in page_indexes:
            raise ExtractionValidationError(f"Duplicate page index: {page.page_index}.")
        page_ids.add(page.page_id)
        page_indexes.add(page.page_index)
        previous_page_index = page.page_index
        if page.page_label is not None:
            _non_empty_string(page.page_label, f"Page {page.page_id} label")
        _valid_text(page.text, f"Page {page.page_id} text")
        if not page.text:
            raise ExtractionValidationError(f"Page {page.page_id} is empty.")
        _validate_blocks(page.blocks, page.text)
        _validate_regions(page.regions, page.text)

    if result.status is ExtractionStatus.COMPLETE and page_indexes != set(range(len(result.pages))):
        raise ExtractionValidationError("Complete extraction page indexes must be contiguous from zero.")
    expected_output_digest = compute_output_digest(
        input_digest=result.input_digest,
        extractor_id=result.extractor_id,
        extractor_version=result.extractor_version,
        status=result.status,
        pages=result.pages,
        warnings=result.warnings,
        diagnostics=result.diagnostics,
    )
    if result.output_digest != expected_output_digest:
        raise ExtractionValidationError("Extractor output digest does not match its extraction content.")


def validate_against_expected(result: ExtractionResult, expected: ExpectedDocument) -> None:
    """Require a complete exact match with independently authored expected pages."""

    if type(expected) is not ExpectedDocument or type(expected.pages) is not tuple or not expected.pages:
        raise ExtractionValidationError("A non-empty typed ExpectedDocument is required.")
    validate_result(
        result,
        input_digest=getattr(result, "input_digest", None),
        extractor_id=getattr(result, "extractor_id", None),
        extractor_version=getattr(result, "extractor_version", None),
    )
    if result.status is not ExtractionStatus.COMPLETE:
        raise ExtractionValidationError("Expected-document validation requires complete extraction status.")

    expected_ids: set[str] = set()
    expected_indexes: set[int] = set()
    for page in expected.pages:
        if type(page) is not ExpectedPage:
            raise ExtractionValidationError("Expected document contains a malformed page.")
        _non_empty_string(page.page_id, "expected page_id")
        if type(page.page_index) is not int or page.page_index < 0:
            raise ExtractionValidationError(f"Expected page {page.page_id} has an invalid page index.")
        if page.page_id in expected_ids or page.page_index in expected_indexes:
            raise ExtractionValidationError("Expected document has duplicate page identifiers or indexes.")
        expected_ids.add(page.page_id)
        expected_indexes.add(page.page_index)
        _valid_text(page.text, f"Expected page {page.page_id} text")
        if not page.text:
            raise ExtractionValidationError(f"Expected page {page.page_id} is empty.")
        _validate_regions(page.regions, page.text, expected=True)

    actual_by_id = {page.page_id: page for page in result.pages}
    if set(actual_by_id) != expected_ids:
        missing = expected_ids - set(actual_by_id)
        extra = set(actual_by_id) - expected_ids
        raise ExtractionValidationError(f"Extracted page set differs from expected (missing={sorted(missing)}, extra={sorted(extra)}).")
    for expected_page in expected.pages:
        actual = actual_by_id[expected_page.page_id]
        if actual.page_index != expected_page.page_index:
            raise ExtractionValidationError(f"Page index differs for {expected_page.page_id}.")
        if actual.text != expected_page.text:
            raise ExtractionValidationError(f"Page content differs for {expected_page.page_id}.")
        actual_regions = {region.region_id: region for region in actual.regions}
        expected_regions = {region.region_id: region for region in expected_page.regions}
        if set(actual_regions) != set(expected_regions):
            raise ExtractionValidationError(f"Region set differs for page {expected_page.page_id}.")
        for region_id, wanted in expected_regions.items():
            found = actual_regions[region_id]
            if (found.text_start, found.text_end) != (wanted.text_start, wanted.text_end):
                raise ExtractionValidationError(f"Region offsets differ for {expected_page.page_id}:{region_id}.")
