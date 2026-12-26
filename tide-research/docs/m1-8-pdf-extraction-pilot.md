# M1.8 PDF extraction pilot

**Status: experimental and replaceable.** This adapter adds native PDF text plus a PDF-only structural sidecar to the isolated document pilot. It does not establish a production extraction or authorization contract.

## Interface and identity

`tide.document_pilot.pdf_extract.PyMuPdfExtractor` accepts immutable `bytes` through `make_input()` or an existing `ExtractionInput`. It implements the pilot `Extractor.extract()` protocol, returning the existing immutable `ExtractionResult`, and offers `extract_structured()` for the additional immutable `PdfExtractionOutput` sidecar. The explicit `to_normalized_extraction()` bridge feeds the existing M1.1 normalizer. The parser is imported lazily; non-PDF pilot use does not require it.

The adapter accepts `application/pdf`, hashes the exact original bytes with SHA-256, and binds the result to the installed PyMuPDF and MuPDF versions (for example, `PyMuPDF/1.28.0;MuPDF/1.29.0`). These are provisional processing metadata. They are not source identity, source revision identity, extraction identity, derivative identity, or a canonical serialization format. Existing extraction validation and source revision APIs remain the authority for their current pilot-level checks. PDF structure and image bytes are not retained by `SourceRevision`.

## Extraction guarantees

- Pages are processed in input order and numbered from one; page indices begin at zero. IDs (`page-N`, `page-N-block-N`, `page-N-image-N`) are stable within a given extraction and parser version, not across parser upgrades.
- Native text comes from PyMuPDF text blocks requested with geometric sorting. Empty block terminators are removed and non-empty blocks are joined with exactly one LF. Page text offsets use Python Unicode code-point indices. Geometric sorting is deterministic assistance, not semantic reading-order assurance.
- Each structural text block includes its text, page association, order, offsets and bbox when valid. A missing/invalid bbox is represented as `None` with a diagnostic; no geometry is inferred from text offsets.
- Page dimensions, rotation, crop box and media box are recorded when the parser provides them.
- Text/image bounding boxes use PyMuPDF page-coordinate points with a top-left origin and unrotated page coordinates (`pymupdf-page-coordinates-points-top-left-unrotated-page`). Page width/height come from PyMuPDF `page.rect` and therefore describe its visible rectangle after page rotation; rotation is also recorded separately. Crop/media boxes are retained in PyMuPDF-returned box order. No conversion to screen, crop-relative, rotated, or shared locator coordinates is performed. Consumers must not assume the existing `SourceLocator` can address these bboxes.
- Image output represents enumerated image occurrences. It carries the page, occurrence ID, xref when available, bbox when available, extracted encoded bytes, SHA-256 of those bytes, and format/dimensions when reported. Repeated placements may refer to the same underlying resource. This is not an inventory of all visible raster/vector content; masks, clipping and inline/unreferenced images may not be represented. Images are not OCRed or interpreted.
- `Page.find_tables()` may provide geometric table regions. Results are labeled heuristic and contain only a bounding box and detector name. The adapter does not return semantic table structure, cells, or inferred text-to-cell mappings.
- Output is immutable. Diagnostics are structured, generic, and do not include source text or parser exception details.

## Diagnostics and resource limits

`PdfExtractionLimits` provides configurable positive-integer per-call caps for input bytes, pages, native text characters, text blocks, image occurrences and total emitted image bytes. When a cap is hit, the adapter emits a specific warning and marks text extraction `PARTIAL` where text remains; it never labels a truncated result complete. Image and table sidecar processing may continue independently after text limits. Image-only or empty pages are diagnosed. A file with no native-text pages has `FAILED` extraction status even if image bytes were found; the structured sidecar may still describe those images. Malformed/open failures, encrypted PDFs, unsupported media, page failures and missing image bytes have generic diagnostics. If individual page or image operations fail, remaining work continues when possible and the result is partial.

These are output ceilings, not a parser sandbox. The implementation does not enforce wall-clock, memory, decoded pixel, object graph, per-image dimension, or CPU limits, and parsing occurs in-process. Untrusted PDFs can therefore consume significant resources. Deployment would require isolation and broader resource controls before exposure to hostile inputs.

## Dependencies and unsupported behavior

PyMuPDF 1.28.0 was present in the active Miniconda interpreter during implementation, with MuPDF 1.29.0. It is not declared by the project manifests and is absent from the workspace `.venv`. No dependency was installed or added. The pilot therefore cannot promise reproducibility in a clean environment. The adapter's exact runtime version is carried in each request/result; `make_input()` raises a clear pilot validation error if the library is unavailable.

No OCR is performed. Image-only/scanned pages yield no native text and are marked accordingly. Password-protected PDFs are rejected; there is no password or credential flow. Malformed files may be rejected or partially interpreted according to parser behavior. Reading order, glyph/ligature fidelity, image inventory, geometry under crop/rotation, and heuristic table-region quality are not guaranteed beyond the returned parser values and diagnostics. The adapter does not provide page rendering, image understanding, semantic tables, PDF locator/citation output, persistence of the structural sidecar, or preview authorization.

## Provisional assumptions and unresolved contracts

This work preserves the existing text extraction and source-revision interfaces and does not alter identity, digest, locator, lineage, citation, authorization or preview strategy. SHA-256 is used locally for exact input/image byte checks only. The PDF sidecar is keyed to extractor version and per-extraction IDs but has no approved persistence, integrity-digest, retention, or serialization contract. The coordinate convention is an adapter-local declaration, not an approved cross-system coordinate contract. The text-block join and page ID rules are local conventions.

Owners still need to approve the dependency source/version range, parser upgrade and extraction identity rules, PDF revision/retention behavior, sidecar persistence and digest coverage, coordinate transforms and geometry locators, image resource versus occurrence identity, masks/inline images, table-region quality, page-gap and partial-result semantics, password handling, OCR engine/languages/confidence policy, and sandbox/resource limits. Citation and preview support for geometry or image assets is unresolved, as are production authorization and resource access semantics. This pilot claims no compatibility with A1/A2/A3 or any production interface.

## Verification

Synthetic PDFs are generated in-memory by `tests/test_document_pilot_pdf.py`; no binary fixtures or manifest dependencies were added. The tests cover multipage text and ordering, blocks and boxes, rotated/cropped page metadata, heuristic table regions, embedded-image bytes/digests, empty and image-only pages, malformed/encrypted input, configured caps, generic extraction compatibility, normalization/source-revision adaptation, and invalid adapter identity. Broader pilot and full-suite results are reported with the implementation change.

