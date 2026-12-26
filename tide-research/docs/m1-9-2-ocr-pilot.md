# M1.9.2 OCR integration pilot

**Status: Completed integration pilot — production OCR qualification outstanding.** The injected-engine OCR path is implemented and its end-to-end typed artifact registration passed. This status does not claim real OCR quality or production readiness.

## Implemented behavior

`OCRAdapter` accepts an engine implementation by dependency injection. Before calling it, the adapter checks the request tenant against the exact source reference, validates the registered PDF locator, verifies the registered parent asset and its bytes digest, and enforces configured byte and page-dimension limits. Engine responses are validated for identity, geometry, confidence shape, and configured output, block, and word limits. Failures return text-free public errors.

Successful results are serialized as a separate `OCR_TEXT` / `OCR_TRANSCRIPTION` derived multimodal artifact and registered through the existing M1.9.1 `MultimodalAssetRepository.put` path. The artifact retains the exact parent asset link, source reference, locator, input and output digests, engine identity/version, preprocessing version, diagnostics, and confidence uncertainty. It does not modify or merge into native PDF extraction. Existing M1.9.1 validation was not changed.

## Coordinates

The OCR adapter compares the locator coordinate identifier to the existing `PDF_COORDINATE_SYSTEM` constant. OCR boxes are interpreted as normalized values in the registered page-region locator and mapped affinely into that locator's PDF page-point bounding box. End-to-end tests verify this mapping and successful registration with the pilot's `unrotated-page` coordinate identifier. Unsupported coordinate identifiers are rejected.

Only this normalized-region mapping is supported. Arbitrary pixel dimensions, image crop transforms, deskew, perspective correction, and image rotation transforms are not implemented or claimed. Page rotation metadata is validated through the registered locator; it does not imply a transformation of OCR input coordinates.

## Engine qualification and fixtures

The OCR test engine is deterministic, injected, and synthetic. It verifies adapter contracts, not OCR recognition. The SVG fixture contains authored text at varied sizes and a rotated/low-opacity sample, but it does not demonstrate any engine's ability to recognize that text. No accuracy evaluation has been performed.

Tesseract was not found on `PATH` or through the workspace virtual environment. `paddleocr` was absent from both the active Python and workspace virtual environment. No model or dependency was installed or downloaded. No real OCR engine is available or qualified.

## Verification

Environment: Windows, Python 3.13.11, pytest 9.1.1. The default pytest temp base under `C:\Users\alena\AppData\Local\Temp\pytest-of-alena` is inaccessible to this process and produces setup `PermissionError`s. Running against a fresh dedicated temp directory succeeded.

Exact full-suite command:

```powershell
pytest -q tide-research/tests --basetemp=C:\Users\alena\AppData\Local\Temp\m192-pytest-pyxf92rr
```

Result: **432 passed, 4 skipped, 0 failed, 0 errors; exit code 0** (161.68 seconds).

Additional checks: OCR tests **8 passed**; document-pilot tests **77 passed**; end-to-end typed artifact registration passed; `git diff --check` passed. The OCR suite includes successful registration/retrieval assertions, unsupported coordinate rejection, text-free denial/failure behavior, and a duplicate-artifact registration rejection.

## Remaining limitations

Production OCR qualification, recognition accuracy evaluation, real-engine resource behavior, and support for non-normalized or transformed image coordinate spaces remain outstanding. Authorization is not granted or inherited through OCR artifact registration. The in-memory M1.9.1 repository remains a pilot registration boundary.
