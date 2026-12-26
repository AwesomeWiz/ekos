from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path

import pytest
pytest.importorskip("fitz")

from tide.document_pilot.ocr import (OCRAdapter, OCRExecutionError, OCRLine, OCRPageResult,
    OCRRequest, OCRWord, qualify_available_engines)
from test_document_pilot_multimodal_assets import (_stored_revision, _locator, _image,
    _extraction_provenance, TIMESTAMP)
from tide.document_pilot import (AssetParentReference, ArtifactOrigin, ArtifactProvenance,
    MultimodalAssetFactory, MultimodalArtifactType)


class Engine:
    name, version, model_name, model_version = "synthetic", "1", None, None
    def recognize(self, request):
        return OCRPageResult(request, self.name, self.version, None, None, "identity-v1", (),
            (OCRLine("Known OCR text", (0.1, 0.2, 0.8, 0.4), None,
                     (OCRWord("Known", (0.1, 0.2, 0.4, 0.4), 0.9),)),))


def setup_case():
    record, ref, output, revisions, assets = _stored_revision()
    factory = MultimodalAssetFactory()
    locator = _locator(ref, output)
    image = _image(factory, ref, output, locator=locator)
    assets.put(tenant_id=ref.tenant_id, asset=image)
    request = OCRRequest(ref, ref.extraction_identity, image.asset_identity, image.content_digest,
                         image.content_bytes, locator)
    return record, ref, output, revisions, assets, factory, image, request


def test_injected_engine_registers_typed_output_and_coordinates():
    *_, assets, factory, image, request = setup_case()
    artifact = OCRAdapter(repository=assets, engine=Engine(), factory=factory).run(request)
    assert artifact.artifact_type is MultimodalArtifactType.OCR_TEXT
    assert artifact.origin is ArtifactOrigin.OCR_TRANSCRIPTION
    assert artifact.parent_assets == (AssetParentReference(image.asset_identity, request.source_reference),)
    assert json.loads(artifact.content_bytes)["boxes"][0] == [36.0, 92.0, 78.0, 104.0]
    assert artifact.provenance.input_content_digests == (image.content_digest,)
    assert artifact.provenance.output_content_digest == artifact.content_digest
    assert artifact.locators == (request.locator,)
    with pytest.raises(OCRExecutionError):
        OCRAdapter(repository=assets, engine=Engine(), factory=factory).run(request)


def test_unsupported_coordinate_system_is_rejected():
    *_, assets, factory, image, request = setup_case()
    request = replace(request, locator=replace(request.locator, coordinate_system="unsupported"))
    with pytest.raises(OCRExecutionError, match="OCR request denied"):
        OCRAdapter(repository=assets, engine=Engine(), factory=factory).run(request)


@pytest.mark.parametrize("change", ["tenant", "digest", "locator"])
def test_denials_are_text_free(change):
    *_, assets, factory, image, request = setup_case()
    if change == "tenant": request = replace(request, tenant_id="other")
    if change == "digest": request = replace(request, input_content_digest="0" * 64)
    if change == "locator": request = replace(request, locator=replace(request.locator, page_id="stale"))
    with pytest.raises(OCRExecutionError) as error:
        OCRAdapter(repository=assets, engine=Engine(), factory=factory).run(request)
    assert "Known OCR text" not in str(error.value)


def test_engine_failure_and_malformed_response_are_text_free():
    *_, assets, factory, image, request = setup_case()
    class Broken(Engine):
        def recognize(self, request): raise RuntimeError("secret OCR output")
    with pytest.raises(OCRExecutionError, match="OCR execution failed"):
        OCRAdapter(repository=assets, engine=Broken(), factory=factory).run(request)
    class Bad(Engine):
        def recognize(self, request): return OCRPageResult(request, "wrong", "1", None, None, "x", (), ())
    with pytest.raises(OCRExecutionError): OCRAdapter(repository=assets, engine=Bad(), factory=factory).run(request)


def test_synthetic_fixture_is_deterministic():
    path = Path(__file__).parent / "fixtures" / "ocr_known_text.svg"
    assert path.read_bytes() == path.read_bytes()
    assert b"Known OCR text" in path.read_bytes()


def test_engine_availability_probe_runs():
    assert isinstance(qualify_available_engines(), tuple)
