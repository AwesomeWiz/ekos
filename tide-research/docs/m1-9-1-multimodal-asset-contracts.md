# M1.9.1 Multimodal asset and provenance contracts

**Status: isolated, provisional research interfaces.** This module adds revision-bound asset contracts to `tide.document_pilot`; it does not change A1-M0, shared contracts, production persistence, authorization, or source identity semantics. Identity, digests, coordinate serialization, and the local JSON representation await owner approval and must remain replaceable.

## Models and explicit adapters

`tide.document_pilot.multimodal_assets` defines immutable (`frozen`) values:

- `SourceRevisionReference` binds tenant, `SourceIdentity`, exact `RevisionIdentity`, and the full existing `ExtractionIdentity`. It does not create or reinterpret those identities.
- `MultimodalLocator` binds one exact source/extraction tuple to page ID/index/number, bbox, page dimensions, rotation, and the explicit M1.8 PyMuPDF coordinate-system identifier.
- `ExtractedImageAsset` retains the exact encoded image bytes returned by the M1.8 sidecar, image digest, page occurrence identity, extraction provenance, and either a verified bbox mapping or an explicit unavailable-mapping reason.
- `PageRegionAsset` retains caller-supplied rendered/crop bytes, exact source locator, parent image asset references when used, extraction provenance, and preprocessing provenance. M1.9.1 provides the contract but no renderer or cropper.
- `DerivedMultimodalArtifact` retains separate output bytes and content type, typed artifact kind, output origin, exact parent assets, source locators where preserved, diagnostics, uncertainty metadata, and processing provenance. Built-in kinds are OCR text, image description, table structure, and diagram interpretation. `OTHER` requires an explicit type label.
- `AssetParentReference`, `ExtractionProvenance`, `PreprocessingProvenance`, and `ArtifactProvenance` retain exact inputs, processors, versions, timestamps, model and prompt/template versions where applicable, configuration digest, and output digest.

Origins distinguish extractor observations, OCR transcriptions, model interpretations, and human review. Model interpretations require model name/version and prompt/template version. Non-model origins cannot claim a model identity. Model-generated output remains a different immutable artifact; it cannot replace or edit the native `ExtractionResult` or `SourceRevision` extraction.

The provisional `MultimodalAssetFactory` accepts injected content-digest and asset-identity strategies. `MultimodalAssetRepository.register_pdf_extraction()` explicitly binds the M1.8 PDF sidecar to a stored exact source revision and extraction identity. It checks tenant/source/revision lookup, extractor ID/version, input/output extraction digests, exact native extraction equality, and the M1.8 input digest. A sidecar from another revision cannot be registered against that revision.

## Identity, digest, and serialization decisions

The default content digest is SHA-256 over exact immutable asset bytes. Image digests cover M1.8's encoded image bytes; page-region digests cover the supplied rendered/crop bytes; derived artifact digests cover exact serialized output bytes supplied by the processor.

The default asset ID is `mmasset:v1:sha256:<digest>`, using a length-independent, sorted-key compact UTF-8 JSON identity document and a domain/version label. It includes the tenant, exact source/revision/extraction identity, asset kind, output content digest, page/occurrence or locator, explicit parents, and relevant transform/task/processor/model/prompt configuration identity. It does not use a filename, path, mutable title, or latest-revision lookup. Creation timestamps and diagnostics are serialized as record metadata but excluded from the deterministic asset ID; a different content digest, exact source revision, locator, parent, or relevant processor configuration yields a distinct identity. A collision with different immutable record data is rejected.

`serialize_multimodal_asset()` emits deterministic compact sorted-key JSON, including bytes in base64. This is a local reproducibility aid, not a shared wire format or a canonical serialization promise. The source/revision/extraction identities and M1.8 extraction output digest remain governed by their existing pilot interfaces. The default SHA-256 strategies are explicitly provisional; the strategy protocols can be replaced, subject to the existing M1.8 digest assumptions.

## Locator and sidecar validation

A locator must identify exactly one registered page for its exact source revision and extraction. The repository checks page ID/index/number, the M1.8 coordinate-system string, finite positive dimensions, allowed quarter-turn rotation, nonempty finite nonnegative bbox, page bounds, and agreement with page metadata. M1.8 `page.rect` dimensions reflect rotation; for 90/270 degrees the locator's unrotated page extent swaps width and height. Crop/media boxes are not silently substituted for locator dimensions.

Image locator boxes must equal the exact registered M1.8 occurrence bbox. If the parser did not provide a bbox, the image may be retained only with no locator, `MappingStatus.UNAVAILABLE`, and a nonempty explanation; the implementation does not infer a box. A page-region asset requires a valid source locator. Derived artifact locators must exactly reuse a locator present on a parent asset; a generated coordinate is rejected. When no parent locator can be preserved, the artifact must explicitly mark mapping unavailable with a reason. This conservative pilot does not yet support sub-region, word, cell, node, polygon, or coordinate-transform mappings.

`resolve_locator()` rejects no-match/stale and multiple-match/ambiguous cases. Exact page geometry is scoped to the registered sidecar; this is process-local and not retained by `SourceRevisionRepository` on disk.

## Lineage and validation

`MultimodalAssetRepository` validates exact stored source revisions and extraction identities, content bytes/digests, deterministic identities, complete provenance, tenant consistency, registered PDF sidecars, image occurrence bytes, locator bounds, parent references, and ordered parent input digests. `put_many()` validates a candidate graph before mutating the repository, rejects duplicate/conflicting IDs, missing parents and cycles, and is atomic on failure. `traverse()` returns deterministic parent-first depth-first ancestors; `derivatives()` returns direct children in stable identity order. Records are append-only; reusing an identity never overwrites a prior record.

No authorization state is stored or inherited by these models. Parent lineage is descriptive input for a policy decision, not a permission grant. The repository itself is an in-memory research fixture with no authorization check. A caller must use an approved authorization boundary independently before accessing source bytes, image assets, derived content, citations, or preview. This work does not define production access policy or Antony A3/C-17 compatibility.

Diagnostics are typed codes with generic messages. Processing diagnostics are metadata supplied by the caller; callers must keep source content, secrets, and policy internals out of those messages. Uncertainty is retained as explicit key/value metadata; `unknown` or `unavailable` does not imply a calibrated confidence score.

## Limitations and unresolved contracts

- Repository and PDF-sidecar registration are process-local, non-durable, and have no transactional storage contract.
- The default ID uses the local identity document and SHA-256 but is not approved canonical identity. Digest, ID, timestamp format, and JSON encoding need A1-M0/shared contract and owner review.
- Source revisions continue to store native extraction only; this module does not modify that model to persist PDF geometry or image bytes. The asset repository holds the registered M1.8 sidecar in memory and accepts explicit asset records.
- Page-region pixels are supplied by a future renderer adapter. No rendering, OCR, VLM, table understanding, diagram understanding, confidence calibration, or model execution is implemented here.
- Locator semantics support only the M1.8 PyMuPDF coordinate identifier. Rotation/crop transforms, bbox origin conventions outside this adapter, cross-parser coordinates, non-PDF sources, and fine-grained OCR/table/diagram locators remain unresolved.
- A model or processor output digest guarantees byte consistency only, not factual correctness or grounding. JSON/schema validity does not validate OCR words, image descriptions, table cells, or diagram edges.
- The repository cannot prove that a caller-supplied processor timestamp, configuration, prompt, model version, uncertainty, or diagnostic is truthful. Future adapters need verified model/runtime inventory and controlled provenance.
- A model's image access, tenant policy, parent access semantics, revocation, audit, retention, redaction, and preview reauthorization remain subject to the approved production authorization boundary.
- Untrusted PDF/image parsing still requires worker isolation and memory, pixel, CPU, wall-time, and output limits beyond these data models.

## Test coverage

`tests/test_document_pilot_multimodal_assets.py` builds synthetic PDF bytes in memory and covers deterministic SHA-256 and asset IDs, repeatable serialization, exact source revision replacement, exact PDF sidecar registration, bbox validation and ambiguity, unavailable mappings, cross-tenant rejection, model provenance, parent/derivative traversal, explicit multi-parent traversal, cycles, atomic batch rejection, missing provenance/parents, malformed bytes, digest mismatches, and conflicting identities. PyMuPDF is the existing optional M1.8 dependency; no dependency or binary fixture was added.
