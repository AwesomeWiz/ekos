# M1.8 PDF extraction readiness assessment

**Status: inspection only.** No PDF extractor, dependency, interface, test, fixture,
Oracle, compiler, A2/A3, or shared contract was changed. No package was installed
and no test suite was run. A small synthetic PDF was created and parsed entirely in
memory with the active Python interpreter to verify the installed library's APIs.

## Environment and dependency findings

The project-local `tide-research/pyproject.toml` contains pytest configuration only;
it has no `[project]` metadata or dependency declaration. `backend/requirements.txt`
lists the application stack but no PDF parser or OCR dependency. No other
requirements or lock manifest was found in the workspace inventory.

The interpreter used by `python` and pytest in this workspace is
`C:\Users\alena\miniconda3\python.exe` (Python 3.13.11). It has:

| Package/tool | Active interpreter finding | Project declaration |
| --- | --- | --- |
| PyMuPDF (`fitz`) | **Installed 1.28.0**, bound to MuPDF 1.29.0 | None |
| pypdf | Not installed | None |
| pdfplumber | Not installed | None |
| pdfminer.six | Not installed | None |
| pytesseract / OCRmyPDF | Not installed | None |
| Tesseract executable and tessdata | Not available; OCR call reports “No tessdata specified and Tesseract is not installed” | None |
| EasyOCR, PaddleOCR, RapidOCR, PyTorch | Not installed | None |
| Pillow / OpenCV | Pillow 12.1.0 and opencv-python 4.13.0.90 installed | None |

The workspace `.venv` uses Python 3.13.11 but has **none** of PyMuPDF, pypdf,
pdfplumber, pdfminer.six, OCRmyPDF, pytesseract, or Pillow. Thus PyMuPDF is
available in the active global/Miniconda interpreter only; a clean project
environment cannot currently reproduce that result from declared dependencies.
No `tesseract`, `ocrmypdf`, `pdftoppm`, `pdfinfo`, `pdftotext`, `pdfimages`,
`mutool`, Ghostscript, or qpdf executable was found on PATH.

`tide-research/tide/document_pilot/normalization.md` still says no PDF parser is
available. That statement is stale for the active Miniconda interpreter, but
remains true for the project `.venv` and declared dependencies. This assessment
does not change that existing file.

## Existing interface compatibility

The pilot has a replaceable `Extractor` protocol. It accepts an immutable
`ExtractionInput` containing document bytes, media type, extractor ID, and version,
and must return an immutable `ExtractionResult`. `run_extraction` binds the result
to the supplied bytes and adapter version, validates it, and checks the pilot's
output digest. The current `Utf8TextExtractor` supports only UTF-8 plain text; its
existing test explicitly confirms it does not claim PDF or DOCX support.

The current result model is compatible with basic PDF text extraction:

- `ExtractionResult` contains ordered pages, status, diagnostics and warnings.
- `PageContent` contains page ID/index/label, one text string, ordered regions and
  ordered text blocks.
- `TextRegion` and `TextBlock` contain only IDs and half-open offsets into the page
  text. Offsets are Python Unicode code-point offsets, not PDF coordinates or byte
  offsets.
- M1.1 normalization preserves original extraction text and maps each page's
  original and normalized character offsets. It does not parse PDFs or preserve
  non-text structures.
- M1.2 `SourceRevision` retains the original PDF bytes and normalized extraction
  under exact provisional source/revision identities. It does not retain parser
  page geometry or extracted image objects as typed fields.
- M1.3 `SourceLocator` can identify a page, region, or text block and an optional
  text span. It cannot express a bounding box, image occurrence, table cell, crop
  box, or coordinate transform.
- M1.4–M1.7 lineage, citations, authorization and preview use those existing exact
  identities and text locators. They have no PDF-specific geometry or image
  concepts. An image/table extension must not make existing text locator meaning
  ambiguous.

`run_extraction` currently expects the exact `ExtractionResult` type. A PDF
implementation should therefore implement the existing `Extractor.extract`
contract for text/page/block output. PDF-only geometry, image, and table structures
need a separate typed extension result or sidecar, explicitly keyed to the same
extractor version and page/block identities; stuffing them into an opaque text
metadata string would not provide a robust locator contract. Any extension must
state whether its data participates in output-integrity digests and revision
retention. No such choice is made here.

## Active PyMuPDF capability probe

An in-memory document with selectable text, a ruled 2×2 table, an embedded raster
image, and a 90-degree page rotation was parsed by PyMuPDF 1.28.0. The installed
binding exposes `Page.get_text`, `Page.find_tables`, `Page.get_image_info`,
`Page.get_images`, `Page.get_image_rects`, `Document.extract_image`, OCR entry
points, and page `rect`, `mediabox`, `cropbox`, `rotation` and transform properties.
The synthetic probe found page text and block bounding boxes, detected the drawn
table, returned image occurrence geometry and extracted its encoded image bytes,
and reported page boxes and rotation. Table output ordering in this single synthetic
probe is not a reading-order guarantee.

## Capability matrix

| Capability | Available in active interpreter? | Available in current pilot result? | Readiness and qualification |
| --- | --- | --- | --- |
| Per-page native text | Yes, with `Page.get_text(...)` | Yes, as `PageContent.text` | Practical for PDFs with extractable text. Empty-text pages cannot be represented as ordinary valid pages by current validator. |
| Ordered text blocks | Yes, `get_text("blocks", sort=True)` or `get_text("dict")` | Yes, text order/offsets only | Coordinate sorting is a heuristic; multi-column, sidebars, footnotes, tables and unusual writing directions may not match semantic reading order. Current `TextBlock` has no bbox. |
| Block bounding boxes / page coordinates | Yes, block/span `bbox` values in PyMuPDF page coordinates | No | Geometry can be collected, but needs a typed extension and a documented coordinate origin, units, rotation/crop transforms, and conversion rules before it can be cited. |
| Basic table structures | Yes, `Page.find_tables()`; the synthetic ruled grid produced cell text | No table model | Heuristic geometric/text grouping, not a guaranteed semantic table parser. Borderless, merged, rotated, multiline and nested cells need fixtures and explicit quality rules. |
| Embedded image objects | Yes, image resource/info APIs and `Document.extract_image(xref)` | No | Probe returned an image occurrence bbox and raw encoded image payload. Reused xrefs can have multiple placements; masks, inline images, clipping, transparency and vector artwork need explicit treatment. |
| Page dimensions, rotation, crop box | Yes, page `rect`, `mediabox`, `cropbox`, `rotation`, and transform APIs | No | Probe distinguished a rotated page's visible rect from its media/crop boxes. Coordinate transforms must be retained or normalized explicitly. |
| OCR for scanned/image-only pages | **No operational OCR** | No | PyMuPDF exposes an OCR method, but invoking it fails because Tesseract and tessdata are absent. Image-only pages yield no native text without OCR. |
| Encrypted PDF opening | Library API can authenticate with a supplied password | No password flow | A synthetic encrypted document reported password protection and accepted a supplied password. `ExtractionInput` has no password/credential field; do not prompt, guess, log or silently bypass encryption. Define a secure credential adapter first. |

Raw image extraction is an API capability, not a proposed policy to copy all image
bytes into `ExtractionResult` or audit records. A production image locator would
need page identity, occurrence identity (not just shared xref), bbox/transform,
mask treatment, bytes/digest strategy, authorization, retention and preview rules.

## Parser and document limitations

- **Scanned/image-only files:** No OCR runtime is installed. Native extraction
  returns no text for image-only pages. Current validation requires non-empty text
  and blocks for every included page; omitting such pages would need explicit
  partial-extraction diagnostics and a rule for page-index gaps. Do not fabricate
  text, blocks or locators. OCR requires an owner-approved engine, language data,
  versioning and confidence/abstention semantics.
- **Encrypted files:** MuPDF can request and authenticate a password, but the pilot
  has no credential channel. Reject password-required files safely until credential
  handling, permission semantics and secret lifetime are designed. Do not persist
  passwords in source metadata or diagnostics.
- **Malformed/adversarial files:** A native parser may reject, repair, or partially
  interpret malformed structures. Bound parsing and reject structural errors or
  ambiguous output with generic diagnostics. Build malformed/corrupt fixtures and
  pin parser versions before relying on repair behavior. Avoid exposing parser
  traces or source text in diagnostics.
- **Rotated/cropped pages:** PyMuPDF provides rotation and page-box transforms, but
  text geometry and visible page geometry use coordinate transforms that must be
  normalized deliberately. Keep native boxes and the declared transform; do not
  infer visual coordinates from text offsets or fabricate page regions.
- **Image and vector content:** Extractable raster objects do not represent every
  visible mark. Vector drawings, clipping paths, masks, inline images and repeated
  image resources need separate handling. `get_images()` resources alone are not
  a complete inventory of visible page content.
- **Text fidelity/order:** PDF text order, ligatures, glyph maps, reading order and
  whitespace can be imperfect or absent. `sort=True` is a deterministic geometric
  ordering aid, not proof of semantic order. Table detection and text geometry are
  heuristic and may vary across parser versions.

## Security and resource limits

PDF bytes are untrusted native-parser input. A future extractor should set explicit
maximum input bytes, page count, extracted characters/blocks, image count, per-image
dimensions and decoded pixel budget, total output bytes, wall time and memory.
Guard against decompression bombs, huge object graphs, pathological fonts/streams,
deeply nested structures and parser hangs. Parse in a constrained worker/process
with bounded memory and time where deployment allows; do not make network requests
or follow embedded URLs/actions. Avoid uncontrolled temporary files, password
logging, raw content in exceptions/audits, and unbounded `get_pixmap` rendering.
Reopen only exact retained source revision bytes, and apply the existing M1.5/M1.7
authorization boundary before returning content or derived assets. These are
recommendations, not implemented controls.

## Recommended replaceable interface

1. Add a `PyMuPdfExtractor` adapter implementing the existing `Extractor` protocol.
   Accept only `application/pdf`; open the supplied immutable bytes in-memory;
   reject password-required input until a separate secure credential contract
   exists; emit deterministic page IDs/indexes and text blocks/regions with offsets
   computed from one documented block-join rule; produce the existing
   `ExtractionResult` through `make_extraction_result`; and pass through
   `run_extraction`/existing validation and normalization unchanged.
2. Keep page/block bboxes, page boxes/rotation, tables, and image occurrences in an
   optional immutable `PdfStructure` extension keyed by extractor version and
   `(page_id, block_id/image_occurrence_id)`. Preserve coordinate units and native
   transforms. Do not claim these assets are locatable by existing `SourceLocator`
   until an approved geometry locator contract exists.
3. Start with synthetic, independently authored fixtures for selectable-text
   multi-page, columns, vector table, rotated/cropped page, embedded/reused image,
   image-only scan, encrypted input, malformed input, and Unicode/ligature cases.
   Keep `known_two_page.txt` and its expected offsets unchanged. Any binary fixture
   should be small, license-clear, and have a documented expected output manifest.
4. Version the parser adapter independently of source, document revision and
   extraction identities. Keep raw-PDF content digest, parser output integrity
   digest, provider revision token, projection identity and derivative identity
   distinct and injectable. Pin PyMuPDF in a project dependency manifest only after
   owners approve the dependency and supported version range.
5. Add OCR, image citation, geometry citations and table semantics as separate
   decisions/milestones. The current environment is not OCR-ready, and the existing
   text citation model cannot represent those modalities.

## Unsupported capabilities and unresolved decisions

Not currently available: declared/reproducible PDF dependencies; OCR; password
credential handling; typed geometry/table/image results; geometry/image/table
locators and citation output; validated visual reading order; production resource
limits or parser isolation; durable parser/version metadata; and approved PDF
diagnostic, retention or serialization contracts.

Owners still need to decide the supported parser/version and supply-chain policy;
whether parser upgrades change extraction identity or produce a new source revision;
which PDF text order and whitespace transformations are acceptable; partial-page
and image-only behavior; OCR engine/languages/confidence rules; encrypted-file
handling; coordinate system, page-box and rotation semantics; image masks and
multi-placement identity; table cell/grouping fidelity; image/table authorization
and preview; resource limits and sandboxing; binary fixture licensing; and whether
geometry/assets participate in revision storage and integrity digests. Abhi's
canonical source/resource mapping and shared encoding decisions and Arnold's exact
revision/storage/lifecycle decisions remain unresolved; Antony's resource binding,
authorization and preview/revocation semantics remain unresolved. This report does
not resolve or imply approval of any of them.
