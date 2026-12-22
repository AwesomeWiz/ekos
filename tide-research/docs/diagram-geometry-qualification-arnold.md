# Diagram geometry qualification and interface hardening

**Summary**
- **Branch:** `feature/arnold-diagram-geometry`. **Baseline:** 830848a (published, CI passed).
- **Owner:** Arnold. **Date:** 2026-12-22.
- **Status:** generated-document qualification and extractor 1.1.0 are **accepted for controlled integration**
  (§11). Real-world qualification is **not** accepted. Published on this branch only; nothing is merged.
- **Handover index for Abhishikth:** §11 decisions, §12 identity, §13 conventions and serialized examples,
  §14 visibility and text limitations, §6 performance, §8 authorization, §10 regression, §15 GO/NO-GO.

## 0. Blocker: no real-world PDFs

**No team-supplied technical PDFs were available.** None exist in the repository or the workspace, and none were
provided. **Real-world qualification has therefore not been done**, and nothing below claims it.

As the brief directs, the generated corpus was extended instead. The new corpus, `diagram-qualification-corpus-v1`,
reproduces the drawing structures of real technical diagrams. To unblock real-world qualification, the team needs
to supply authorized PDFs: exports from Visio, draw.io, PowerPoint, Lucidchart, Enterprise Architect and CAD tools,
plus scanned diagrams (see §9).

## 1. Field-level compatibility matrix

The matrix covers the published 1.0.0 extractor and the 1.1.0 changes proposed here. The status codes are:
- **S**: supported;
- **P**: partially supported;
- **U**: unavailable from the PDF library;
- **X**: requires an additive extension that is not implemented.

Every claim was checked against the serialized output and the library source. Nothing the library does not
expose is claimed.

| Field | Status | Where | Basis and limits |
|---|---|---|---|
| Stable primitive identity | S | `prm-` id | Structural (page, content-stream ordinal); stable for one revision and one extractor. The 1.1.0 bump changed every id, as intended. |
| Immutable document revision identity | S | `revision_id`, `revision_sha256` | v1's `rev-` id, reused. The bytes' SHA-256 is recorded, and `expected_sha256` refuses other bytes. |
| Page identity | S (1.1.0) | `page` plus `v1_locator(ext, ("page", n))` | The page number within the revision, linked to the v1 `PAGE` locator. No new page id. |
| Drawing-group membership | S | `group`, page `groups` | v1 proximity clustering (2 pt). **Co-location, not connection.** |
| Ordered path segments | S | `segments` | As the library reports them. A path with several subpaths is split into one primitive per subpath (L-G2, measured: PDFium keeps 1 object where pdfminer emits 2). |
| Line endpoints | S | `segments` of `line` primitives | Exact: 0 cpt error. |
| Bézier control points | S | `c` (cp1, cp2, end), `v` (cp2, end), `y` (cp1, end) | Raw; `v` and `y` are not rewritten. 102 of 102 control points match the spec. |
| Shape bounds | S | `bbox` | The library's box of **on-curve** points: misses the bulge of a curve (L-G1). |
| Control-point hull bounds | S | `hull` | Always encloses the path. |
| Tight curve bounds | S (1.1.0, derived) | `derived.tight_bbox`, `tight_bounds()` | Exact extrema, rounded outward to whole cpt; see §2. |
| Open and closed status | S | `closed`, `source_shape` | Per subpath (not per compound path, L-G2). |
| Stroke width | S, with caveat | `style.linewidth` | pdfminer starts at 0 rather than the PDF default 1.0 when no `w` operator sets it (L-G5); the census shows whether `w` occurs. |
| Stroke colour | S, with caveat | `style.stroking_color`, `stroking_pattern` | Components without their colour space (L-G4). Agrees with PDFium on 113 of 113 primitives. |
| Fill colour | S, with caveat | `style.non_stroking_color`, `evenodd`, `fill` | As for stroke colour; the fill rule agrees with PDFium. |
| Dash patterns | S | `style.dash` | Pattern and phase. Agrees with PDFium, including the phase variants. |
| **Opacity** | **U** (library); X | — | pdfminer does not apply the ExtGState `CA`/`ca`; `gs` is reported as unrepresented. PDFium **does** expose it (2 of 2 translucent shapes detected). Needs a second engine or our own ExtGState interpretation. |
| Drawing order | S | `provenance.content_order` | A global painting order per page; forms are flattened in place. |
| **Clipping information** | **P**; X | page `unrepresented` (`W`, `W*` counts) | pdfminer ignores clipping, so no clip path per primitive. Clipped and invisible geometry is still reported (tested). PDFium exposes the clip path of each object. |
| Coordinate transforms | P | page `user_to_page`, `to_page`, `to_user` | Page-level map supported. The CTM of an individual object or form is not exposed (points arrive already transformed). |
| Page rotation | S | `rotation`, `width`, `height`, `user_to_page` | 0, 90, 180 and 270 degrees; hand-verified at 90 and 270. |
| Crop and visible area | S (1.1.0) | `cropbox`, `visible` | Mapped through `user_to_page`, including on a rotated, cropped page. |
| Text bounds | S | text `bbox` | The library's layout boxes. |
| Text orientation | S | `char_rotations`, `upright_chars` | Glyph baseline angles. |
| Exact text | **P** | text `text` | Horizontal labels: 40 of 40 exact. Rotated text is split into several boxes and reordered (L-G9: one label became 4 boxes; glyphs preserved). Boxes come in the library's reading order, not drawing order. Glyph-level records: X (not implemented). |
| Primitive provenance | S | `provenance` | Revision, extraction, page, order, pdfminer class, source shape, enclosing forms. |
| Layers and marked content | P (1.1.0) | `marked_content` | The innermost tag and MCID; agrees with PDFium marks. The optional-content group is **not** resolved, and visibility is not evaluated. |

## 2. Tight curve bounds: assessment

**Decision: justified, and implemented as derived geometry.** Raw segments and `hull` are unchanged.

**Method**
- **Lines:** endpoints.
- **`c` segments:** the roots of B′(t) = 0 in (0, 1), per axis, from integer centipoint control points.
- **`v` and `y`:** use their implicit control points (current point; end point).
- **Precision:**
  - The discriminant is computed in exact integer arithmetic.
  - Rational roots are evaluated exactly (`Fraction`), so integral extrema are not widened.
  - Irrational roots are evaluated in floating point with a 1e-7 cpt outward guard.
- **Result:** the box is never smaller than the path, is at most 1 cpt larger per side, and is clipped to the
  hull.

**Tests** (`tests/test_geometry_tight_bounds.py`, 15 tests)
- **Straight paths:** tight equals hull exactly.
- **Closed-form checks:** a symmetric arch has its extremum at exactly 3/4 of the control height. A quadratic
  drawn as an elevated cubic reaches its analytic apex.
- **Implicit control points:** `v` and `y` differ correctly.
- **Degenerate curves:** a single point, collinear overshoot, control points on the endpoints, a self-intersecting
  loop, evenly spaced collinear points, and magnitudes around 10⁷ cpt.
- **Random:** 200 random cubics.
- **Precision:** a near-tangent extremum.
- **Rotation:** a 90° map yields the rotated box.
- **Reference:** the envelope of 20,001 evaluated points per curve. Every box encloses it, and none exceeds it by
  more than 1 cpt.

**On the qualification corpus**
- `bbox ⊆ tight ⊆ hull` for all 113 primitives.
- The tight box is strictly inside the hull wherever control points lie off the curve, e.g. the multi-segment S
  and the self-intersecting loop.
- For circles and rounded corners it equals the hull, because their control points lie on the bounding square.

**Not done, deliberately:** intersection.
- A tight box is a box, and **box overlap is not used, and must not be used, as geometric intersection**. The
  interface states this.
- Exact curve-curve intersection is a reconstruction concern. It is left to Abhishikth's engine, which has the
  raw control points.

## 3. Additive interface extensions (extractor 1.0.0 → 1.1.0)

| Extension | Justification | Compatibility |
|---|---|---|
| page `cropbox`, `visible` | Required for cropped pages; without it a consumer cannot tell visible geometry from cut geometry. | Additive fields |
| primitive `marked_content` | The library exposes it; it is a first step towards layers. | Additive field |
| primitive `derived.tight_bbox` and `tight_bounds()` | §2 | Additive field; derived, so raw data is unchanged |
| `v1_locator(ext, ("page", n))` | Page identity linked to v1 without a new id | Additive helper behaviour |

These changes **did not** touch:
- the interface name `document-geometry-v1`;
- any field meaning, the coordinates, the quantization or the identity derivation;
- the v1 extractor.

The extractor version is now 1.1.0, so every id changed. No geometry had been persisted.

**Proposed but not implemented.** Each needs a second engine (PDFium), our own content-stream interpreter, or
Abhishikth's requirement first:
- opacity;
- clip path per primitive;
- optional-content group resolution and visibility;
- per-glyph text records;
- form matrices.

## 4. Qualification corpus: `diagram-qualification-corpus-v1` (generated, not real)

The corpus has three documents, built by reportlab with `invariant=1`. Each is byte-reproducible; a test checks
this.

| Document | Class | Pages | Bytes | Content |
|---|---|---|---|---|
| `vector` | vector-native | 10 | 8,326 | see below |
| `raster` | raster-only | 2 | 9,578 | diagrams embedded as PNG images: pixels only, no vector or text layer |
| `mixed` | mixed | 2 | 10,136 | 3 raster diagrams with vector callouts, connectors, a dashed scope box and labels |

Pages of the vector document:

| Page | Covers |
|---|---|
| software_architecture | dashed tier frames, filled components, an orthogonal 5-point connector, a dashed asynchronous connector, arrowheads, repeated label `Service` |
| uml_component | components with touching tabs, a provided-interface lollipop, a required-interface socket (open arc), a dashed dependency with an open head, repeated `<<component>>` labels |
| flowchart | rounded terminators (curves), process box, decision diamond, loop-back polyline, Yes/No labels |
| er_diagram | entity header and body, row separators, a near-degenerate zero-length end segment, crow's foot, one-and-only-one bars, repeated `id` labels |
| network | a cloud (5-segment closed curve), routers (circles), crossings **with** a junction dot and **without** one, a dashed path with two subpaths |
| complex_curves | multi-segment S, self-intersecting loop, self-loop on a box, `v` and `y` curves, a degenerate cubic (straight), a quadratic drawn as a cubic |
| overlap_translucency_layers | overlapping 50% translucent fills, nested boxes, BMC and BDC layers, dash phases, a mixed dash array |
| clipped_paths | partly clipped, clipped-both-ends and fully clipped-away shapes |
| rotated_90_cropped | `/Rotate 90` plus a CropBox; geometry outside the crop box |
| cropped | a CropBox, with geometry fully outside it |

## 5. Independent physical geometry expectations

Two references are used. Neither is the extractor's output.

1. **Hand-specified instructions** (`tests/diagram_qualification_corpus.py`). For every shape they state:
   - the expected library classification per subpath;
   - the user-space path;
   - the paint flags, line width, colours and dash;
   - the layer.

   Page coordinates for unrotated pages use the test's own transform. For the rotated, cropped page they are
   hand-written, as is the expected visible box.
2. **PDFium** (`tests/pdfium_reference.py`), a different engine (pypdfium2 5.15.2, already pinned). It reports
   paths in user space with its own style, opacity, clip and marked-content facts.

**Review status:** the expectations were written independently of the extractor. They still **need human review
by Abhishikth.** I have not had them reviewed and do not claim they were.

## 6. Accuracy and performance

All figures are from `python tests/geometry_qualification.py` (extractor 1.1.0; Windows 11, CPython 3.13.1).

**Accuracy**

| Measure | Vector-native | Mixed | Raster-only |
|---|---|---|---|
| Primitive completeness (extracted / expected) | **104 / 104** | **9 / 9** | 0 / 0 (no vector content) |
| Classification matches | 104 / 104 | 9 / 9 | n/a |
| Max coordinate error vs spec | **0 cpt** over 428 points | **0 cpt** over 40 points | n/a |
| Max coordinate error vs PDFium | 0.0006 cpt over 421 points | 0.0 cpt over 39 points | n/a |
| Segments preserved | 388 / 388 | 37 / 37 | n/a |
| Control points preserved | 94 / 94 | 8 / 8 | n/a |
| Style preserved (spec) / agrees with PDFium | 104 / 104 and 104 / 104 | 9 / 9 and 9 / 9 | n/a |
| Marked content preserved | 104 / 104 | 9 / 9 | n/a |
| Labels exact (text, x0, baseline) | 35 / 36 (the rotated label: glyphs preserved, split into 4 boxes) | 5 / 5 | 0 text boxes (no text layer) |
| Visible area exact | 2 / 2 | n/a | n/a |
| Images (PDFium / expected) | 0 / 0 | 3 / 3 | 2 / 2 (v1 `IMAGE` items: 2) |
| Deterministic identity (repeat run, same digest) | yes | yes | yes |

The PDFium error is the single-precision storage of values such as 152.2. Points are compared after dropping
explicit returns to the start of closed subpaths.

**Mutation checks**
- Shifting one expected control point by 1 cpt is caught (93 of 94 preserved, max error 1).
- A wrong expected classification is caught.

**What PDFium sees and the extractor does not:**
- 2 translucent shapes, opacity 128/255;
- 3 clipped objects. The corpus draws 4 shapes under a clip, but PDFium drops the clip on the circle that lies
  wholly inside the window.

These are measured, and they are not claimed for the extractor.

**Performance**

Latency is the median of 5 runs; peak memory is Python allocations only (tracemalloc), which excludes native
memory.

| Document | Primitives | Latency | Peak Python memory |
|---|---|---|---|
| vector, 10 pages | 104 | 61.5 ms (about 6 ms per page) | 0.40 MiB |
| mixed, 2 pages | 9 | 9.6 ms | 0.39 MiB |
| raster-only, 2 pages | 0 | 3.8 ms | 0.39 MiB |
| stress, 1 page | 5,001 | 1.8–2.3 s (6 in-process runs); **one observed run of 279 s** | 41.95 MiB |

**Recorded observation, kept as reported:** during the first measurement (in-process, 3 runs: minimum 1.9 s,
median 2.3 s), one run took **278.9 s**. CPU time was not recorded for that run. So it cannot be told whether
the time was spent computing or waiting, and **no root cause is claimed**.

**Bounded diagnostic** (isolated processes; same 5,001-primitive page; identical digest in every successful run)

Commands (the scripts are not part of the repository):
- `python stress/parent.py <research> <python>`: 10 plain runs with a 120 s timeout, 3 tracemalloc runs with a
  180 s timeout, and 1 run with a deliberate 0.5 s timeout;
- 3 further plain runs of `stress/child.py` to read process memory.

The table finder is timed by a wrapper inside the child process only. No library or extractor code was changed.

| Measure | Plain runs (13 successful) | Tracemalloc runs (3 successful) |
|---|---|---|
| Wall time, in process | 1.785–1.912 s | 7.08–7.30 s (tracing overhead) |
| CPU time | 1.766–1.906 s (wall ≈ CPU: CPU-bound) | 7.06–7.28 s |
| pdfplumber table finder | 1.316–1.412 s (about 73%) | 4.35–4.54 s |
| Geometry extraction excluding the table finder | 0.459–0.499 s | 2.73–2.76 s |
| Process wall time, including interpreter start | 2.11–2.27 s | 7.44–7.66 s |
| Peak Python memory | not traced | 42.47 MiB |
| Peak process memory | 80.7–80.9 MiB working set; 73.1–73.6 MiB private | not read |
| Timed-out runs | 0 of 13 | 0 of 3 |

**Timeout and cancellation behaviour**
- `extract_geometry` has **no internal timeout or cancellation**.
- The deliberate 0.5 s timeout run was killed by the parent at 0.513 s and produced no partial output. Nothing
  is persisted, so nothing was left behind.
- Production use therefore needs a **caller-enforced process-level timeout**.

**Limitation (unresolved):** performance variability is unexplained. The 279 s run did not recur in 16 isolated
runs and 4 in-process reruns, but its cause is unknown. The table finder dominates runtime and grows with path
density. v1 also runs it, and neither it nor v1 was changed in this milestone.

## 7. Unsupported PDF operation inventory

Counts come from the page content streams of all generated corpora.

| Operator | Acceptance corpus | Qualification (vector / mixed / raster) | Effect |
|---|---|---|---|
| `W*` (clip) | 3 | 4 / 0 / 0 | clip not applied; clipped and invisible geometry still reported |
| `gs` (ExtGState) | 0 | 4 / 0 / 0 | opacity ignored |
| `BMC` / `BDC` (marked content) | 0 | 1 + 1 / 0 / 0 | tag kept; optional content not evaluated |
| `Do` (XObject) | 2 (forms) | 0 / 3 / 2 (images) | form flattened with its name as provenance; images are not primitives |
| `sh` (shading) | 1 | 0 | no geometry emitted |
| `BI`, `d0`/`d1`, `cs`/`CS`, `Tr`, `W` | 0 | 0 | listed in interface §6; not exercised |

Real exporters are expected to use `cs`/`scn` (spot and CMYK colour), `gs`, `W n`, forms and Type 3 fonts far more
often than this corpus does. This is why real documents are needed.

## 8. Authorization interface proposal

See [geometry-authorization-proposal-arnold.md](geometry-authorization-proposal-arnold.md).

- **Recommendation:** option **C**. Geometry is authorized through the existing v1 locator of the primitive's
  group, or the v1 text-block locator, plus the parent grant. This adds no new resource kinds.
- **Fail-closed procedure:** v1 state checks, then parent and derivative grants, then provenance digests, then
  filtering of group member lists.
- **Name collisions:** the alternative names (`#gex-`, `#prm-`, `#gtx-`) are tested to never collide with v1's
  `#loc-`.
- **Not exposed:** geometry stays out of `DocumentStore` until Antony decides.

## 9. Multimodal integration handover (Abhishikth)

**Available now, per primitive**
- exact raw path and control points;
- tight, hull and library boxes;
- style and dash;
- painting order;
- layer tag;
- v1 group;
- provenance.

**Per page:** rotation, transform, visible area and the census of unrepresented operators. **Per text box:**
bounds, orientation, exact text for horizontal labels, and the v1 text-block path.

**Geometry your engine must not assume**
- **Grouping:** a group is proximity only.
- **Paths:** compound paths are split into subpaths.
- **Classification:** `kind` is the library's.
- **Clip and opacity:** both are absent, so check `unrepresented`.
- **Rotated text:** unreliable as text.
- **Raster diagrams:** they produce no geometry at all.

**Decisions needed from you**
1. Are opacity and per-primitive clipping required? If so, we need PDFium as a second engine or our own
   interpreter.
2. Are glyph-level text records required?
3. Is the tight box sufficient, or do you need curve flattening or intersection primitives? Those should live in
   your engine.
4. Please review the expected geometry in `diagram_qualification_corpus.py`.
5. Please supply the real PDFs listed in §0.

**Integration points**
- `extract_geometry(data, revision_id)`;
- `GeometryExtraction.to_json()`;
- `tight_bounds(segments)`;
- `v1_locator(ext, path)`.

**Boundaries:** no semantic graph extraction, relationship inference, arrow direction, OCR or vision was
implemented or measured. **No semantic graph accuracy is claimed.**

## 10. Regression and preservation

**Committed file inventory (10 files)**

| File | Change |
|---|---|
| `document_extraction/geometry.py` | 1.1.0 extensions, `tight_bounds`, page `v1_locator` |
| `tests/test_geometry_tight_bounds.py` | new: 15 tests |
| `tests/test_geometry_qualification.py` | new: 13 tests |
| `tests/diagram_qualification_corpus.py` | new: the qualification corpus |
| `tests/pdfium_reference.py` | new: PDFium reference reader, test-only |
| `tests/geometry_qualification.py` | new: measurement module and script |
| `docs/document-geometry-interface-v1.md` | updated for 1.1.0 |
| `docs/diagram-geometry-qualification-arnold.md` | new: this report |
| `docs/geometry-authorization-proposal-arnold.md` | new |
| `docs/diagram-geometry-milestone-arnold.md` | a 2-line note that 1.1.0 supersedes the 1.0.0 identifiers |

**Final verification (2026-12-22, on the final source snapshot)**

Environment:
- Windows 11, CPython 3.13.1 in `.venv`;
- pdfplumber 0.11.4, pdfminer.six 20231228, reportlab 4.2.5, pypdfium2 5.15.2, pillow 13.0.0;
- the Neo4j driver is not installed.

The strict runs use an LF snapshot: `git -c core.autocrlf=false archive HEAD` with the ten changed files
overlaid. This keeps the frozen fixture bytes exact under `core.autocrlf=true`. Suites overlap; their counts are
reported separately and **not added together**.

| # | Command (from `tide-research/` unless noted) | Result | Skips |
|---|---|---|---|
| 1 | `python -m pytest -q` (default research regression; before: 408 passed, 5 skipped at 830848a) | **436 passed, 5 skipped, 0 failed** | Neo4j driver not installed; 4 AT01 external lanes not configured (expected without the strict environment) |
| 2 | `python verify_team.py`, stage 1 (strict AT01 environment, `--strict-config --strict-markers`) | **440 passed, 1 skipped, 0 failed** | Neo4j driver not installed |
| 3 | `python verify_team.py`, stage 2 (independent oracle from `tide-oracle/`, no research code on its path) | **3,241 passed, 0 failed** | none |
| 4 | `python -m pytest -v -s tests/test_at01_integration.py` (strict environment) | **10 passed**: all five lanes (synthetic-store/synthetic-policy, real-store/synthetic-policy, synthetic-store/real-policy, real-store/real-policy, independent-oracle), each with **94 checkpoint comparisons passed**, plus 5 contract tests | none |
| 5 | Focused geometry and physical extraction tests | `test_document_geometry.py` 19, `test_geometry_tight_bounds.py` 15, `test_geometry_qualification.py` 13, `test_document_extraction.py` 30: **77 passed, 0 failed** | none |
| 6 | `python tests/geometry_qualification.py` (corpus and both independent references) | vector 104/104, max error 0 cpt against the spec and 0.0006 cpt against PDFium, labels 35/36; mixed 9/9, 0 and 0.0 cpt, labels 5/5; raster-only 0/0 with `Do` 2; 0 mismatches; all repeat runs deterministic | n/a |
| 7 | Mutation checks (7 deliberately wrong expectations; script not in the repository) | **7 of 7 caught**: 5 acceptance-corpus, 2 qualification-corpus | n/a |

Corpus reproducibility is asserted by tests in #1 and #5 (byte-identical rebuilds).

**Changes after the previous regression**
- Code:
  - one docstring rewrapped in `geometry.py`;
  - two lines wrapped and the unused `field` import removed in `diagram_qualification_corpus.py`;
  - one line wrapped in `geometry_qualification.py`.

  Checked by an AST comparison: identical apart from docstring whitespace and that import.
- Documents, added in this step and disclosed here:
  - this report (§6 stress diagnostic, §10–§15);
  - the authorization proposal (security implications per option, decision pending);
  - the milestone note.

Runs #1–#7 above were made after all code changes.

**Preserved:**
- the v1 extractor, its identity and its output; a test asserts this;
- `store.py`, `model.py`, `pdf.py` and `__init__.py`;
- `requirements-extraction.txt` and CI: there are no new dependencies, because pypdfium2 and pillow were already
  pinned;
- `tide/`, the temporal integration branch (d23e97a) and the extraction branch (b53dda8);
- the oracle, the frozen AT01 fixtures, the bench artifacts and all four C-09 guards.

**Boundaries kept:**
- no production A1, guarded A3 or A4;
- no authorization contract changes;
- no merge;
- published only to `feature/arnold-diagram-geometry`.

## 11. Architecture owner decisions (Abhishikth)

**Approved for controlled integration:**
- tight curve bounds as explicitly derived geometry;
- preservation of raw control points and the conservative hull;
- crop box and visible-area metadata;
- primitive layer tags, with layer semantics left unresolved;
- page identity linked to the existing v1 page locators;
- the existing revision-bound geometry representation, for the controlled pilot.

**Required before unrestricted real-world semantic diagram reconstruction can be qualified:**
- per-primitive clipping;
- reliable extraction of rotated text or glyph-level text.

**Deferred from this milestone:** opacity, full layer resolution and per-object transform expansion.

**Constraints for this milestone:**
- No second extraction engine and no custom content-stream reader. PDFium remains a **test-only reference**:
  `tests/pdfium_reference.py` is not imported by `document_extraction`.
- Unsupported visibility, clipping, text and transform cases stay explicit limitations (§14).

## 12. Identity layers, encoding and migration implications

No new production canonical identity contract is established. The layers are:

| Layer | Current encoding | Owner and status | Depends on |
|---|---|---|---|
| Stable logical document identity | `DocumentRef(tenant, source_instance, document_id, canonical_key?)`. The ACL parent is `document:<quoted source_instance>:<quoted document_id>`. | v1, unchanged. The canonical identity schema is **Abhishikth's, still open**: `canonical_key` is optional, and geometry does not read it. | tenant, source instance, source-native id |
| Immutable document revision | `rev-` + first 32 hex of SHA-256(canonical JSON `["document-evidence-v1", tenant, source_instance, document_id, sequence, sha256(bytes)]`) | v1, unchanged | the document identity, the revision sequence and the bytes |
| Source evidence locator (v1) | `loc-` + 32 hex of SHA-256(`["document-evidence-v1", ext-id, kind, path]`). The v1 extraction id is `ext-` + 32 hex of SHA-256(`["document-evidence-v1", rev-id, v1 extractor digest]`). | v1, unchanged | the revision, the v1 extractor identity (name 1.0.0, library versions, settings) and the structural path |
| Versioned geometry extraction | `gex-` + 32 hex of SHA-256(`["document-geometry-v1", rev-id, geometry extractor digest]`). The extractor digest is SHA-256(`[name, version, libraries, settings]`); currently `aekos-pdf-geometry` 1.1.0, digest `7cb82a18…268f3`. | this milestone | the revision; the extractor version, **pdfminer.six and pdfplumber versions**, and every setting, including the limits |
| Primitive and text box | `prm-` + 32 hex of SHA-256(`["document-geometry-v1", gex-id, "primitive", page, content_order]`); `gtx-` likewise with `"text", page, ordinal` | this milestone | the geometry extraction and the structural position. **Not** the coordinates or the style. |
| Page | page number plus `v1_locator(ext-id, ("page", n))`, which is v1's `loc-` id | v1 identity reused | the v1 extraction |
| Derived geometric properties | `derived.tight_bbox` (with `basis`), `hull`, `closed`, the group path | values, not identities | the recorded segments; they are recomputable |
| Future semantic interpretation | **none**. `interpretation` and `linked_shapes` are always `null`. | Abhishikth's reconstruction engine, future | must cite `rev-` plus `gex-`/`prm-` (or a v1 `loc-`) as evidence; must not be encoded into those ids |

**What the 1.0.0 → 1.1.0 change does to ids**
- The extractor version is part of the extractor digest, so **every `gex-`, `prm-` and `gtx-` id changed**.
  Revision ids, v1 extraction ids and v1 locators are **unchanged**.
- The same holds for any future library upgrade (pdfminer.six or pdfplumber) or settings change, even when the
  geometry is identical. `test_document_geometry.py::test_identity_is_deterministic_structural_and_revision_bound` asserts that geometry is unchanged across revision ids while the
  ids differ.

**Persisted 1.0.0 geometry: none, verified on 2026-12-22**
- `DocumentStore` (`store.py`) has no geometry tables and no geometry write path.
- The only database in the workspace, `backend/aekos.db`, holds roles, organizations, users, permissions,
  connectors and connector configurations, and no geometry.
- The identifiers `aekos-pdf-geometry` and `prm-` occur only in source and test files.
- Nothing has to be migrated.

**Migration implications, for when geometry is persisted later.** No migration is implemented or authorized.
- Ids are valid only together with their `gex-` extraction. Consumers must store `(rev, gex, prm)`, not `prm`
  alone.
- After an extractor upgrade, either keep the old extraction alongside the new one, or re-extract and remap. The
  mapping can be computed: same revision, same page, same content order, and equal segments.
- Authorization grants keyed by `prm-` (option A) would go stale with every upgrade. Option C does not have this
  problem; see §8.
- Semantic interpretations should reference evidence ids. They must never be keyed by them, so that a
  re-extraction does not silently re-point an interpretation.

## 13. Coordinate and transform conventions, with serialized evidence (extractor 1.1.0)

**Coordinate conventions**
- **Page coordinates:** PDF points with the origin at the top-left of the **displayed** page (after `/Rotate`),
  y downward, in integer centipoints rounded half to even. Nothing is clamped.
- **User-to-page map:** `X = a·x + c·y + e` and `Y = b·x + d·y + f` (e, f in cpt). It is invertible
  (`to_user`).
- **Object and form transforms:** not exposed. The points arrive already transformed.
- **Visibility:** `visible` is the crop box (else the media box) in page coordinates. **Physically extracted
  geometry is not necessarily visible geometry** (§14).

**Serialized evidence**

Excerpts from `diagram-qualification-corpus-v1`, document `vector`, revision id `rev-aaaa…`.

Extraction header:
```json
{"interface_version": "document-geometry-v1", "coordinates": "pdf-points-top-left-displayed", "unit": "centipoint",
 "quantization": "centipoint-round-half-even", "revision_id": "rev-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
 "extraction_id": "gex-f4628d4d747ea57679b91be04b5797cc", "status": "complete", "page_count": 10,
 "extractor": {"name": "aekos-pdf-geometry", "version": "1.1.0",
               "libraries": {"pdfminer.six": "20231228", "pdfplumber": "0.11.4"}, "digest": "7cb82a18bd98…68f3"}}
```

Page 9 (rotated 90° and cropped; groups abridged):
```json
{"page": 9, "rotation": 90, "width": 60000, "height": 40000, "mediabox": [0, 0, 40000, 60000],
 "user_to_page": [0, 1, 1, 0, 0, 0], "unrepresented": [], "cropbox": [2000, 3000, 38000, 57000],
 "visible": [3000, 2000, 57000, 38000],
 "groups": [{"path": ["page", 9, "drawing", 0], "members": ["prm-da72472cc17c1c489d25366221279194"],
             "bbox": [59000, 500, 59000, 39000], "counts": {"rect": 0, "line": 1, "curve": 0},
             "basis": "bounding boxes within 2.0 pt (geometric only)"}]}
```

The self-intersecting loop on page 6. The library's `bbox` has zero height; `tight_bbox` is the exact extent;
`hull` includes the unreached control points.
```json
{"id": "prm-0cfa575cf5570a7f2fdeb3eed11484cb", "page": 6, "kind": "curve",
 "segments": [{"op": "m", "points": [[45000, 15000]]},
              {"op": "c", "points": [[60000, 2000], [40000, 2000], [55000, 15000]]}],
 "bbox": [45000, 15000, 55000, 15000], "hull": [40000, 2000, 60000, 15000], "closed": false,
 "style": {"stroke": true, "fill": false, "evenodd": false, "linewidth": 1, "stroking_color": [0, 0, 0],
           "stroking_pattern": null, "non_stroking_color": [1, 1, 1], "non_stroking_pattern": null, "dash": [[], 0]},
 "group": ["page", 6, "drawing", 1],
 "provenance": {"revision_id": "rev-aaaa…", "extraction_id": "gex-f4628d4d747ea57679b91be04b5797cc", "page": 6,
                "content_order": 1, "layout_class": "LTCurve", "source_shape": "mc", "figures": []},
 "marked_content": {"tag": null, "mcid": null},
 "derived": {"tight_bbox": [45000, 5250, 55000, 15000],
             "basis": "exact cubic Bezier extrema of the recorded segments, rounded outward to whole centipoints"},
 "interpretation": null}
```

A layer-tagged primitive (layer semantics unresolved):
```json
{"id": "prm-51482c0afc51a096973964a82dc12321", "kind": "rect", "marked_content": {"tag": "OC", "mcid": null}}
```

Text boxes. A horizontal label, then the first of the 4 boxes the rotated label `Rotated` was split into:
```json
{"id": "gtx-b7c2232cd373b8a5b353580c93011cd7", "page": 1, "bbox": [9500, 7007, 12834, 8007], "text": "Web UI",
 "box_class": "LTTextBoxHorizontal", "char_count": 6, "upright_chars": 6, "char_rotations": [0],
 "v1_path": ["page", 1, "text", 0], "linked_shapes": null}
{"id": "gtx-b71be4ca0c303be9241697879a484678", "page": 9, "bbox": [19793, 6000, 20793, 8112], "text": "R\no\na",
 "box_class": "LTTextBoxHorizontal", "char_count": 3, "upright_chars": 0, "char_rotations": [270],
 "v1_path": ["page", 9, "text", 0], "linked_shapes": null}
```

**Tight-bound guarantees:**
- `bbox ⊆ tight_bbox ⊆ hull`;
- the path lies inside `tight_bbox`;
- each side is at most 1 cpt beyond the true extent;
- exact for rational extrema;
- derived and recomputable through `tight_bounds(segments)`;
- **not** an intersection test.

**Unsupported-operation reporting contract**
- Each page lists, in `unrepresented`, every operator from the interface §6 set that occurs in the page content
  stream, with its count and a fixed effect text.
- A consumer must treat a page with entries there as **incompletely represented**.
- Absence from the list does not prove absence inside forms: the census does not read form streams.

## 14. Visibility, clipping, transform and text limitations (explicit; unresolved)

| Case | Current behaviour | Consequence for consumers |
|---|---|---|
| Clipping (`W`, `W*`) | Not applied, and there is no per-primitive clip; the page census counts the operators. | Extracted geometry **may be invisible**. Per-primitive clipping is **required** before unrestricted real-world reconstruction (§11). |
| Outside the crop box | Kept, with coordinates unchanged. | Compare against `visible`; do not assume visibility. |
| Optional content and layers | The tag is kept; the layer is not resolved and visibility is not evaluated. | A hidden layer's geometry is reported as if visible. |
| Opacity | Not available (deferred). | Fully transparent geometry is reported as if opaque. |
| White or background-coloured strokes and fills | Reported with their colour. | Colour does not imply visibility. |
| Object and form transforms | Not exposed (deferred); points are already transformed. | The original drawing units of a reused symbol are unknown. |
| Rotated text | Split into several boxes and reordered (one label → 4 boxes). | Glyph counts and orientation are reliable; the strings are **not**. Reliable rotated or glyph-level text is **required** before unrestricted reconstruction (§11). |
| Raster diagrams | No geometry and no text. | Raster content needs OCR or vision, which is out of scope. |

## 15. Per-capability GO/NO-GO

| Capability | Decision |
|---|---|
| Generated-document geometry qualification (vector-native, mixed, raster-only) | **GO**: accepted |
| Extractor 1.1.0 interface (tight bounds, crop and visible area, layer tags, page linkage) for the controlled pilot | **GO**: approved by Abhishikth |
| Raw path, control-point, style and provenance preservation | **GO**, on generated documents |
| Use of geometry inside the controlled pilot by Abhishikth's engine, with §14 limitations respected | **GO** (controlled) |
| Real-world PDF qualification | **NO-GO**: blocked, no authorized real PDFs |
| Per-primitive clipping and visibility | **NO-GO**: not available; required before unrestricted reconstruction |
| Reliable rotated or glyph-level text | **NO-GO**: required before unrestricted reconstruction |
| Opacity, full layer resolution, per-object transforms | **NO-GO**: deferred |
| Second extraction engine or custom content-stream reader | **NO-GO** in this milestone |
| Geometry through `DocumentStore` and authorized reads | **NO-GO**: pending Antony |
| New production resource types or parent-only inheritance | **NO-GO** |
| Persisted geometry and identity migration | **NO-GO**: not authorized |
| Production geometry delivery | **NO-GO** |
| Unrestricted semantic diagram reconstruction | **NO-GO** |
| Semantic connector inference, arrow direction, OCR, vision, remote inference | **NO-GO**: out of scope |
