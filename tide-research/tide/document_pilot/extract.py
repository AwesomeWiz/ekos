"""Replaceable extraction adapter contract and validation orchestration."""

from dataclasses import dataclass
from hashlib import sha256
from typing import Protocol

from .models import (
    DiagnosticSeverity,
    ExtractionDiagnostic,
    ExtractionResult,
    ExtractionStatus,
    PageContent,
    TextBlock,
    TextRegion,
    compute_output_digest,
)
from .validation import ExtractionValidationError, validate_result


@dataclass(frozen=True, slots=True)
class ExtractionInput:
    """Explicit bytes and adapter revision for one in-memory extraction request."""

    document_bytes: bytes
    media_type: str
    extractor_id: str
    extractor_version: str


class Extractor(Protocol):
    """A pure adapter; it must not persist, fetch, or authorize document content."""

    def extract(self, request: ExtractionInput) -> ExtractionResult:
        """Extract pages and locators for exactly this input and extractor version."""


def make_extraction_result(
    *,
    input_digest: str,
    extractor_id: str,
    extractor_version: str,
    status: ExtractionStatus,
    pages: tuple[PageContent, ...],
    warnings: tuple[str, ...] = (),
    diagnostics: tuple[ExtractionDiagnostic, ...] = (),
) -> ExtractionResult:
    """Construct output with the pilot's local integrity digest populated."""

    output_digest = compute_output_digest(
        input_digest=input_digest,
        extractor_id=extractor_id,
        extractor_version=extractor_version,
        status=status,
        pages=pages,
        warnings=warnings,
        diagnostics=diagnostics,
    )
    return ExtractionResult(input_digest, extractor_id, extractor_version, status, pages,
                            output_digest, warnings, diagnostics)


class Utf8TextExtractor:
    """Small real plain-text adapter; pages are separated by form-feed characters.

    This is intentionally not a PDF or DOCX adapter. Every non-empty physical line
    becomes one ordered block and one region, with offsets in the unnormalized page
    text. The adapter preserves the decoded page text exactly.
    """

    def extract(self, request: ExtractionInput) -> ExtractionResult:
        media_type = request.media_type.split(";", 1)[0].strip().lower()
        if media_type != "text/plain":
            raise ExtractionValidationError("Utf8TextExtractor supports text/plain only.")
        if ";" in request.media_type:
            parameters = request.media_type.split(";", 1)[1].strip().lower()
            if parameters not in ("charset=utf-8", "charset=\"utf-8\""):
                raise ExtractionValidationError("Utf8TextExtractor requires UTF-8 text.")
        try:
            decoded = request.document_bytes.decode("utf-8", errors="strict")
        except UnicodeDecodeError as error:
            raise ExtractionValidationError("Plain-text input is not valid UTF-8.") from error

        pages: list[PageContent] = []
        for page_index, page_text in enumerate(decoded.split("\f")):
            if not page_text:
                raise ExtractionValidationError("Plain-text input contains an empty page.")
            blocks: list[TextBlock] = []
            regions: list[TextRegion] = []
            offset = 0
            for line_index, line in enumerate(page_text.splitlines(keepends=True)):
                body = line.rstrip("\r\n")
                if body:
                    end = offset + len(body)
                    block_id = f"line-{line_index}"
                    blocks.append(TextBlock(block_id, len(blocks), offset, end))
                    regions.append(TextRegion(block_id, offset, end))
                offset += len(line)
            if not blocks:
                raise ExtractionValidationError("Plain-text input contains an empty page.")
            pages.append(PageContent(
                f"page-{page_index}", page_index, page_text, tuple(regions), str(page_index + 1), tuple(blocks),
            ))
        return make_extraction_result(
            input_digest=sha256(request.document_bytes).hexdigest(),
            extractor_id=request.extractor_id,
            extractor_version=request.extractor_version,
            status=ExtractionStatus.COMPLETE,
            pages=tuple(pages),
        )


def run_extraction(extractor: Extractor, request: ExtractionInput) -> ExtractionResult:
    """Invoke an adapter and reject malformed or mismatched output explicitly."""

    if not isinstance(request, ExtractionInput):
        raise ExtractionValidationError("An ExtractionInput is required.")
    if type(request.document_bytes) is not bytes:
        raise ExtractionValidationError("document_bytes must be immutable bytes.")
    for name, value in (
        ("media_type", request.media_type),
        ("extractor_id", request.extractor_id),
        ("extractor_version", request.extractor_version),
    ):
        if not isinstance(value, str) or not value or value.strip() != value:
            raise ExtractionValidationError(f"{name} must be a non-empty string without surrounding whitespace.")
        try:
            value.encode("utf-8", errors="strict")
        except UnicodeEncodeError as error:
            raise ExtractionValidationError(f"{name} contains invalid Unicode surrogate code points.") from error
    if not callable(getattr(extractor, "extract", None)):
        raise ExtractionValidationError("Extractor adapter is missing an extract method.")

    try:
        result = extractor.extract(request)
    except ExtractionValidationError:
        raise
    except Exception as error:
        raise ExtractionValidationError("Extractor adapter failed.") from error

    validate_result(
        result,
        input_digest=sha256(request.document_bytes).hexdigest(),
        extractor_id=request.extractor_id,
        extractor_version=request.extractor_version,
    )
    return result
