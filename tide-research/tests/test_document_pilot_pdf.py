"""Synthetic, in-memory acceptance tests for the optional PyMuPDF adapter."""

from hashlib import sha256

import pytest

fitz = pytest.importorskip("fitz", reason="optional PyMuPDF dependency is not installed")

from tide.document_pilot import (  # noqa: E402
    DiagnosticSeverity, ExtractionInput, ExtractionStatus, ExtractionValidationError,
    ExtractionIdentity, InMemorySourceRevisionRepository, PageContent, PdfExtractionLimits,
    PdfImageObject, PdfTableRegion, PyMuPdfExtractor, RevisionIdentity, SourceIdentity,
    SourceRevision, TextBlock, TextRegion, run_extraction,
)
from tide.document_pilot.pdf_extract import PdfDiagnosticCode  # noqa: E402


def _image_bytes(color=0x60):
    pixmap = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 3, 3), 0)
    pixmap.clear_with(color)
    return pixmap.tobytes("png")


def _basic_pdf():
    document = fitz.open()
    first = document.new_page(width=300, height=400)
    first.insert_text((30, 40), "First page title")
    first.insert_text((30, 100), "Left text block")
    first.insert_text((180, 100), "Right text block")
    first.set_cropbox(fitz.Rect(10, 10, 290, 390))
    first.set_rotation(90)
    second = document.new_page(width=250, height=350)
    second.insert_text((25, 45), "Second page content")
    payload = document.tobytes()
    document.close()
    return payload


def _table_pdf():
    document = fitz.open()
    page = document.new_page(width=300, height=300)
    for x in (30, 130, 230):
        page.draw_line((x, 80), (x, 140))
    for y in (80, 110, 140):
        page.draw_line((30, y), (230, y))
    page.insert_text((40, 100), "A")
    page.insert_text((140, 100), "B")
    page.insert_text((40, 130), "1")
    page.insert_text((140, 130), "2")
    payload = document.tobytes()
    document.close()
    return payload


def _image_pdf(*, placements=1):
    document = fitz.open()
    page = document.new_page(width=300, height=300)
    stream = _image_bytes()
    for index in range(placements):
        x = 30 + index * 70
        page.insert_image(fitz.Rect(x, 50, x + 40, 90), stream=stream)
    payload = document.tobytes()
    document.close()
    return payload


def _empty_and_scanned_pdf():
    document = fitz.open()
    text_page = document.new_page(width=200, height=200)
    text_page.insert_text((20, 30), "Text page")
    document.new_page(width=200, height=200)
    image_page = document.new_page(width=200, height=200)
    image_page.insert_image(fitz.Rect(20, 20, 180, 180), stream=_image_bytes())
    payload = document.tobytes()
    document.close()
    return payload


def _encrypted_pdf():
    document = fitz.open()
    document.new_page().insert_text((30, 40), "secret")
    payload = document.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256,
                               owner_pw="owner-test", user_pw="user-test")
    document.close()
    return payload


def _extractor(payload, **kwargs):
    adapter = PyMuPdfExtractor(**kwargs)
    return adapter, adapter.make_input(payload)


def _diagnostic_codes(output):
    return {item.code for item in output.diagnostics}


def test_exact_byte_digest_parser_identity_and_existing_extractor_protocol():
    payload = _basic_pdf()
    adapter, request = _extractor(payload)
    output = adapter.extract_structured(request)
    generic_result = run_extraction(adapter, request)

    assert output.source_bytes_digest == sha256(payload).hexdigest()
    assert output.extraction.input_digest == sha256(payload).hexdigest()
    assert output.extractor_id == "pymupdf"
    assert output.extractor_version.startswith("PyMuPDF/")
    assert ";MuPDF/" in output.extractor_version
    assert output.extraction.extractor_version == output.extractor_version
    assert generic_result == output.extraction
    assert output.extraction.status is ExtractionStatus.COMPLETE


def test_page_order_text_blocks_and_bounding_boxes_are_deterministic():
    payload = _basic_pdf()
    adapter, request = _extractor(payload)
    first = adapter.extract_structured(request)
    second = adapter.extract_structured(request)

    assert first.extraction.pages == second.extraction.pages
    assert first.text_blocks == second.text_blocks
    assert tuple((page.page_index, page.page_id) for page in first.extraction.pages) == (
        (0, "page-0"), (1, "page-1"))
    assert "First page title" in first.extraction.pages[0].text
    assert "Second page content" in first.extraction.pages[1].text
    first_page_blocks = [block for block in first.text_blocks if block.page_index == 0]
    assert len(first_page_blocks) >= 2
    assert [block.order for block in first_page_blocks] == list(range(len(first_page_blocks)))
    assert all(block.text and block.page_number == 1 for block in first_page_blocks)
    assert all(len(block.bounding_box) == 4 and block.bounding_box[2] > block.bounding_box[0]
               and block.bounding_box[3] > block.bounding_box[1] for block in first_page_blocks)
    assert all(block.coordinate_system == first.pages[0].coordinate_system for block in first_page_blocks)


def test_page_dimensions_rotation_crop_and_media_boxes_are_preserved():
    adapter, request = _extractor(_basic_pdf())
    output = adapter.extract_structured(request)
    page = output.pages[0]

    assert page.page_number == 1
    assert page.rotation == 90
    assert (page.width, page.height) == (380.0, 280.0)
    assert page.crop_box == (10.0, 10.0, 290.0, 390.0)
    assert page.media_box == (0.0, 0.0, 300.0, 400.0)
    assert page.coordinate_system == "pymupdf-page-coordinates-points-top-left-unrotated-page"


def test_embedded_image_bytes_bbox_and_digest_are_exact_and_reproducible():
    adapter, request = _extractor(_image_pdf())
    first = adapter.extract_structured(request)
    second = adapter.extract_structured(request)

    assert len(first.images) == 1
    image = first.images[0]
    assert isinstance(image, PdfImageObject)
    assert image.page_id == "page-0" and image.page_number == 1
    assert image.bounding_box is not None
    assert image.encoded_bytes
    assert image.content_digest == sha256(image.encoded_bytes).hexdigest()
    assert (image.encoded_bytes, image.content_digest, image.bounding_box) == (
        second.images[0].encoded_bytes, second.images[0].content_digest,
        second.images[0].bounding_box)


def test_table_like_geometry_is_reported_only_as_a_heuristic_region():
    adapter, request = _extractor(_table_pdf())
    output = adapter.extract_structured(request)

    assert output.table_regions
    assert all(isinstance(region, PdfTableRegion) and region.is_heuristic
               and region.detection_method == "pymupdf_find_tables"
               for region in output.table_regions)
    assert not any(hasattr(region, "cells") for region in output.table_regions)


def test_empty_and_image_only_pages_are_diagnostic_and_output_is_partial_or_failed():
    adapter, request = _extractor(_empty_and_scanned_pdf())
    output = adapter.extract_structured(request)

    assert output.extraction.status is ExtractionStatus.PARTIAL
    assert tuple(page.page_index for page in output.extraction.pages) == (0,)
    assert PdfDiagnosticCode.EMPTY_PAGE in _diagnostic_codes(output)
    assert PdfDiagnosticCode.IMAGE_ONLY_OR_SCANNED in _diagnostic_codes(output)
    assert output.images and output.images[0].page_index == 2
    assert "OCR" in next(d.message for d in output.diagnostics
                         if d.code == PdfDiagnosticCode.IMAGE_ONLY_OR_SCANNED)

    image_adapter, image_request = _extractor(_image_pdf())
    image_only = image_adapter.extract_structured(image_request)
    assert image_only.extraction.status is ExtractionStatus.FAILED
    assert PdfDiagnosticCode.IMAGE_ONLY_OR_SCANNED in _diagnostic_codes(image_only)
    assert PdfDiagnosticCode.NO_NATIVE_TEXT in _diagnostic_codes(image_only)
    assert image_only.images  # Raw image data is available, but no OCR text is fabricated.


def test_malformed_encrypted_and_unsupported_inputs_fail_with_structured_diagnostics():
    adapter, request = _extractor(b"not a PDF document")
    malformed = adapter.extract_structured(request)
    assert malformed.extraction.status is ExtractionStatus.FAILED
    assert PdfDiagnosticCode.MALFORMED_PDF in _diagnostic_codes(malformed)

    encrypted_adapter, encrypted_request = _extractor(_encrypted_pdf())
    encrypted = encrypted_adapter.extract_structured(encrypted_request)
    assert encrypted.extraction.status is ExtractionStatus.FAILED
    assert PdfDiagnosticCode.ENCRYPTED_PDF in _diagnostic_codes(encrypted)

    pdf = _basic_pdf()
    wrong_media = ExtractionInput(pdf, "application/msword", adapter.extractor_id,
                                  adapter.extractor_version)
    unsupported = adapter.extract_structured(wrong_media)
    assert unsupported.extraction.status is ExtractionStatus.FAILED
    assert PdfDiagnosticCode.UNSUPPORTED_MEDIA_TYPE in _diagnostic_codes(unsupported)


def test_resource_limits_mark_partial_or_failed_without_reporting_complete_truncation():
    payload = _basic_pdf()
    page_adapter, page_request = _extractor(payload, limits=PdfExtractionLimits(max_pages=1))
    page_limited = page_adapter.extract_structured(page_request)
    assert page_limited.extraction.status is ExtractionStatus.PARTIAL
    assert len(page_limited.extraction.pages) == 1
    assert PdfDiagnosticCode.PAGE_LIMIT_EXCEEDED in _diagnostic_codes(page_limited)

    text_adapter, text_request = _extractor(payload,
        limits=PdfExtractionLimits(max_text_characters=5))
    text_limited = text_adapter.extract_structured(text_request)
    assert text_limited.extraction.status is ExtractionStatus.FAILED
    assert PdfDiagnosticCode.TEXT_LIMIT_EXCEEDED in _diagnostic_codes(text_limited)

    block_adapter, block_request = _extractor(payload, limits=PdfExtractionLimits(max_blocks=1))
    block_limited = block_adapter.extract_structured(block_request)
    assert block_limited.extraction.status is ExtractionStatus.PARTIAL
    assert PdfDiagnosticCode.BLOCK_LIMIT_EXCEEDED in _diagnostic_codes(block_limited)
    assert len(block_limited.extraction.pages[0].blocks) == 1

    input_adapter, input_request = _extractor(payload,
        limits=PdfExtractionLimits(max_input_bytes=len(payload) - 1))
    input_limited = input_adapter.extract_structured(input_request)
    assert input_limited.extraction.status is ExtractionStatus.FAILED
    assert PdfDiagnosticCode.INPUT_LIMIT_EXCEEDED in _diagnostic_codes(input_limited)


def test_image_count_and_byte_limits_emit_diagnostics_without_silent_completion():
    payload = _image_pdf(placements=2)
    count_adapter, count_request = _extractor(payload,
        limits=PdfExtractionLimits(max_images=1))
    count_limited = count_adapter.extract_structured(count_request)
    # The text extraction is FAILED because this synthetic file is image-only;
    # image limit diagnostics remain visible on the sidecar result.
    assert count_limited.extraction.status is ExtractionStatus.FAILED
    assert len(count_limited.images) == 1
    assert PdfDiagnosticCode.IMAGE_LIMIT_EXCEEDED in _diagnostic_codes(count_limited)

    bytes_adapter, bytes_request = _extractor(payload,
        limits=PdfExtractionLimits(max_image_bytes=1))
    bytes_limited = bytes_adapter.extract_structured(bytes_request)
    assert bytes_limited.extraction.status is ExtractionStatus.FAILED
    assert not bytes_limited.images
    assert PdfDiagnosticCode.IMAGE_BYTES_LIMIT_EXCEEDED in _diagnostic_codes(bytes_limited)


def test_explicit_normalization_adapter_feeds_existing_source_revision_repository():
    payload = _basic_pdf()
    adapter, request = _extractor(payload)
    output = adapter.extract_structured(request)
    normalized = output.to_normalized_extraction()
    source_revision = SourceRevision(
        "tenant-a", "test", "instance-a", "native-document",
        SourceIdentity("source-token"), RevisionIdentity("revision-token"), payload,
        output.source_bytes_digest,
        ExtractionIdentity(output.extractor_id, output.extractor_version,
                           output.extraction.input_digest, output.extraction.output_digest),
        (), normalized,
    )
    repository = InMemorySourceRevisionRepository()

    stored = repository.put(tenant_id="tenant-a", revision=source_revision)

    assert stored.extraction.pages[0].page_id == "page-0"
    assert stored.extraction_identity.extractor_id == "pymupdf"
    assert stored.extraction_identity.extractor_version == output.extractor_version
    assert stored.content_digest == sha256(payload).hexdigest()


def test_non_bytes_and_wrong_adapter_version_are_rejected_explicitly():
    adapter = PyMuPdfExtractor()
    with pytest.raises(ExtractionValidationError, match="immutable bytes"):
        adapter.make_input(bytearray(b"pdf"))
    request = adapter.make_input(_basic_pdf())
    wrong = ExtractionInput(request.document_bytes, request.media_type,
                            request.extractor_id, "different-version")
    with pytest.raises(ExtractionValidationError, match="exact parser identity and version"):
        adapter.extract_structured(wrong)

