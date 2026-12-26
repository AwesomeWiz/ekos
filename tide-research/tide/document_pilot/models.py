"""Immutable values for the experimental known-document extraction harness."""

from dataclasses import dataclass
from enum import Enum
from hashlib import sha256


class ExtractionStatus(str, Enum):
    COMPLETE = "complete"
    PARTIAL = "partial"
    FAILED = "failed"


class DiagnosticSeverity(str, Enum):
    WARNING = "warning"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class ExtractionDiagnostic:
    code: str
    message: str
    severity: DiagnosticSeverity = DiagnosticSeverity.WARNING


@dataclass(frozen=True, slots=True)
class TextRegion:
    """A named half-open span using Python string character offsets.

    These offsets are an in-memory pilot convention, not a serialized or shared
    locator contract.
    """

    region_id: str
    text_start: int
    text_end: int


@dataclass(frozen=True, slots=True)
class TextBlock:
    """An ordered half-open text span within a page."""

    block_id: str
    block_index: int
    text_start: int
    text_end: int


@dataclass(frozen=True, slots=True)
class PageContent:
    """Extracted text, ordered blocks and regions for one page."""

    page_id: str
    page_index: int
    text: str
    regions: tuple[TextRegion, ...]
    page_label: str | None = None
    blocks: tuple[TextBlock, ...] = ()


@dataclass(frozen=True, slots=True)
class ExtractionResult:
    """Extractor output bound to input bytes, adapter version and output digest.

    ``output_digest`` is a local integrity check for this in-memory pilot. It is not
    a source identity, persistent key, or cross-system serialization format.
    """

    input_digest: str
    extractor_id: str
    extractor_version: str
    status: ExtractionStatus
    pages: tuple[PageContent, ...]
    output_digest: str
    warnings: tuple[str, ...] = ()
    diagnostics: tuple[ExtractionDiagnostic, ...] = ()


@dataclass(frozen=True, slots=True)
class ExpectedRegion:
    region_id: str
    text_start: int
    text_end: int
    text: str


@dataclass(frozen=True, slots=True)
class ExpectedPage:
    page_id: str
    page_index: int
    text: str
    regions: tuple[ExpectedRegion, ...]


@dataclass(frozen=True, slots=True)
class ExpectedDocument:
    """Hand-authored expected output; never populated from an extractor result."""

    pages: tuple[ExpectedPage, ...]


def compute_output_digest(
    *,
    input_digest: str,
    extractor_id: str,
    extractor_version: str,
    status: ExtractionStatus,
    pages: tuple[PageContent, ...],
    warnings: tuple[str, ...] = (),
    diagnostics: tuple[ExtractionDiagnostic, ...] = (),
) -> str:
    """Hash typed result fields using a private, length-prefixed local encoding.

    The encoding exists only so the pilot can detect accidental/tampered output
    changes. It is deliberately not exposed as a canonical key or wire format.
    """

    digest = sha256()

    def add(value: str) -> None:
        encoded = value.encode("utf-8", errors="strict")
        digest.update(len(encoded).to_bytes(8, "big"))
        digest.update(encoded)

    add("document-pilot-output-check-v1")
    add(input_digest)
    add(extractor_id)
    add(extractor_version)
    add(status.value)
    add(str(len(pages)))
    for page in pages:
        add(page.page_id)
        add(str(page.page_index))
        add(page.page_label or "")
        add(page.text)
        add(str(len(page.blocks)))
        for block in page.blocks:
            add(block.block_id)
            add(str(block.block_index))
            add(str(block.text_start))
            add(str(block.text_end))
        add(str(len(page.regions)))
        for region in page.regions:
            add(region.region_id)
            add(str(region.text_start))
            add(str(region.text_end))
    add(str(len(warnings)))
    for warning in warnings:
        add(warning)
    add(str(len(diagnostics)))
    for diagnostic in diagnostics:
        add(diagnostic.code)
        add(diagnostic.severity.value)
        add(diagnostic.message)
    return digest.hexdigest()
