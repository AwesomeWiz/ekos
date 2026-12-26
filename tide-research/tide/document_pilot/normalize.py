"""Deterministic line-ending normalization with explicit per-page offset maps."""

from dataclasses import dataclass

from .extract import make_extraction_result
from .models import ExtractionResult, ExtractionStatus
from .validation import ExtractionValidationError, validate_result


class NormalizationError(ExtractionValidationError):
    """Input or output of the pilot normalizer is malformed or inconsistent."""


@dataclass(frozen=True, slots=True)
class OffsetRange:
    """Possible normalized boundary offsets for one original text boundary."""

    start: int
    end: int


@dataclass(frozen=True, slots=True)
class PageOffsetMap:
    """Boundary mapping for one page, using Python string character offsets.

    ``original_to_normalized[i]`` is a closed range because the boundary between
    CR and LF has no exact single location after the pair becomes one LF.
    ``normalized_to_original`` maps each normalized boundary back to one exact
    original boundary. Maps never cross a page.
    """

    page_id: str
    page_index: int
    original_to_normalized: tuple[OffsetRange, ...]
    normalized_to_original: tuple[int, ...]

    def map_original_span(self, start: int, end: int) -> tuple[int, int]:
        if type(start) is not int or type(end) is not int or start < 0 or end <= start or end >= len(self.original_to_normalized):
            raise NormalizationError("Original span is invalid or outside its page map.")
        return self.original_to_normalized[start].start, self.original_to_normalized[end].end

    def map_normalized_span(self, start: int, end: int) -> tuple[int, int]:
        if (type(start) is not int or type(end) is not int or start < 0 or end <= start
                or end >= len(self.normalized_to_original)):
            raise NormalizationError("Normalized span is invalid or outside its page map.")
        return self.normalized_to_original[start], self.normalized_to_original[end]


@dataclass(frozen=True, slots=True)
class NormalizedPage:
    page_id: str
    page_index: int
    page_label: str | None
    original_text: str
    text: str
    offset_map: PageOffsetMap


@dataclass(frozen=True, slots=True)
class NormalizedExtraction:
    """Normalized result plus its untouched source extraction and page maps."""

    source_result: ExtractionResult
    result: ExtractionResult
    pages: tuple[NormalizedPage, ...]


def normalize_text(text: str, *, page_id: str = "page", page_index: int = 0) -> tuple[str, PageOffsetMap]:
    """Map CRLF and lone CR to LF; preserve every other Unicode code point exactly.

    Python string offsets count Unicode code points. No NFC/NFD, whitespace, tab,
    punctuation, or symbol rewriting is performed. A CRLF pair contracts from two
    source code points to one normalized code point and its interior source boundary
    maps to the explicit normalized range ``[before_lf, after_lf]``.
    """

    if not isinstance(text, str):
        raise NormalizationError("Page input must be text.")
    try:
        text.encode("utf-8", errors="strict")
    except UnicodeEncodeError as error:
        raise NormalizationError("Page input contains invalid Unicode surrogate code points.") from error
    if not isinstance(page_id, str) or not page_id or type(page_index) is not int or page_index < 0:
        raise NormalizationError("Page identity for normalization is malformed.")

    normalized_text, original_map, reverse_map = _line_endings_and_maps(text)
    offset_map = PageOffsetMap(page_id, page_index, original_map, reverse_map)
    validate_offset_map(text, normalized_text, offset_map)
    return normalized_text, offset_map


def _line_endings_and_maps(text: str) -> tuple[str, tuple[OffsetRange, ...], tuple[int, ...]]:
    output: list[str] = []
    original_to_normalized: list[OffsetRange | None] = [None] * (len(text) + 1)
    normalized_to_original = [0]
    source_index = normalized_index = 0
    original_to_normalized[0] = OffsetRange(0, 0)
    while source_index < len(text):
        character = text[source_index]
        if character == "\r" and source_index + 1 < len(text) and text[source_index + 1] == "\n":
            output.append("\n")
            original_to_normalized[source_index] = OffsetRange(normalized_index, normalized_index)
            original_to_normalized[source_index + 1] = OffsetRange(normalized_index, normalized_index + 1)
            original_to_normalized[source_index + 2] = OffsetRange(normalized_index + 1, normalized_index + 1)
            source_index += 2
        else:
            normalized_character = "\n" if character == "\r" else character
            output.append(normalized_character)
            original_to_normalized[source_index] = OffsetRange(normalized_index, normalized_index)
            source_index += 1
            original_to_normalized[source_index] = OffsetRange(normalized_index + 1, normalized_index + 1)
        normalized_index += 1
        normalized_to_original.append(source_index)

    normalized_text = "".join(output)
    if any(boundary is None for boundary in original_to_normalized):
        raise NormalizationError("Normalization failed to map every original text boundary.")
    return (
        normalized_text,
        tuple(boundary for boundary in original_to_normalized if boundary is not None),
        tuple(normalized_to_original),
    )


def validate_offset_map(original_text: str, normalized_text: str, offset_map: PageOffsetMap) -> None:
    """Check lengths, monotonicity, endpoint mapping, and transformation consistency."""

    if type(offset_map) is not PageOffsetMap:
        raise NormalizationError("A typed page offset map is required.")
    if len(offset_map.original_to_normalized) != len(original_text) + 1:
        raise NormalizationError("Original offset map length is inconsistent with source text.")
    if len(offset_map.normalized_to_original) != len(normalized_text) + 1:
        raise NormalizationError("Reverse offset map length is inconsistent with normalized text.")
    if not offset_map.original_to_normalized or not offset_map.normalized_to_original:
        raise NormalizationError("Offset map cannot be empty.")
    if offset_map.original_to_normalized[0] != OffsetRange(0, 0):
        raise NormalizationError("Offset map has an invalid start boundary.")
    if offset_map.original_to_normalized[-1] != OffsetRange(len(normalized_text), len(normalized_text)):
        raise NormalizationError("Offset map has an invalid end boundary.")
    if offset_map.normalized_to_original[0] != 0 or offset_map.normalized_to_original[-1] != len(original_text):
        raise NormalizationError("Reverse offset map has invalid endpoint boundaries.")
    for index, boundary in enumerate(offset_map.original_to_normalized):
        if (type(boundary) is not OffsetRange or boundary.start < 0 or boundary.end < boundary.start
                or boundary.end > len(normalized_text)):
            raise NormalizationError(f"Original offset map boundary {index} is invalid.")
        if index and boundary.start < offset_map.original_to_normalized[index - 1].start:
            raise NormalizationError("Original offset map is not monotone.")
    for index, boundary in enumerate(offset_map.normalized_to_original):
        if type(boundary) is not int or boundary < 0 or boundary > len(original_text):
            raise NormalizationError(f"Reverse offset map boundary {index} is invalid.")
        if index and boundary <= offset_map.normalized_to_original[index - 1]:
            raise NormalizationError("Reverse offset map is not strictly monotone.")
    expected = original_text.replace("\r\n", "\n").replace("\r", "\n")
    if normalized_text != expected:
        raise NormalizationError("Normalized text does not match the documented line-ending transformation.")
    expected_text, expected_forward, expected_reverse = _line_endings_and_maps(original_text)
    if (normalized_text, offset_map.original_to_normalized, offset_map.normalized_to_original) != (
        expected_text, expected_forward, expected_reverse,
    ):
        raise NormalizationError("Offset map does not exactly describe the line-ending transformation.")


def normalize_extraction(result: ExtractionResult) -> NormalizedExtraction:
    """Normalize each page independently and explicitly remap block/region offsets."""

    if type(result) is not ExtractionResult:
        raise NormalizationError("A typed ExtractionResult is required.")
    validate_result(
        result,
        input_digest=result.input_digest,
        extractor_id=result.extractor_id,
        extractor_version=result.extractor_version,
    )

    normalized_pages = []
    normalized_page_meta = []
    maps = []
    for page in result.pages:
        normalized_text, offset_map = normalize_text(page.text, page_id=page.page_id, page_index=page.page_index)
        regions = tuple(
            type(region)(region.region_id, *offset_map.map_original_span(region.text_start, region.text_end))
            for region in page.regions
        )
        blocks = tuple(
            type(block)(block.block_id, block.block_index,
                        *offset_map.map_original_span(block.text_start, block.text_end))
            for block in page.blocks
        )
        normalized_pages.append(type(page)(
            page.page_id, page.page_index, normalized_text, regions, page.page_label, blocks,
        ))
        normalized_page_meta.append(NormalizedPage(
            page.page_id, page.page_index, page.page_label, page.text, normalized_text, offset_map,
        ))
        maps.append(offset_map)

    normalized_result = make_extraction_result(
        input_digest=result.input_digest,
        extractor_id=result.extractor_id,
        extractor_version=result.extractor_version,
        status=result.status,
        pages=tuple(normalized_pages),
        warnings=result.warnings,
        diagnostics=result.diagnostics,
    )
    normalized = NormalizedExtraction(result, normalized_result, tuple(normalized_page_meta))
    validate_normalized_extraction(normalized)
    return normalized


def validate_normalized_extraction(value: NormalizedExtraction) -> None:
    """Validate provenance, page boundaries, offset maps, and mapped locators."""

    if (type(value) is not NormalizedExtraction or type(value.source_result) is not ExtractionResult
            or type(value.result) is not ExtractionResult or type(value.pages) is not tuple):
        raise NormalizationError("Malformed normalized extraction envelope.")
    source, normalized = value.source_result, value.result
    validate_result(source, input_digest=source.input_digest,
                    extractor_id=source.extractor_id, extractor_version=source.extractor_version)
    validate_result(normalized, input_digest=source.input_digest,
                    extractor_id=source.extractor_id, extractor_version=source.extractor_version)
    if (normalized.status, normalized.warnings, normalized.diagnostics) != (
        source.status, source.warnings, source.diagnostics,
    ):
        raise NormalizationError("Normalization changed extraction status or diagnostics.")
    if len(source.pages) != len(value.pages) or len(normalized.pages) != len(value.pages):
        raise NormalizationError("Normalization changed the page count.")
    for index, (source_page, output_page, mapped_page) in enumerate(zip(source.pages, normalized.pages, value.pages)):
        if type(mapped_page) is not NormalizedPage:
            raise NormalizationError("Normalized page mapping is malformed.")
        if (source_page.page_id, source_page.page_index) != (output_page.page_id, output_page.page_index):
            raise NormalizationError("Normalization changed page identity or order.")
        if (mapped_page.page_id, mapped_page.page_index, mapped_page.page_label) != (
                source_page.page_id, source_page.page_index, source_page.page_label):
            raise NormalizationError("Normalization page map is bound to the wrong page.")
        if mapped_page.original_text != source_page.text or mapped_page.text != output_page.text:
            raise NormalizationError("Normalization page text does not match its source/result.")
        validate_offset_map(source_page.text, output_page.text, mapped_page.offset_map)
        if mapped_page.offset_map.page_id != source_page.page_id or mapped_page.offset_map.page_index != index:
            raise NormalizationError("Offset map is bound to the wrong page.")
        expected_regions = tuple(
            (region.region_id, *mapped_page.offset_map.map_original_span(region.text_start, region.text_end))
            for region in source_page.regions
        )
        actual_regions = tuple((region.region_id, region.text_start, region.text_end) for region in output_page.regions)
        expected_blocks = tuple(
            (block.block_id, block.block_index,
             *mapped_page.offset_map.map_original_span(block.text_start, block.text_end))
            for block in source_page.blocks
        )
        actual_blocks = tuple(
            (block.block_id, block.block_index, block.text_start, block.text_end) for block in output_page.blocks
        )
        if actual_regions != expected_regions or actual_blocks != expected_blocks:
            raise NormalizationError("Normalization locator mapping is inconsistent.")
