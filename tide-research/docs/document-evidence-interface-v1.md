# Document evidence interface `document-evidence-v1` (proposed, for review)

**Owner:** Arnold. **Reviewers:** Abhishikth (correctness, R5 integration) and Antony (security, delivery).
**Status:** proposed. It is stable for integration against, and changes only by a new interface version.
**Code:** `document_extraction/model.py` (types), `store.py` (authorized reads) and `adapters.py` (projections).
**Tests:** `tests/test_document_extraction.py`.

This interface is distinct from the A1 evidence bundle contract (A1-M0 r2). It describes what document
extraction produces and what an authorized reader receives. It does not describe how A1 assembles or seals
an answer.

## 1. Scope

| Supported (PDF with a text layer) | Not supported, and not claimed |
|---|---|
| Pages, with size and rotation | OCR. A scanned page gives a page item and an image, never text. |
| Text blocks from the PDF's own text layer, excluding text inside tables | Visual understanding of images |
| Ruled tables, with every cell's text and box | Diagram or chart semantics, such as nodes, edges or series |
| Embedded images as bytes plus pixel facts | Unruled or "whitespace" tables (left to pdfplumber's default strategy) |
| Vector drawing regions, as geometry and primitive counts | Page rendering and thumbnails |
| Immutable revisions, duplicates, replacement, withdrawal | Formats other than PDF: DOCX, XLSX, PPTX and HTML |
| Partial extraction with listed failures | Encrypted PDFs. These fail closed, and their bytes are preserved. |

## 2. Identities

All identities are deterministic, so the same input always gives the same identifiers.

| Identity | Definition | Changes when |
|---|---|---|
| Document | `(tenant, source_instance, document_id)`, with optional `canonical_key` (e.g. a `github-source-v1` `…:document:<native>` key) | never |
| Parent resource | `document:<pct(source_instance)>:<pct(document_id)>`. This is the ACL resource of the document. | never |
| Revision | `rev-` + the first 32 hex characters of the SHA-256 digest of `[version, tenant, source_instance, document_id, sequence, sha256(bytes)]` | the bytes change. Going A → B → A gives a third revision. |
| Extraction | `ext-` + digest(`revision`, extractor digest) | the revision changes, or the extractor changes (name, version, library versions or settings) |
| Evidence locator | `loc-` + digest(`extraction`, `kind`, structural `path`) | the extraction changes. Coordinates are not part of the locator. |
| Derivative resource | `<parent_resource>#<locator>` | the locator changes |

Structural paths:
- `["page", n]`
- `["page", n, "text", i]`
- `["page", n, "table", t]`
- `["page", n, "table", t, "cell", r, c]`
- `["page", n, "image", i]`
- `["page", n, "drawing", d]`

Ordinals follow the order of the PDF's content and layout. Pages count from 1. Table, text, image and drawing
ordinals count from 0, each within its page.

**Duplicates.** Identical bytes under two documents in the same tenant are reported to the ingestion pipeline
in `IngestResult.duplicate_revisions`. They keep distinct revisions, extractions and ACL resources. Duplicates
are never detected across tenants, because doing so would leak whether a document exists.

## 3. Coordinates

Each `region` is a box on one page. It uses PDF points with the origin at the top-left of the page, stored as
integer centipoints: `coordinates = "pdf-points-top-left"`, `unit = "centipoint"`. Each region carries the
size of its page.

Two projections are provided:
- `Region.normalized()` gives `left/top/right/bottom` in [0, 1] as six-decimal `Decimal`s. This is R5 `Page.box`.
- `Region.pixels(dpi)` gives the enclosing pixel box. This is the `pixel-top-left` region of Antony's delivery
  `Locator`.

## 4. Record

`EvidenceView.to_json()` produces the record below. Every field is listed.

| Field | Meaning |
|---|---|
| `interface_version`, `projection_version` | `document-evidence-v1` |
| `document.{tenant, source_instance, document_id, canonical_key, parent_resource}` | document identity |
| `revision.{revision_id, sha256, sequence, state}` | immutable revision. `sha256` is the hash of the original bytes. |
| `extraction.{extraction_id, status, extractor{name, version, libraries, settings, digest}}` | provenance and extractor version |
| `evidence.{locator, kind, page, path, parent, region, content, derivative_sha256, blob_sha256}` | the item. `parent` is the structural parent locator. |
| `authorization.{tenant, source_instance, parent_resource, derivative_resource}` | what the authorizer allowed for this read |
| `lifecycle.{document, revision}` | always `active`/`current` in a view. Other states are refused. |

`derivative_sha256` is the SHA-256 of the item's deliverable bytes (`model.derivative_bytes`):
- for an image, its bytes;
- for a text block or a cell, its UTF-8 text;
- otherwise, the canonical JSON of `{kind, content}`.

Every read recomputes and checks this hash.

`extraction.status` takes one of these values:
- `complete`;
- `partial`, where every failure is listed with page and code (`image_unsupported`, `image_too_large`,
  `page_limit`, `page_error` or `item_limit`);
- `failed`, with code `unreadable`, `encrypted` or `too_large`. A failed extraction has no items, but its
  original bytes are preserved.

## 5. Serialized examples

These examples come from a real extraction of the acceptance corpus (`tests/document_corpus.py`, a three-page
PDF generated by reportlab 4.2.5, `invariant=1`), using the pinned libraries in
`requirements-extraction.txt`.

### Full record (page)

```json
{"interface_version": "document-evidence-v1",
 "document": {"tenant": "tenant-a", "source_instance": "github-source-v1:acme", "document_id": "docs/report.pdf",
              "canonical_key": null, "parent_resource": "document:github-source-v1%3Aacme:docs%2Freport.pdf"},
 "revision": {"revision_id": "rev-4561096039656750da46129d130a9844",
              "sha256": "25a470bb369564a35075f046eab3a1ef0d40ae0e42a813ddaa2140842d3d1dbf", "sequence": 1,
              "state": "current"},
 "extraction": {"extraction_id": "ext-167b6a711ea3b1594dbe30d453dec895", "status": "complete",
                "extractor": {"name": "aekos-pdf-extractor", "version": "1.0.0",
                              "libraries": {"pdfminer.six": "20231228", "pdfplumber": "0.11.4", "pillow": "13.0.0"},
                              "settings": {"drawing_gap_pt": "2.0", "max_bytes": "52428800",
                                           "max_image_pixels": "25000000", "max_items": "20000", "max_pages": "500",
                                           "table_margin_pt": "1.0", "tables": "pdfplumber-default",
                                           "text": "pdfminer-laparams-default"},
                              "digest": "e3bcf088e458ccb66b99bd56348832f767fe339cbc7d18dce9fa8f3fa6d38f39"}},
 "evidence": {"locator": "loc-2f8fc19d9a9ab21d7db6ba988c8020e4", "kind": "page", "page": 1, "path": ["page", 1],
              "parent": null,
              "region": {"coordinates": "pdf-points-top-left", "unit": "centipoint", "page": 1, "x0": 0, "top": 0,
                         "x1": 59528, "bottom": 84189, "page_width": 59528, "page_height": 84189},
              "content": {"height_cpt": 84189, "rotation": 0, "width_cpt": 59528},
              "derivative_sha256": "02db8587beb61fe2b8df0a64de211c773fc281dd142bf154119bfc7324ac3970",
              "blob_sha256": null},
 "authorization": {"tenant": "tenant-a", "source_instance": "github-source-v1:acme",
                   "parent_resource": "document:github-source-v1%3Aacme:docs%2Freport.pdf",
                   "derivative_resource": "document:github-source-v1%3Aacme:docs%2Freport.pdf#loc-2f8fc19d9a9ab21d7db6ba988c8020e4"},
 "projection_version": "document-evidence-v1",
 "lifecycle": {"document": "active", "revision": "current"}}
```

The `evidence` object for each of the other kinds follows. The rest of the record has the same shape as above.
In these examples, `R(x0, top, x1, bottom)` abbreviates a `region` on page 1 of size 59528 × 84189.

**text_block**
```json
{"locator": "loc-13be2ef1ce00eabe10ca3a060e13ad2f", "kind": "text_block", "page": 1, "path": ["page", 1, "text", 0],
 "parent": "loc-2f8fc19d9a9ab21d7db6ba988c8020e4", "region": "R(7200, 3237, 22541, 6037)",
 "content": {"text": "Quarterly incident review\nSecond line of the first block."},
 "derivative_sha256": "b8a002d1ed476089cce724d4e2112657e5eadbc1ce192c3a458850057fc7be07", "blob_sha256": null}
```

**table**
```json
{"locator": "loc-3b41b9588ab65a4143dd8a943c7b3845", "kind": "table", "page": 1, "path": ["page", 1, "table", 0],
 "parent": "loc-2f8fc19d9a9ab21d7db6ba988c8020e4", "region": "R(7200, 15189, 37200, 27189)",
 "content": {"column_count": 3, "row_count": 4,
             "rows": [["Service", "Owner", "Sev"], ["auth", "alice", "2"], ["billing", "bob", "1"], ["search", "carol", "3"]]},
 "derivative_sha256": "10bb46537ad13aefafb478bce4c648bbe45b44dff44daa2610a32920a56b10f2", "blob_sha256": null}
```

**table_cell**
```json
{"locator": "loc-a88ee0c210e3a66c04a61d33fac5b110", "kind": "table_cell", "page": 1,
 "path": ["page", 1, "table", 0, "cell", 0, 0], "parent": "loc-3b41b9588ab65a4143dd8a943c7b3845",
 "region": "R(7200, 15189, 17200, 18189)", "content": {"column": 0, "row": 0, "text": "Service"},
 "derivative_sha256": "d677190e0a9990e7d5fa9e4c1bbde44271fb8959c4acb6d43e02ed991128b4bf", "blob_sha256": null}
```

**image** (Flate RGB samples, re-encoded losslessly as PNG)
```json
{"locator": "loc-323dc9ab18ab1873a1395944f4db150f", "kind": "image", "page": 1, "path": ["page", 1, "image", 0],
 "parent": "loc-2f8fc19d9a9ab21d7db6ba988c8020e4", "region": "R(7200, 33189, 15200, 39189)",
 "content": {"bits_per_component": 8, "colorspace": "DeviceRGB", "format": "png", "interpretation": null,
             "pdf_filters": ["ASCII85Decode", "FlateDecode"], "pixel_height": 30, "pixel_width": 40, "re_encoded": true},
 "derivative_sha256": "233777de1c6b79c5edaa62d251c5bc04da7acc53f2c6ce37be669b263cedb565",
 "blob_sha256": "233777de1c6b79c5edaa62d251c5bc04da7acc53f2c6ce37be669b263cedb565"}
```

**image** (DCT: the embedded JPEG, byte-identical)
```json
{"locator": "loc-a4a2b6c18a4e6c45188f90033f52d129", "kind": "image", "page": 1, "path": ["page", 1, "image", 1],
 "parent": "loc-2f8fc19d9a9ab21d7db6ba988c8020e4", "region": "R(20000, 34389, 26400, 39189)",
 "content": {"bits_per_component": 8, "colorspace": "DeviceRGB", "format": "jpeg", "interpretation": null,
             "pdf_filters": ["ASCII85Decode", "DCTDecode"], "pixel_height": 24, "pixel_width": 32, "re_encoded": false},
 "derivative_sha256": "559a1cdbe95c0fcb2536f5823e35daf7840a87d6d7358d65461f6adc7bd94723",
 "blob_sha256": "559a1cdbe95c0fcb2536f5823e35daf7840a87d6d7358d65461f6adc7bd94723"}
```

**drawing_region** (geometry only; `interpretation` is always `null`)
```json
{"locator": "loc-dd191e986c04c5b3a970103a53364737", "kind": "drawing_region", "page": 1,
 "path": ["page", 1, "drawing", 0], "parent": "loc-2f8fc19d9a9ab21d7db6ba988c8020e4",
 "region": "R(30000, 50189, 53000, 54189)",
 "content": {"interpretation": null, "primitives": {"curve": 0, "line": 3, "rect": 2}},
 "derivative_sha256": "31371008f6b058cb8c4747e4c858c7b8c96df067670a762adda85abd5e2f2c20", "blob_sha256": null}
```

## 6. Authorization and lifecycle

These rules are enforced in `store.py`.

**Deny by default.**
- The caller supplies an `authorizer(tenant, source_instance, resource)`. Only a return value of exactly `True`
  allows access.
- An exception, a truthy non-`True` value, or `None` denies access.

**Parent and derivative.** Every read requires both the parent resource and the derivative resource to be
allowed:
- A refusal of the parent refuses the item, the retrieval listing, the original bytes and the current-revision
  lookup.
- A refusal of a derivative only filters that item out of a listing.

**No caching.** The authorizer is evaluated at every read, so a revocation takes effect at the next read.

**Isolation.**
- The tenant and the source instance are part of every lookup key.
- A request naming another tenant or source finds nothing, even with an over-broad authorizer.
- Blobs are stored per tenant.

**Lifecycle refusals.** A read is refused when:
- the revision is not current (`stale_revision`);
- the document or revision is withdrawn;
- the locator belongs to a different revision (`locator_not_in_revision`).

Withdrawal also blocks re-ingestion of the document.

**Provenance.** Every read rechecks three hashes: the item's `derivative_sha256`, the blob's hash, and the
extractor digest. A mismatch refuses the read. A listing fails closed instead of silently skipping the item.

**Uniform refusal.** Every refusal is `DocumentUnavailable("Document evidence is unavailable.")`. The cause is
kept on `.reason` for the audit log only.

**Delivery stays gated.**
- The store authorizes extraction reads.
- Production delivery of bytes, previews and citations must still pass Antony's `document_access.document`
  boundary: a certified ACL pin, one owner certificate covering both resources, and the C-17 seal.
- Nothing here enables public delivery.

## 7. Projections

**`adapters.delivery_locator(view, dpi=144)`** returns the field values of `tide.document_access.Locator` and
its `dimensions`.
- It covers text blocks and non-empty table cells as `kind="text"`.
- Measured: all 24 of these locators in the corpus pass Antony's actual `Locator.validate`, taken from
  `antony-phase-2` at 5b84924.
- Pages, tables, images and drawing regions raise `Unsupported` until that boundary adds kinds for them.

**`adapters.r5_projection(view)`** returns the R5 `Artifact` fields other than `base`:
- `kind`;
- `locator`, as `Page(number, None, normalized box)`;
- `payload`: a `str` for text, an R5 `Table` for tables, or `ImageInput(png)` for images. A JPEG is decoded and
  re-encoded to PNG for `ImageInput`, which is a further declared derivative;
- `derivative` and `roots`, as `SourceReference`;
- `trust = PROVISIONAL` and `extraction_method`.

The `Evidence` base (need, strategy and authorization context) belongs to the retrieval layer. Pages and
drawing regions are not projected, because that would need rendering or interpretation.

## 8. Open coordination items

1. **Antony.**
   - Extend the `document_access.Locator` kinds to `table`, `table_cell`, `image` and `drawing_region`, or
     agree on another mapping.
   - Decide how preview and citation authorization map onto parent and derivative resources.
   - Decide who publishes the owner certificate's `queries`/`resources` for extraction locators.
   - Confirm that withdrawing a revision's locator domains on replacement is the publisher's duty, as the
     `document()` docstring says.
2. **Abhishikth.**
   - Confirm that `DocumentRef.canonical_key` takes the `github-source-v1` `…:document:<native>` key, and
     whether the ACL parent resource should *be* that key rather than the `document:` form above.
   - Confirm the R5 projection: Page box, Table with header row, `ImageInput` as PNG.
   - Decide whether R5 needs `Cells` locators for PDF table cells. Currently a cell is a text `Artifact`
     located by its `Page` box.
3. **Both.** The ACL resource naming for derivatives (`#<locator>`). It must stay distinct from the A1 evidence
   bundle keys.

## 9. Durable publication (additive, FI-1, 30 December 2026)

`DocumentStore.publish` and `DocumentStore.withdraw_revision` add compare-and-swap publication. They change no identity, locator or record field of §2–§4. The legacy `ingest` stays available for pipelines that don't need compare-and-swap. Both paths produce identical revision ids, extraction ids and locators (tested).

```python
receipt = store.publish(ref, data, prior_revision=None | "rev-…", prior_sha256=None | "<hex>",
                        expected_sha256=None | "<hex>", media_type="application/pdf", require_complete=True)
epoch = store.withdraw_revision(ref, expected_revision="rev-…")
store.epoch()   # monotonic store epoch
```

### Behaviour

| Case | Result |
|---|---|
| `prior_revision=None` and no current revision | Create (sequence 1) |
| `prior_revision=None` and a current revision exists | `PublicationRefused("exists")` |
| `prior_revision` equals the current revision, and `prior_sha256` (if given) equals its SHA-256 | Replace. The old revision becomes `superseded`. |
| `prior_revision` (or `prior_sha256`) not current | `PublicationRefused("stale_prior")` |
| Bytes equal the current revision, and `prior_revision` is the current revision or its immediate predecessor (or `None` for sequence 1) | Idempotent replay, `created=False`, same receipt |
| `expected_sha256` differs from the bytes | `PublicationRefused("digest_mismatch")` |
| More than `Limits.max_bytes` | `PublicationRefused("too_large")`, before extraction |
| Extraction `partial` or `failed` with `require_complete=True` | `PublicationRefused("incomplete")`. The whole unit is rolled back: no revision, blob, extraction or epoch. |
| Withdrawn document | `PublicationRefused("withdrawn")` |
| `withdraw_revision` with a revision that is no longer current | `PublicationRefused("stale_prior")` |

### Receipt

`PublicationReceipt` fields: `tenant`, `source_instance`, `document_id`, `revision_id`, `revision_sequence`, `sha256`, `previous_revision`, `extraction_id`, `status`, `page_count`, `locators`, `observed_epoch`, `created`.

- `locators` is a list of `(kind, count)` pairs.
- `observed_epoch` is the store epoch at which the revision became current. It is 0 for revisions written by legacy `ingest`.

Tenants are independent: the same bytes in another tenant are a separate create.

### Not decided here

- **Permissions** (who may publish, preview, withdraw or delete for retention) belong to Antony's document authorization service. `publish` is a privileged pipeline operation, like `ingest`.
- **Mapping:** the application must map its authenticated source instance and document id to `DocumentRef`. It must never accept a caller-supplied tenant.
