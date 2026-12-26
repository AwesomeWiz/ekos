"""Synthetic revision-bound asset and lineage contract tests."""

from dataclasses import replace
from hashlib import sha256

import pytest

fitz = pytest.importorskip("fitz", reason="optional PyMuPDF dependency is not installed")

from tide.document_pilot import (  # noqa: E402
    ArtifactOrigin,
    AssetDiagnosticCode,
    AssetIdentity,
    AssetKind,
    AssetParentReference,
    ArtifactProvenance,
    DerivedMultimodalArtifact,
    ExtractionIdentity,
    ExtractionProvenance,
    ExtractedImageAsset,
    InMemorySourceRevisionRepository,
    MappingStatus,
    MultimodalArtifactType,
    MultimodalAssetError,
    MultimodalAssetFactory,
    MultimodalAssetRepository,
    MultimodalLocator,
    PageRegionAsset,
    PreprocessingProvenance,
    PyMuPdfExtractor,
    RevisionIdentity,
    SourceIdentity,
    SourceRevision,
    SourceRevisionReference,
    serialize_multimodal_asset,
)
from tide.document_pilot.pdf_extract import PDF_COORDINATE_SYSTEM  # noqa: E402


TENANT = "tenant-a"
TIMESTAMP = "2026-12-21T12:00:00+00:00"


def _pdf(text="source text"):
    document = fitz.open()
    page = document.new_page(width=300, height=400)
    page.insert_text((25, 40), text)
    pixmap = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 3, 3), 0)
    pixmap.clear_with(0x50)
    page.insert_image(fitz.Rect(30, 80, 90, 140), stream=pixmap.tobytes("png"))
    payload = document.tobytes()
    document.close()
    return payload


def _stored_revision(*, tenant=TENANT, revision="rev-1", text="source text"):
    payload = _pdf(text)
    extractor = PyMuPdfExtractor(detect_table_regions=False)
    output = extractor.extract_structured(extractor.make_input(payload))
    normalized = output.to_normalized_extraction()
    record = SourceRevision(
        tenant, "fixture", "instance", "native-id", SourceIdentity("source-1"),
        RevisionIdentity(revision), payload, sha256(payload).hexdigest(),
        ExtractionIdentity(output.extractor_id, output.extractor_version,
                           output.extraction.input_digest, output.extraction.output_digest),
        (), normalized,
    )
    revisions = InMemorySourceRevisionRepository()
    revisions.put(tenant_id=tenant, revision=record)
    reference = SourceRevisionReference.from_revision(record)
    assets = MultimodalAssetRepository(source_revisions=revisions)
    assets.register_pdf_extraction(source_reference=reference, output=output)
    return record, reference, output, revisions, assets


def _locator(reference, output, bbox=None):
    page = output.pages[0]
    width, height = page.width, page.height
    if page.rotation in (90, 270):
        width, height = height, width
    return MultimodalLocator(
        reference, page.page_id, page.page_index, page.page_number,
        bbox or (30.0, 80.0, 90.0, 140.0), PDF_COORDINATE_SYSTEM,
        width, height, page.rotation,
    )


def _extraction_provenance(reference):
    identity = reference.extraction_identity
    return ExtractionProvenance(identity.extractor_id, identity.extractor_version,
        TIMESTAMP, identity.input_digest, identity.output_digest)


def _image(factory, reference, output, *, occurrence=0, locator=None, payload=None):
    found = output.images[occurrence]
    return factory.extracted_image(
        source_reference=reference, page_id=found.page_id, page_index=found.page_index,
        page_number=found.page_number, occurrence_index=occurrence,
        content_bytes=payload if payload is not None else found.encoded_bytes,
        extraction_provenance=_extraction_provenance(reference),
        locator=locator if locator is not None else _locator(reference, output, found.bounding_box),
        mapping_status=MappingStatus.PRESERVED,
    )


def _region(factory, reference, output, *, payload=b"rendered-crop", parents=(), locator=None):
    return factory.page_region(
        source_reference=reference, locator=locator or _locator(reference, output),
        content_bytes=payload, extraction_provenance=_extraction_provenance(reference),
        preprocessing_provenance=PreprocessingProvenance(
            "fixture-renderer", "1.0", sha256(b"config").hexdigest(), TIMESTAMP,
            tuple(factory.digest_strategy.compute(
                parent_asset_digest.content_bytes) for parent_asset_digest in parents)
            or (reference.extraction_identity.input_digest,),
            factory.digest_strategy.compute(payload)),
        parent_assets=tuple(AssetParentReference(parent.asset_identity, reference)
                            for parent in parents),
    )


def _artifact(factory, reference, parent, *, parents=None, kind=MultimodalArtifactType.OCR_TEXT,
              origin=ArtifactOrigin.OCR_TRANSCRIPTION, payload=b"recognized words",
              locators=None, provenance=None, artifact_type_label=None):
    parent_values = tuple(parents or (parent,))
    parent_refs = tuple(AssetParentReference(item.asset_identity, reference)
                        for item in parent_values)
    if provenance is None:
        provenance = ArtifactProvenance(
            "fixture-ocr", "1.0", TIMESTAMP,
            tuple(item.content_digest for item in parent_values),
            sha256(payload).hexdigest(), uncertainty=(("confidence", "unknown"),))
    if locators is None:
        locators = (parent.locator,) if isinstance(parent, (ExtractedImageAsset, PageRegionAsset)) else ()
    return factory.derived_artifact(
        artifact_type=kind, origin=origin, parent_assets=parent_refs,
        locators=locators, content_bytes=payload, content_media_type="application/json",
        provenance=provenance,
        artifact_type_label=(artifact_type_label or "test_output")
        if kind is MultimodalArtifactType.OTHER else None)


def _expect(code, call):
    with pytest.raises(MultimodalAssetError) as error:
        call()
    assert error.value.diagnostic.code is code


def test_deterministic_asset_identity_digest_and_serialization():
    _, reference, output, _, repository = _stored_revision()
    factory = MultimodalAssetFactory()
    first = _image(factory, reference, output)
    second = _image(factory, reference, output)

    assert first.asset_identity == second.asset_identity
    assert first.content_digest == sha256(first.content_bytes).hexdigest()
    assert serialize_multimodal_asset(first) == serialize_multimodal_asset(second)
    assert repository.put(tenant_id=TENANT, asset=first) is first
    _expect(AssetDiagnosticCode.DUPLICATE_ASSET,
            lambda: repository.put(tenant_id=TENANT, asset=first))


def test_same_content_on_replacement_revision_has_distinct_identity_and_old_locator_is_exact():
    old, old_ref, old_output, revisions, repository = _stored_revision()
    new_payload = _pdf("replacement revision")
    extractor = PyMuPdfExtractor(detect_table_regions=False)
    new_output = extractor.extract_structured(extractor.make_input(new_payload))
    new = SourceRevision(
        old.tenant_id, old.source_system, old.source_instance, old.native_source_id,
        old.source_identity, RevisionIdentity("rev-2"), new_payload, sha256(new_payload).hexdigest(),
        ExtractionIdentity(new_output.extractor_id, new_output.extractor_version,
                           new_output.extraction.input_digest, new_output.extraction.output_digest),
        (), new_output.to_normalized_extraction())
    revisions.put(tenant_id=TENANT, revision=new)
    new_ref = SourceRevisionReference.from_revision(new)
    repository.register_pdf_extraction(source_reference=new_ref, output=new_output)
    factory = MultimodalAssetFactory()
    old_asset = _image(factory, old_ref, old_output)
    new_asset = _image(factory, new_ref, new_output)
    repository.put(tenant_id=TENANT, asset=old_asset)
    repository.put(tenant_id=TENANT, asset=new_asset)

    assert old_asset.asset_identity != new_asset.asset_identity
    assert old_asset.locator.source_reference.revision_identity == old.revision_identity
    wrong_revision_locator = replace(new_asset.locator, source_reference=old_ref)
    stale = _image(factory, new_ref, new_output, locator=wrong_revision_locator)
    _expect(AssetDiagnosticCode.INVALID_LOCATOR,
            lambda: repository.put(tenant_id=TENANT, asset=stale))


def test_locator_rejects_invalid_coordinates_and_requires_registered_exact_extraction():
    _, reference, output, _, repository = _stored_revision()
    locator = _locator(reference, output, (-1.0, 4.0, 20.0, 30.0))
    _expect(AssetDiagnosticCode.INVALID_LOCATOR,
            lambda: repository.validate_locator(tenant_id=TENANT, locator=locator))
    unregistered = MultimodalAssetRepository(source_revisions=repository.source_revisions)
    _expect(AssetDiagnosticCode.EXTRACTION_NOT_REGISTERED,
            lambda: unregistered.validate_locator(tenant_id=TENANT,
                                                   locator=_locator(reference, output)))


def test_locator_resolution_rejects_ambiguous_assets():
    _, reference, output, _, repository = _stored_revision()
    factory = MultimodalAssetFactory()
    locator = _locator(reference, output)
    first = _region(factory, reference, output, payload=b"crop one", locator=locator)
    second = _region(factory, reference, output, payload=b"crop two", locator=locator)
    repository.put_many(tenant_id=TENANT, assets=(first, second))
    _expect(AssetDiagnosticCode.AMBIGUOUS_LOCATOR,
            lambda: repository.resolve_locator(tenant_id=TENANT, locator=locator))


def test_extracted_image_records_unavailable_geometry_without_fabricating_it():
    _, reference, output, _, repository = _stored_revision()
    image_info = output.images[0]
    output_without_box = replace(output, images=(replace(image_info, bounding_box=None),))
    repository = MultimodalAssetRepository(source_revisions=repository.source_revisions)
    repository.register_pdf_extraction(source_reference=reference, output=output_without_box)
    asset = MultimodalAssetFactory().extracted_image(
        source_reference=reference, page_id=image_info.page_id,
        page_index=image_info.page_index, page_number=image_info.page_number,
        occurrence_index=image_info.occurrence_index, content_bytes=image_info.encoded_bytes,
        extraction_provenance=_extraction_provenance(reference), locator=None,
        mapping_status=MappingStatus.UNAVAILABLE,
        mapping_limitation="Parser did not provide an image occurrence box.")
    repository.put(tenant_id=TENANT, asset=asset)
    assert asset.locator is None
    assert asset.mapping_status is MappingStatus.UNAVAILABLE


def test_cross_tenant_asset_and_parent_references_are_rejected():
    _, reference, output, _, repository = _stored_revision()
    factory = MultimodalAssetFactory()
    asset = _image(factory, reference, output)
    _expect(AssetDiagnosticCode.CROSS_TENANT,
            lambda: repository.put(tenant_id="tenant-b", asset=asset))

    other_revision, other_ref, other_output, _, _ = _stored_revision(tenant="tenant-b")
    other_asset = _image(factory, other_ref, other_output)
    _expect(AssetDiagnosticCode.CROSS_TENANT,
            lambda: repository.put(tenant_id=TENANT, asset=other_asset))
    assert other_revision.tenant_id == "tenant-b"


def test_derived_artifact_preserves_origin_model_and_parent_lineage_deterministically():
    _, reference, output, _, repository = _stored_revision()
    factory = MultimodalAssetFactory()
    image = _image(factory, reference, output)
    repository.put(tenant_id=TENANT, asset=image)
    derived = _artifact(factory, reference, image, kind=MultimodalArtifactType.IMAGE_DESCRIPTION,
        origin=ArtifactOrigin.MODEL_INTERPRETATION, payload=b'{"description":"a square image"}',
        provenance=ArtifactProvenance(
            "vision-processor", "2.0", TIMESTAMP, (image.content_digest,),
            sha256(b'{"description":"a square image"}').hexdigest(),
            model_name="local-vlm", model_version="sha256:model-digest",
            prompt_template_version="image-description-v1",
            uncertainty=(("confidence", "unavailable"),)))
    repository.put(tenant_id=TENANT, asset=derived)

    assert derived.origin is ArtifactOrigin.MODEL_INTERPRETATION
    assert derived.artifact_type is MultimodalArtifactType.IMAGE_DESCRIPTION
    assert tuple(item.asset_identity for item in repository.traverse(
        tenant_id=TENANT, asset_identity=derived.asset_identity)) == (
            image.asset_identity, derived.asset_identity)
    assert repository.derivatives(tenant_id=TENANT,
                                 parent_identity=image.asset_identity) == (derived,)
    assert derived.content_bytes != image.content_bytes


def test_missing_provenance_parent_and_mismatched_extraction_are_rejected():
    _, reference, output, _, repository = _stored_revision()
    factory = MultimodalAssetFactory()
    good = _image(factory, reference, output)
    missing = replace(good, extraction_provenance=None)
    _expect(AssetDiagnosticCode.INVALID_PROVENANCE,
            lambda: repository.put(tenant_id=TENANT, asset=missing))

    unattached = _artifact(factory, reference, good)
    _expect(AssetDiagnosticCode.MISSING_PARENT,
            lambda: repository.put(tenant_id=TENANT, asset=unattached))
    repository.put(tenant_id=TENANT, asset=good)
    wrong_provenance = replace(good.extraction_provenance,
                               extractor_version="different-version")
    wrong_identity = factory.extracted_image(
        source_reference=reference, page_id=good.page_id, page_index=good.page_index,
        page_number=good.page_number, occurrence_index=good.occurrence_index,
        content_bytes=good.content_bytes, locator=good.locator,
        mapping_status=MappingStatus.PRESERVED, extraction_provenance=wrong_provenance)
    fresh_repository = MultimodalAssetRepository(source_revisions=repository.source_revisions)
    fresh_repository.register_pdf_extraction(source_reference=reference, output=output)
    _expect(AssetDiagnosticCode.INVALID_PROVENANCE,
            lambda: fresh_repository.put(tenant_id=TENANT, asset=wrong_identity))


def test_model_artifacts_require_exact_model_and_prompt_versions():
    _, reference, output, _, repository = _stored_revision()
    factory = MultimodalAssetFactory()
    image = _image(factory, reference, output)
    repository.put(tenant_id=TENANT, asset=image)
    payload = b'{"nodes":[]}'
    provenance = ArtifactProvenance("vlm", "1", TIMESTAMP, (image.content_digest,),
        sha256(payload).hexdigest(), model_name="model", model_version="v1")
    artifact = _artifact(factory, reference, image, kind=MultimodalArtifactType.DIAGRAM_INTERPRETATION,
        origin=ArtifactOrigin.MODEL_INTERPRETATION, payload=payload, provenance=provenance)
    _expect(AssetDiagnosticCode.INVALID_PROVENANCE,
            lambda: repository.put(tenant_id=TENANT, asset=artifact))


def test_malformed_payload_digest_and_conflicting_identity_rejected():
    _, reference, output, _, repository = _stored_revision()
    factory = MultimodalAssetFactory()
    image = _image(factory, reference, output)
    wrong_bytes = replace(image, content_bytes=bytearray(image.content_bytes))
    _expect(AssetDiagnosticCode.MALFORMED_ASSET,
            lambda: repository.put(tenant_id=TENANT, asset=wrong_bytes))
    bad_digest = replace(image, content_digest="0" * 64)
    _expect(AssetDiagnosticCode.INVALID_DIGEST,
            lambda: repository.put(tenant_id=TENANT, asset=bad_digest))
    repository.put(tenant_id=TENANT, asset=image)
    conflict = replace(image, content_bytes=b"different-bytes")
    _expect(AssetDiagnosticCode.CONFLICTING_IDENTITY,
            lambda: repository.put(tenant_id=TENANT, asset=conflict))


def test_cycle_in_batch_is_rejected_atomically_and_traversal_is_stable():
    _, reference, output, _, repository = _stored_revision()
    factory = MultimodalAssetFactory()
    image_a = _region(factory, reference, output, payload=b"region-a")
    second_locator = _locator(reference, output, (110.0, 170.0, 160.0, 220.0))
    image_b = _region(factory, reference, output, payload=b"region-b", locator=second_locator)
    # Explicitly form an invalid import batch with mutually referring identities.
    a = DerivedMultimodalArtifact(
        AssetIdentity("cycle-a"), MultimodalArtifactType.OTHER, ArtifactOrigin.OCR_TRANSCRIPTION,
        (AssetParentReference(AssetIdentity("cycle-b"), reference),), (), b"a", "text/plain",
        sha256(b"a").hexdigest(), ArtifactProvenance("p", "1", TIMESTAMP,
            (sha256(b"b").hexdigest(),), sha256(b"a").hexdigest()), "cycle_fixture")
    b = DerivedMultimodalArtifact(
        AssetIdentity("cycle-b"), MultimodalArtifactType.OTHER, ArtifactOrigin.OCR_TRANSCRIPTION,
        (AssetParentReference(AssetIdentity("cycle-a"), reference),), (), b"b", "text/plain",
        sha256(b"b").hexdigest(), ArtifactProvenance("p", "1", TIMESTAMP,
            (sha256(b"a").hexdigest(),), sha256(b"b").hexdigest()), "cycle_fixture")
    _expect(AssetDiagnosticCode.CYCLE,
            lambda: repository.put_many(tenant_id=TENANT, assets=(a, b)))
    _expect(AssetDiagnosticCode.MISSING_PARENT,
            lambda: repository.get(tenant_id=TENANT, asset_identity=AssetIdentity("cycle-a")))

    # Parent-first traversal remains deterministic for a valid shared-parent graph.
    repository.put_many(tenant_id=TENANT, assets=(image_a, image_b))
    first = _artifact(factory, reference, image_a, parents=(image_b, image_a),
                      kind=MultimodalArtifactType.OTHER)
    repository.put(tenant_id=TENANT, asset=first)
    expected = tuple(item.asset_identity for item in repository.traverse(
        tenant_id=TENANT, asset_identity=first.asset_identity))
    assert repository.traverse(tenant_id=TENANT, asset_identity=first.asset_identity) == \
        repository.traverse(tenant_id=TENANT, asset_identity=first.asset_identity)
    assert expected[-1] == first.asset_identity
    assert expected[:-1] == tuple(sorted((image_a.asset_identity, image_b.asset_identity),
                                         key=lambda item: item.value))


def test_exact_image_sidecar_registration_rejects_wrong_revision_or_extraction():
    revision, reference, output, _, repository = _stored_revision()
    other, other_ref, other_output, _, _ = _stored_revision(revision="rev-other", text="other text")
    repository.source_revisions.put(tenant_id=TENANT, revision=other)
    _expect(AssetDiagnosticCode.EXTRACTION_MISMATCH,
            lambda: repository.register_pdf_extraction(source_reference=other_ref, output=output))
    assert other.tenant_id == reference.tenant_id
    wrong_output = replace(output, source_bytes_digest="0" * 64)
    _expect(AssetDiagnosticCode.EXTRACTION_MISMATCH,
            lambda: repository.register_pdf_extraction(source_reference=reference, output=wrong_output))
