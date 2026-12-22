# `document-geometry-v1`: physical diagram geometry interface

Status: **proposal for review** (branch `feature/arnold-diagram-geometry`). Owner: Arnold.
Required reviews: Abhishikth (multimodal consumer, document identity), Antony (only if geometry is later served
through authorized reads).

Implementation: `tide-research/document_extraction/geometry.py`, extractor **1.1.0**.

Corpora and tests:

| Corpus | Purpose | Tests |
|---|---|---|
| `tests/diagram_geometry_corpus.py` (`diagram-geometry-corpus-v1`) | acceptance | `tests/test_document_geometry.py` |
| `tests/diagram_qualification_corpus.py` (`diagram-qualification-corpus-v1`, generated) | qualification | `tests/test_geometry_qualification.py` |

Tight bounds are tested separately in `tests/test_geometry_tight_bounds.py`.

**Revision history**
- **1.0.0** (published at 830848a): the initial interface.
- **1.1.0** (additive): page `cropbox` and `visible`, primitive `marked_content`, and derived `tight_bbox`. The
  version bump changes every id, as §7 requires.

## 1. Relationship to `document-evidence-v1`

The `document-geometry-v1` extension adds to v1 and is versioned separately from it. It does not change v1.

- **v1 extractor unchanged.** `pdf.extract`, the v1 extractor identity (`aekos-pdf-extractor` 1.0.0), the evidence
  kinds, the locators and the `DRAWING_REGION` content (`primitives` counts, `interpretation: null`) are unchanged.
  A test asserts this.
- **Separate extractor.** Geometry comes from a second extractor, `aekos-pdf-geometry` 1.1.0. It reads the same
  immutable revision bytes and is keyed by the v1 **revision id**.
- **No new document identity.** No document, revision or canonical-key identity is defined here. The canonical
  document identity remains with Abhishikth.
- **Link back to v1.** Group membership and text boxes carry the v1 *structural path*. Given a v1 extraction id,
  `v1_locator(v1_extraction, path)` returns the exact v1 locator. The tests verify this against real v1 output.
- **Not yet served.** Geometry is not wired into `DocumentStore` or authorized reads (see §7).

## 2. Identities

All identities are deterministic and structural: none depends on coordinates. Each changes when the revision or
the extractor changes.

| Identity | Form | Digest of |
|---|---|---|
| Geometry extraction | `gex-<32 hex>` | `document-geometry-v1`, v1 revision id, geometry extractor identity digest |
| Primitive | `prm-<32 hex>` | interface, extraction id, page, content-stream ordinal |
| Text box | `gtx-<32 hex>` | interface, extraction id, page, text ordinal |

- **Extractor identity contents:** library versions and every setting, including the limits, the coordinate
  convention and the quantization.
- **Input checks:** a malformed revision id is refused. An optional `expected_sha256` refuses bytes that are not
  the claimed revision. The SHA-256 of the input is always recorded.

## 3. Coordinates

- **Page coordinates:** PDF points, origin at the top-left of the **displayed** page (after `/Rotate`), with y
  downward. This is the same convention pdfplumber uses and that v1 regions use.
- **Unit:** integer **centipoints**, rounded half to even. The quantization is declared in the extractor identity
  and in every record; it is not applied silently.
- **No clamping:** geometry outside the page keeps its coordinates. v1 clamps regions; this interface does not.
- **Mapping to user space:** each page records `user_to_page = (a, b, c, d, e, f)`, with `X = a·x + c·y + e` and
  `Y = b·x + d·y + f`, where `e` and `f` are in centipoints. It maps PDF user space (y up, unrotated) to page
  coordinates. It is derived from pdfminer's initial CTM and pdfplumber's `point2coord`.
  - `to_page(x, y)` applies the map, and `to_user(X, Y)` inverts it.
  - The raw `/MediaBox`, in user space, is recorded too.
- **Visible area (1.1.0):** the raw `/CropBox` is recorded when present. `visible` is the crop box, or the media
  box when there is no crop box, mapped into page coordinates through `user_to_page`. Geometry outside `visible`
  is kept; it is not dropped or clamped.

## 4. Records

**Page** fields:
- `page`, `rotation`, displayed `width` and `height`;
- raw `mediabox`;
- `user_to_page`;
- `operators`: a census of the page content stream;
- `unrepresented`: every operator whose effect is not represented, with its count and effect (§6);
- `groups`;
- `cropbox` (raw, user space, or `null`) and `visible` (page coordinates), both added in 1.1.0.

**Primitive** fields:

| Field | Meaning |
|---|---|
| `kind` | `line`, `rect` or `curve`: **the library's classification, not a meaning** |
| `segments` | ordered path operators exactly as the library reports them: `m`, `l`, `c` (cp1, cp2, end), `v` (cp2, end), `y` (cp1, end), `h`. A `re` operator arrives as `m l l l h`. `v` and `y` are **not** rewritten to `c`. |
| `bbox` | the library's box of on-curve points |
| `hull` | box of every path point including control points; always encloses the drawn path |
| `closed` | the path ends with `h`, or its last point equals its first |
| `style` | `stroke`, `fill`, `evenodd`, `linewidth`, `stroking_color`, `stroking_pattern`, `non_stroking_color`, `non_stroking_pattern`, `dash` (pattern, phase). Values are kept as the library parsed them. |
| `group` | v1 structural path `("page", n, "drawing", d)`, or `("page", n, "table", t)` if the primitive lies in a table |
| `provenance` | revision id, extraction id, page, `content_order`, `layout_class` (pdfminer class), `source_shape` (operator string of the painted subpath, e.g. `mllll`), `figures` (enclosing form XObject names) |
| `marked_content` | (1.1.0) `{tag, mcid}`: the innermost marked-content tag and MCID as the library reports them (e.g. `OC`, `Layer`). The optional-content group a `BDC` names is **not** resolved, and visibility is not evaluated. |
| `derived.tight_bbox` | (1.1.0) derived geometry: the exact extent of the drawn path (cubic extrema; `v` and `y` with their implicit control points). Rational extrema are computed exactly, irrational ones in floating point, then rounded outward to whole centipoints, so the box is never smaller than the path and at most 1 cpt larger per side. It is clipped to `hull`. A box is not a shape: overlapping boxes do **not** mean that paths intersect. |
| `interpretation` | always `null` |

**Text box** fields:
- `bbox`, `text`, `box_class`, `char_count`;
- `upright_chars`;
- `char_rotations`: the distinct glyph baseline angles, in degrees counter-clockwise, PDF y-up;
- `v1_path`: the v1 text block it is, or `null` when it lies inside a table;
- `linked_shapes`: always `null`.

**Group** fields:
- the v1 path, member primitive ids, and box;
- the v1 counts;
- `basis`: "bounding boxes within 2.0 pt (geometric only)".

## 5. What the interface does not do

The interface:
- does not infer relationships;
- does not interpret connectors, arrows or labels;
- does not assign a direction;
- does not link text to shapes;
- does not use OCR or vision.

Grouping is v1's proximity clustering, reported as co-location. A crossing, a containment or a touch is **not** a
connection. A test walks the whole serialized output and asserts that no key such as `direction`, `arrow`,
`source`, `target`, `connects`, `label` or `relationship` exists.

## 6. Operators reported as unrepresented

| Operator | Effect |
|---|---|
| `sh` | shading painted directly; no geometry emitted |
| `W`, `W*` | clipping path not applied; primitives may extend beyond the visible area |
| `Do` | form content is flattened, with only the form name as provenance; images are not primitives |
| `BI` | inline image; not a geometric primitive |
| `d0`, `d1` | Type 3 glyph procedures; glyph geometry is not emitted |
| `gs` | extended graphics state; transparency and blend modes ignored, line style keys may be partly applied |
| `cs`, `CS` | colour components kept without their colour space |
| `Tr` | text rendering mode not reflected |
| `BDC`, `BMC` | optional content and layers not evaluated; hidden geometry may be reported |

The census covers the page content stream only, not the content of forms.

## 7. Compatibility and versioning rules

- **Additive changes** keep `document-geometry-v1` and bump the extractor version. Adding a field is an
  additive change.
- **Breaking changes** need `document-geometry-v2`. These include changing the meaning of a field, the
  coordinate convention, the quantization or the identity derivation.
- **1.1.0 bump:** this was an additive bump: fields were added, none changed. No geometry had been persisted
  under 1.0.0.
- **Library upgrades** change the extractor identity, and with it every id. This is intended: ids are only
  guaranteed stable for one revision and one extractor.
- **Serving through `DocumentStore`** (persisting geometry and authorized reads) is a separate proposal. It would
  bind each primitive as the derivative resource `<parent_resource>#<prm id>`, mirroring v1, and requires
  Antony's review before implementation.
