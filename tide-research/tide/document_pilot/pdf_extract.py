"""Replaceable PyMuPDF adapter and PDF-only structural metadata for the pilot.

Text results use the existing ExtractionResult/SourceRevision interfaces. Geometry,
image objects and heuristic table regions remain a separate immutable sidecar.
PyMuPDF is imported lazily so the rest of the document pilot has no PDF dependency.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from math import isfinite

from .extract import ExtractionInput, make_extraction_result
from .models import (
    DiagnosticSeverity, ExtractionDiagnostic, ExtractionResult, ExtractionStatus,
    PageContent, TextBlock, TextRegion,
)
from .normalize import NormalizedExtraction, normalize_extraction
from .validation import ExtractionValidationError


PDF_MEDIA_TYPE = "application/pdf"
PDF_COORDINATE_SYSTEM = "pymupdf-page-coordinates-points-top-left-unrotated-page"


class PdfDiagnosticCode:
    UNSUPPORTED_MEDIA_TYPE = "pdf_unsupported_media_type"
    INPUT_LIMIT_EXCEEDED = "pdf_input_limit_exceeded"
    PAGE_LIMIT_EXCEEDED = "pdf_page_limit_exceeded"
    TEXT_LIMIT_EXCEEDED = "pdf_text_limit_exceeded"
    BLOCK_LIMIT_EXCEEDED = "pdf_block_limit_exceeded"
    IMAGE_LIMIT_EXCEEDED = "pdf_image_limit_exceeded"
    IMAGE_BYTES_LIMIT_EXCEEDED = "pdf_image_bytes_limit_exceeded"
    MALFORMED_PDF = "pdf_malformed_or_unsupported"
    ENCRYPTED_PDF = "pdf_password_required"
    EMPTY_PAGE = "pdf_empty_page"
    IMAGE_ONLY_OR_SCANNED = "pdf_image_only_or_likely_scanned"
    PAGE_EXTRACTION_FAILED = "pdf_page_extraction_failed"
    IMAGE_ENUMERATION_FAILED = "pdf_image_enumeration_failed"
    IMAGE_BYTES_UNAVAILABLE = "pdf_image_bytes_unavailable"
    IMAGE_EXTRACTION_FAILED = "pdf_image_extraction_failed"
    TEXT_BLOCK_BBOX_UNAVAILABLE = "pdf_text_block_bbox_unavailable"
    TABLE_DETECTION_FAILED = "pdf_table_region_detection_failed"
    NO_NATIVE_TEXT = "pdf_no_native_text_pages"


@dataclass(frozen=True, slots=True)
class PdfExtractionLimits:
    """Per-call pilot ceilings. Counts are hard caps; output is marked partial."""
    max_input_bytes: int = 25 * 1024 * 1024
    max_pages: int = 250
    max_text_characters: int = 5_000_000
    max_images: int = 500
    max_image_bytes: int = 50 * 1024 * 1024
    max_blocks: int = 50_000

    def __post_init__(self) -> None:
        for name in ("max_input_bytes", "max_pages", "max_text_characters", "max_images",
                     "max_image_bytes", "max_blocks"):
            value = getattr(self, name)
            if type(value) is not int or value <= 0:
                raise ValueError(f"{name} must be a positive integer.")


@dataclass(frozen=True, slots=True)
class PdfExtractionDiagnostic:
    code: str
    message: str
    severity: DiagnosticSeverity
    page_index: int | None = None
    page_number: int | None = None
    block_id: str | None = None
    image_id: str | None = None


@dataclass(frozen=True, slots=True)
class PdfPageMetadata:
    page_id: str
    page_index: int
    page_number: int
    width: float
    height: float
    rotation: int
    crop_box: tuple[float, float, float, float] | None
    media_box: tuple[float, float, float, float] | None
    coordinate_system: str = PDF_COORDINATE_SYSTEM


@dataclass(frozen=True, slots=True)
class PdfTextBlock:
    block_id: str
    page_id: str
    page_index: int
    page_number: int
    order: int
    text: str
    text_start: int
    text_end: int
    bounding_box: tuple[float, float, float, float] | None
    coordinate_system: str = PDF_COORDINATE_SYSTEM


@dataclass(frozen=True, slots=True)
class PdfImageObject:
    image_id: str
    page_id: str
    page_index: int
    page_number: int
    occurrence_index: int
    xref: int | None
    bounding_box: tuple[float, float, float, float] | None
    encoded_bytes: bytes
    content_digest: str
    extension: str | None
    width: int | None
    height: int | None
    coordinate_system: str = PDF_COORDINATE_SYSTEM


@dataclass(frozen=True, slots=True)
class PdfTableRegion:
    table_id: str
    page_id: str
    page_index: int
    page_number: int
    bounding_box: tuple[float, float, float, float]
    detection_method: str
    is_heuristic: bool = True
    coordinate_system: str = PDF_COORDINATE_SYSTEM


@dataclass(frozen=True, slots=True)
class PdfExtractionOutput:
    """Existing text contract plus non-canonical, immutable PDF structure sidecar."""
    extraction: ExtractionResult
    source_bytes_digest: str
    extractor_id: str
    extractor_version: str
    pages: tuple[PdfPageMetadata, ...]
    text_blocks: tuple[PdfTextBlock, ...]
    images: tuple[PdfImageObject, ...]
    table_regions: tuple[PdfTableRegion, ...]
    diagnostics: tuple[PdfExtractionDiagnostic, ...]

    def to_normalized_extraction(self) -> NormalizedExtraction:
        """Adapt the text result to M1.1/M1.2; PDF sidecar assets stay separate."""
        return normalize_extraction(self.extraction)


class PyMuPdfExtractor:
    """PyMuPDF-backed text extractor with optional geometry/image sidecar output.

    Use ``make_input`` to bind requests to the exact installed PyMuPDF and MuPDF
    versions. ``extract`` implements the existing generic Extractor protocol;
    ``extract_structured`` returns the PDF-only metadata sidecar as well.
    """

    extractor_id = "pymupdf"

    def __init__(self, *, limits: PdfExtractionLimits | None = None,
                 detect_table_regions: bool = True) -> None:
        if limits is not None and type(limits) is not PdfExtractionLimits:
            raise TypeError("limits must be a PdfExtractionLimits value.")
        if type(detect_table_regions) is not bool:
            raise TypeError("detect_table_regions must be a bool.")
        self.limits = limits or PdfExtractionLimits()
        self.detect_table_regions = detect_table_regions

    @property
    def extractor_version(self) -> str:
        fitz = self._fitz()
        return f"PyMuPDF/{fitz.VersionBind};MuPDF/{fitz.VersionFitz}"

    def make_input(self, document_bytes: bytes) -> ExtractionInput:
        if type(document_bytes) is not bytes:
            raise ExtractionValidationError("PDF input must be immutable bytes.")
        return ExtractionInput(document_bytes, PDF_MEDIA_TYPE, self.extractor_id,
                               self.extractor_version)

    def extract(self, request: ExtractionInput) -> ExtractionResult:
        return self.extract_structured(request).extraction

    def extract_structured(self, request: ExtractionInput) -> PdfExtractionOutput:
        _validate_request(request, self.extractor_id, self.extractor_version)
        source_digest = sha256(request.document_bytes).hexdigest()
        if request.media_type.split(";", 1)[0].strip().lower() != PDF_MEDIA_TYPE:
            diagnostic = _diagnostic(PdfDiagnosticCode.UNSUPPORTED_MEDIA_TYPE,
                "PyMuPdfExtractor accepts application/pdf only.", DiagnosticSeverity.ERROR)
            return self._failed(request, source_digest, (diagnostic,))
        if len(request.document_bytes) > self.limits.max_input_bytes:
            diagnostic = _diagnostic(PdfDiagnosticCode.INPUT_LIMIT_EXCEEDED,
                                     "PDF input exceeds the configured byte limit.",
                                     DiagnosticSeverity.ERROR)
            return self._failed(request, source_digest, (diagnostic,))
        try:
            fitz = self._fitz()
            document = fitz.open(stream=request.document_bytes, filetype="pdf")
        except Exception:
            diagnostic = _diagnostic(PdfDiagnosticCode.MALFORMED_PDF,
                                     "PDF could not be opened by the configured parser.",
                                     DiagnosticSeverity.ERROR)
            return self._failed(request, source_digest, (diagnostic,))

        try:
            if document.needs_pass:
                diagnostic = _diagnostic(PdfDiagnosticCode.ENCRYPTED_PDF,
                                         "Password-protected PDFs are not accepted by this adapter.",
                                         DiagnosticSeverity.ERROR)
                return self._failed(request, source_digest, (diagnostic,))
            return self._extract_open_document(document, request, source_digest, fitz)
        except Exception:
            diagnostic = _diagnostic(PdfDiagnosticCode.MALFORMED_PDF,
                                     "PDF extraction failed safely.", DiagnosticSeverity.ERROR)
            return self._failed(request, source_digest, (diagnostic,))
        finally:
            document.close()

    def _extract_open_document(self, document, request, source_digest, fitz) -> PdfExtractionOutput:
        diagnostics: list[PdfExtractionDiagnostic] = []
        page_metadata: list[PdfPageMetadata] = []
        pdf_blocks: list[PdfTextBlock] = []
        images: list[PdfImageObject] = []
        table_regions: list[PdfTableRegion] = []
        content_pages: list[PageContent] = []
        text_count = block_count = image_bytes_count = 0
        incomplete = False
        page_limit = min(document.page_count, self.limits.max_pages)
        if document.page_count > self.limits.max_pages:
            diagnostics.append(_diagnostic(PdfDiagnosticCode.PAGE_LIMIT_EXCEEDED,
                "PDF page count exceeds the configured limit; remaining pages were not processed.",
                DiagnosticSeverity.WARNING))
            incomplete = True

        stop_text = False
        stop_images = False
        for page_index in range(page_limit):
            page_id = f"page-{page_index}"
            page_number = page_index + 1
            try:
                page = document.load_page(page_index)
                page_metadata.append(_page_metadata(page, page_id, page_index, page_number))
            except Exception:
                diagnostics.append(_diagnostic(PdfDiagnosticCode.PAGE_EXTRACTION_FAILED,
                    "Page metadata could not be read.", DiagnosticSeverity.WARNING,
                    page_index, page_number))
                incomplete = True
                continue

            if not stop_text:
                try:
                    raw_blocks = page.get_text("blocks", sort=True)
                    (page_text, page_regions, page_blocks, page_pdf_blocks, used_chars,
                     hit_limit, geometry_diagnostics) = (
                        _make_text_blocks(raw_blocks, page_id, page_index, page_number,
                                          text_count, block_count, self.limits))
                    diagnostics.extend(geometry_diagnostics)
                    if geometry_diagnostics:
                        incomplete = True
                    if hit_limit is not None:
                        diagnostics.append(hit_limit)
                        incomplete = True
                        stop_text = True
                    text_count += used_chars
                    block_count += len(page_blocks)
                    if page_text.strip():
                        content_pages.append(PageContent(page_id, page_index, page_text,
                            tuple(page_regions), str(page_number), tuple(page_blocks)))
                        pdf_blocks.extend(page_pdf_blocks)
                    else:
                        code = (PdfDiagnosticCode.IMAGE_ONLY_OR_SCANNED
                                if _page_has_images(page) else PdfDiagnosticCode.EMPTY_PAGE)
                        message = ("Page has image content but no extractable native text; OCR is not performed."
                                   if code == PdfDiagnosticCode.IMAGE_ONLY_OR_SCANNED
                                   else "Page contains no extractable native text.")
                        diagnostics.append(_diagnostic(code, message, DiagnosticSeverity.WARNING,
                                                        page_index, page_number))
                        incomplete = True
                except Exception:
                    diagnostics.append(_diagnostic(PdfDiagnosticCode.PAGE_EXTRACTION_FAILED,
                        "Native text extraction failed for this page.", DiagnosticSeverity.WARNING,
                        page_index, page_number))
                    incomplete = True

            if not stop_images:
                image_items, image_diags, used_image_bytes, image_limit_hit = _extract_page_images(
                    page, page_id, page_index, page_number, len(images), image_bytes_count,
                    self.limits)
                images.extend(image_items)
                diagnostics.extend(image_diags)
                if image_diags:
                    incomplete = True
                image_bytes_count += used_image_bytes
                if image_limit_hit:
                    stop_images = True
                    incomplete = True

            if self.detect_table_regions:
                try:
                    found = page.find_tables()
                    for table_index, table in enumerate(found.tables):
                        bbox = _box(getattr(table, "bbox", None))
                        if bbox is not None:
                            table_regions.append(PdfTableRegion(
                                f"{page_id}-table-{table_index}", page_id, page_index,
                                page_number, bbox, "pymupdf_find_tables"))
                except Exception:
                    diagnostics.append(_diagnostic(PdfDiagnosticCode.TABLE_DETECTION_FAILED,
                        "Heuristic table-region detection failed; native text extraction may still be complete.",
                        DiagnosticSeverity.WARNING, page_index, page_number))

        if not content_pages:
            diagnostics.append(_diagnostic(PdfDiagnosticCode.NO_NATIVE_TEXT,
                "No page contained extractable native text; image bytes, if present, do not imply OCR.",
                DiagnosticSeverity.ERROR))
            extraction = make_extraction_result(
                input_digest=source_digest, extractor_id=request.extractor_id,
                extractor_version=request.extractor_version, status=ExtractionStatus.FAILED,
                pages=(), diagnostics=tuple(_to_extraction_diagnostic(d) for d in diagnostics
                                            if d.severity is DiagnosticSeverity.ERROR),
                warnings=tuple(d.message for d in diagnostics
                               if d.severity is DiagnosticSeverity.WARNING),
            )
        else:
            status = ExtractionStatus.PARTIAL if incomplete else ExtractionStatus.COMPLETE
            extraction = make_extraction_result(
                input_digest=source_digest, extractor_id=request.extractor_id,
                extractor_version=request.extractor_version, status=status,
                pages=tuple(content_pages),
                warnings=tuple(d.message for d in diagnostics
                               if d.severity is DiagnosticSeverity.WARNING),
                diagnostics=tuple(_to_extraction_diagnostic(d) for d in diagnostics),
            )
        return PdfExtractionOutput(extraction, source_digest, request.extractor_id,
            request.extractor_version, tuple(page_metadata), tuple(pdf_blocks), tuple(images),
            tuple(table_regions), tuple(diagnostics))

    def _failed(self, request, source_digest, diagnostics) -> PdfExtractionOutput:
        extraction = make_extraction_result(
            input_digest=source_digest, extractor_id=request.extractor_id,
            extractor_version=request.extractor_version, status=ExtractionStatus.FAILED,
            pages=(), diagnostics=tuple(_to_extraction_diagnostic(d) for d in diagnostics
                                        if d.severity is DiagnosticSeverity.ERROR),
        )
        return PdfExtractionOutput(extraction, source_digest, request.extractor_id,
            request.extractor_version, (), (), (), (), tuple(diagnostics))

    @staticmethod
    def _fitz():
        try:
            import fitz
        except ImportError as error:
            raise ExtractionValidationError(
                "PyMuPDF is required only when the PDF adapter is used; it is not installed here.") from error
        return fitz


def _validate_request(request, extractor_id, extractor_version):
    if type(request) is not ExtractionInput:
        raise ExtractionValidationError("An ExtractionInput is required.")
    if type(request.document_bytes) is not bytes:
        raise ExtractionValidationError("PDF input must be immutable bytes.")
    if not isinstance(request.media_type, str) or not request.media_type.strip():
        raise ExtractionValidationError("PDF request media_type must be a non-empty string.")
    if request.extractor_id != extractor_id or request.extractor_version != extractor_version:
        raise ExtractionValidationError("PDF request must preserve this adapter's exact parser identity and version.")


def _page_metadata(page, page_id, page_index, page_number):
    rect = page.rect
    return PdfPageMetadata(page_id, page_index, page_number, float(rect.width), float(rect.height),
                           int(page.rotation), _box(page.cropbox), _box(page.mediabox))


def _make_text_blocks(raw_blocks, page_id, page_index, page_number, current_chars,
                      current_block_count, limits):
    page_parts: list[str] = []
    regions: list[TextRegion] = []
    blocks: list[TextBlock] = []
    pdf_blocks: list[PdfTextBlock] = []
    geometry_diagnostics: list[PdfExtractionDiagnostic] = []
    page_chars = 0
    limit_diagnostic = None
    for raw in raw_blocks:
        if len(raw) < 7 or type(raw[6]) is not int or raw[6] != 0:
            continue
        raw_text = raw[4]
        if not isinstance(raw_text, str):
            continue
        # MuPDF blocks often carry one trailing line terminator. The adapter removes
        # only that terminator, then joins blocks by exactly one LF.
        text = raw_text.rstrip("\r\n")
        if not text.strip():
            continue
        separator = 1 if page_parts else 0
        block_id = f"{page_id}-block-{len(blocks)}"
        if current_block_count + len(blocks) >= limits.max_blocks:
            limit_diagnostic = _diagnostic(PdfDiagnosticCode.BLOCK_LIMIT_EXCEEDED,
                "Text block limit reached; remaining text blocks were not emitted.",
                DiagnosticSeverity.WARNING, page_index, page_number, block_id)
            break
        proposed_chars = current_chars + page_chars + separator + len(text)
        if proposed_chars > limits.max_text_characters:
            limit_diagnostic = _diagnostic(PdfDiagnosticCode.TEXT_LIMIT_EXCEEDED,
                "Text character limit reached; the current block and remaining text were not emitted.",
                DiagnosticSeverity.WARNING, page_index, page_number, block_id)
            break
        start = page_chars + separator
        page_parts.append(("\n" if separator else "") + text)
        end = start + len(text)
        blocks.append(TextBlock(block_id, len(blocks), start, end))
        regions.append(TextRegion(block_id, start, end))
        bbox = _box(raw[:4])
        if bbox is None:
            geometry_diagnostics.append(_diagnostic(PdfDiagnosticCode.TEXT_BLOCK_BBOX_UNAVAILABLE,
                "Text block was extracted but PyMuPDF did not provide a valid bounding box.",
                DiagnosticSeverity.WARNING, page_index, page_number, block_id))
        pdf_blocks.append(PdfTextBlock(block_id, page_id, page_index, page_number,
            len(blocks) - 1, text, start, end, bbox))
        page_chars += separator + len(text)
    return ("".join(page_parts), regions, blocks, pdf_blocks, page_chars,
            limit_diagnostic, geometry_diagnostics)


def _extract_page_images(page, page_id, page_index, page_number,
                         existing_count, existing_bytes, limits):
    output: list[PdfImageObject] = []
    diagnostics: list[PdfExtractionDiagnostic] = []
    used_bytes = 0
    limit_hit = False
    try:
        infos = page.get_image_info(xrefs=True)
    except Exception:
        return (), (_diagnostic(PdfDiagnosticCode.IMAGE_ENUMERATION_FAILED,
            "Embedded image occurrences could not be enumerated.", DiagnosticSeverity.WARNING,
            page_index, page_number),), 0, False
    for occurrence_index, info in enumerate(infos):
        image_id = f"{page_id}-image-{occurrence_index}"
        if existing_count + len(output) >= limits.max_images:
            diagnostics.append(_diagnostic(PdfDiagnosticCode.IMAGE_LIMIT_EXCEEDED,
                "Embedded image count limit reached; remaining image occurrences were not emitted.",
                DiagnosticSeverity.WARNING, page_index, page_number, image_id=image_id))
            limit_hit = True
            break
        xref = info.get("xref")
        if type(xref) is not int or xref <= 0:
            diagnostics.append(_diagnostic(PdfDiagnosticCode.IMAGE_BYTES_UNAVAILABLE,
                "Image occurrence has no extractable cross-reference; image bytes were not fabricated.",
                DiagnosticSeverity.WARNING, page_index, page_number, image_id=image_id))
            continue
        try:
            extracted = page.parent.extract_image(xref)
            encoded = extracted.get("image")
            if type(encoded) is not bytes or not encoded:
                raise ValueError("empty image bytes")
        except Exception:
            diagnostics.append(_diagnostic(PdfDiagnosticCode.IMAGE_EXTRACTION_FAILED,
                "Embedded image bytes could not be extracted.", DiagnosticSeverity.WARNING,
                page_index, page_number, image_id=image_id))
            continue
        if existing_bytes + used_bytes + len(encoded) > limits.max_image_bytes:
            diagnostics.append(_diagnostic(PdfDiagnosticCode.IMAGE_BYTES_LIMIT_EXCEEDED,
                "Embedded image byte limit reached; this and remaining image occurrences were not emitted.",
                DiagnosticSeverity.WARNING, page_index, page_number, image_id=image_id))
            limit_hit = True
            break
        bbox = _box(info.get("bbox"))
        output.append(PdfImageObject(image_id, page_id, page_index, page_number,
            occurrence_index, xref, bbox, encoded, sha256(encoded).hexdigest(),
            extracted.get("ext"), _positive_int(extracted.get("width")),
            _positive_int(extracted.get("height"))))
        used_bytes += len(encoded)
    return tuple(output), tuple(diagnostics), used_bytes, limit_hit


def _page_has_images(page):
    try:
        return bool(page.get_image_info(xrefs=True))
    except Exception:
        return False


def _box(value):
    try:
        result = tuple(float(item) for item in value)
    except (TypeError, ValueError):
        return None
    if len(result) != 4 or not all(isfinite(item) for item in result):
        return None
    return result


def _positive_int(value):
    return value if type(value) is int and value > 0 else None


def _diagnostic(code, message, severity, page_index=None, page_number=None,
                block_id=None, image_id=None):
    return PdfExtractionDiagnostic(code, message, severity, page_index, page_number,
                                   block_id, image_id)


def _to_extraction_diagnostic(value):
    return ExtractionDiagnostic(value.code, value.message, value.severity)

