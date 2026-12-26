"""Provisional immutable multimodal asset and exact-revision provenance contracts.

This module is deliberately separate from M1.2 source revisions and M1.4 lineage.
Its local SHA-256 identity and JSON encodings are replaceable pilot conventions,
not canonical shared contracts. It performs no OCR, model inference, persistence,
or authorization.
"""

from __future__ import annotations

import base64
import json
import math
import re
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from hashlib import sha256
from threading import RLock
from typing import Protocol, TypeAlias

from .lineage import MappingStatus
from .pdf_extract import PDF_COORDINATE_SYSTEM, PdfExtractionOutput
from .source_revisions import (
    ExtractionIdentity,
    RevisionIdentity,
    SourceIdentity,
    SourceRevision,
    SourceRevisionError,
    SourceRevisionRepository,
)


class AssetKind(str, Enum):
    EXTRACTED_IMAGE = "extracted_image"
    PAGE_REGION = "page_region"
    DERIVED_ARTIFACT = "derived_artifact"


class MultimodalArtifactType(str, Enum):
    OCR_TEXT = "ocr_text"
    IMAGE_DESCRIPTION = "image_description"
    TABLE_STRUCTURE = "table_structure"
    DIAGRAM_INTERPRETATION = "diagram_interpretation"
    OTHER = "other"


class ArtifactOrigin(str, Enum):
    EXTRACTOR_OBSERVATION = "extractor_observation"
    OCR_TRANSCRIPTION = "ocr_transcription"
    MODEL_INTERPRETATION = "model_interpretation"
    HUMAN_REVIEW = "human_review"


class AssetDiagnosticSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class AssetDiagnosticCode(str, Enum):
    MALFORMED_ASSET = "malformed_asset"
    MISSING_SOURCE_REVISION = "missing_source_revision"
    STALE_SOURCE_REVISION = "stale_source_revision"
    CROSS_TENANT = "cross_tenant"
    EXTRACTION_MISMATCH = "extraction_mismatch"
    EXTRACTION_NOT_REGISTERED = "extraction_not_registered"
    INVALID_LOCATOR = "invalid_locator"
    STALE_LOCATOR = "stale_locator"
    AMBIGUOUS_LOCATOR = "ambiguous_locator"
    MISSING_PARENT = "missing_parent"
    CYCLE = "cycle"
    DUPLICATE_ASSET = "duplicate_asset"
    CONFLICTING_IDENTITY = "conflicting_identity"
    INVALID_PROVENANCE = "invalid_provenance"
    INVALID_DIGEST = "invalid_digest"
    INVALID_IDENTITY = "invalid_identity"


@dataclass(frozen=True, slots=True)
class AssetDiagnostic:
    code: AssetDiagnosticCode
    message: str
    severity: AssetDiagnosticSeverity = AssetDiagnosticSeverity.ERROR
    tenant_id: str | None = None
    asset_identity: str | None = None


class MultimodalAssetError(ValueError):
    def __init__(self, diagnostic: AssetDiagnostic):
        super().__init__(diagnostic.message)
        self.diagnostic = diagnostic


@dataclass(frozen=True, slots=True)
class AssetIdentity:
    """Opaque local asset token, distinct from all source/revision/extraction IDs."""

    value: str


@dataclass(frozen=True, slots=True)
class SourceRevisionReference:
    """Exact tenant, source, revision and extraction tuple for one PDF revision."""

    tenant_id: str
    source_identity: SourceIdentity
    revision_identity: RevisionIdentity
    extraction_identity: ExtractionIdentity

    @classmethod
    def from_revision(cls, revision: SourceRevision) -> "SourceRevisionReference":
        if type(revision) is not SourceRevision:
            raise _error(AssetDiagnosticCode.MALFORMED_ASSET,
                         "A typed exact source revision is required.")
        return cls(revision.tenant_id, revision.source_identity,
                   revision.revision_identity, revision.extraction_identity)


@dataclass(frozen=True, slots=True)
class MultimodalLocator:
    """Exact page-region locator in an explicit source-page coordinate space.

    Coordinates are page-local points. The page dimensions describe the unrotated
    visible coordinate extent; rotation is retained separately. The coordinate
    system string is adapter-local until shared locator approval.
    """

    source_reference: SourceRevisionReference
    page_id: str
    page_index: int
    page_number: int
    bounding_box: tuple[float, float, float, float]
    coordinate_system: str
    page_width: float
    page_height: float
    rotation: int


@dataclass(frozen=True, slots=True)
class AssetProcessingDiagnostic:
    code: str
    message: str
    severity: AssetDiagnosticSeverity = AssetDiagnosticSeverity.WARNING


@dataclass(frozen=True, slots=True)
class ExtractionProvenance:
    extractor_name: str
    extractor_version: str
    processing_timestamp: str
    input_content_digest: str
    extraction_output_digest: str
    diagnostics: tuple[AssetProcessingDiagnostic, ...] = ()


@dataclass(frozen=True, slots=True)
class PreprocessingProvenance:
    preprocessor_name: str
    preprocessor_version: str
    configuration_digest: str
    processing_timestamp: str
    input_content_digests: tuple[str, ...]
    output_content_digest: str
    diagnostics: tuple[AssetProcessingDiagnostic, ...] = ()


@dataclass(frozen=True, slots=True)
class ArtifactProvenance:
    processor_name: str
    processor_version: str
    processing_timestamp: str
    input_content_digests: tuple[str, ...]
    output_content_digest: str
    model_name: str | None = None
    model_version: str | None = None
    prompt_template_version: str | None = None
    preprocessing_name: str | None = None
    preprocessing_version: str | None = None
    configuration_digest: str | None = None
    diagnostics: tuple[AssetProcessingDiagnostic, ...] = ()
    uncertainty: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class AssetParentReference:
    asset_identity: AssetIdentity
    source_reference: SourceRevisionReference


@dataclass(frozen=True, slots=True)
class ExtractedImageAsset:
    asset_identity: AssetIdentity
    source_reference: SourceRevisionReference
    page_id: str
    page_index: int
    page_number: int
    occurrence_index: int
    content_bytes: bytes
    content_digest: str
    extraction_provenance: ExtractionProvenance
    locator: MultimodalLocator | None = None
    mapping_status: MappingStatus = MappingStatus.PRESERVED
    mapping_limitation: str | None = None
    parent_assets: tuple[AssetParentReference, ...] = ()
    asset_kind: AssetKind = AssetKind.EXTRACTED_IMAGE


@dataclass(frozen=True, slots=True)
class PageRegionAsset:
    """Immutable rendered/cropped bytes for a valid exact PDF page region."""

    asset_identity: AssetIdentity
    source_reference: SourceRevisionReference
    locator: MultimodalLocator
    content_bytes: bytes
    content_digest: str
    extraction_provenance: ExtractionProvenance
    preprocessing_provenance: PreprocessingProvenance
    parent_assets: tuple[AssetParentReference, ...] = ()
    asset_kind: AssetKind = AssetKind.PAGE_REGION


@dataclass(frozen=True, slots=True)
class DerivedMultimodalArtifact:
    """Separate immutable OCR/model/table/diagram output; never native text replacement."""

    asset_identity: AssetIdentity
    artifact_type: MultimodalArtifactType
    origin: ArtifactOrigin
    parent_assets: tuple[AssetParentReference, ...]
    locators: tuple[MultimodalLocator, ...]
    content_bytes: bytes
    content_media_type: str
    content_digest: str
    provenance: ArtifactProvenance
    artifact_type_label: str | None = None
    mapping_status: MappingStatus = MappingStatus.PRESERVED
    mapping_limitation: str | None = None
    asset_kind: AssetKind = AssetKind.DERIVED_ARTIFACT

    @property
    def tenant_id(self) -> str:
        return self.parent_assets[0].source_reference.tenant_id if self.parent_assets else ""


MultimodalAsset: TypeAlias = ExtractedImageAsset | PageRegionAsset | DerivedMultimodalArtifact


class ContentDigestStrategy(Protocol):
    def compute(self, content: bytes) -> str: ...

    def is_valid(self, digest: str) -> bool: ...


class AssetIdentityStrategy(Protocol):
    def identify(self, *, material: bytes) -> AssetIdentity: ...


class Sha256ContentDigestStrategy:
    """Provisional content digest; replaceable independently of source identity."""

    def compute(self, content: bytes) -> str:
        if type(content) is not bytes:
            raise TypeError("Content digest input must be immutable bytes.")
        return sha256(content).hexdigest()

    def is_valid(self, digest: str) -> bool:
        return isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest) is not None


class Sha256AssetIdentityStrategy:
    """Versioned deterministic pilot identity; not a canonical shared ID contract."""

    def identify(self, *, material: bytes) -> AssetIdentity:
        return AssetIdentity("mmasset:v1:sha256:" + sha256(material).hexdigest())


class MultimodalAssetFactory:
    def __init__(self, *, digest_strategy: ContentDigestStrategy | None = None,
                 identity_strategy: AssetIdentityStrategy | None = None) -> None:
        self.digest_strategy = digest_strategy or Sha256ContentDigestStrategy()
        self.identity_strategy = identity_strategy or Sha256AssetIdentityStrategy()

    def extracted_image(self, *, source_reference: SourceRevisionReference,
                        page_id: str, page_index: int, page_number: int,
                        occurrence_index: int, content_bytes: bytes,
                        extraction_provenance: ExtractionProvenance,
                        locator: MultimodalLocator | None = None,
                        mapping_status: MappingStatus = MappingStatus.PRESERVED,
                        mapping_limitation: str | None = None,
                        parent_assets: tuple[AssetParentReference, ...] = ()) -> ExtractedImageAsset:
        digest = self.digest_strategy.compute(content_bytes)
        provisional = ExtractedImageAsset(
            AssetIdentity("pending"), source_reference, page_id, page_index, page_number,
            occurrence_index, content_bytes, digest, extraction_provenance, locator,
            mapping_status, mapping_limitation, parent_assets)
        identity = self.identity_strategy.identify(material=_canonical(_identity_document(provisional)))
        return _replace_identity(provisional, identity)

    def page_region(self, *, source_reference: SourceRevisionReference,
                    locator: MultimodalLocator, content_bytes: bytes,
                    extraction_provenance: ExtractionProvenance,
                    preprocessing_provenance: PreprocessingProvenance,
                    parent_assets: tuple[AssetParentReference, ...] = ()) -> PageRegionAsset:
        digest = self.digest_strategy.compute(content_bytes)
        provisional = PageRegionAsset(AssetIdentity("pending"), source_reference, locator,
                                      content_bytes, digest, extraction_provenance,
                                      preprocessing_provenance, parent_assets)
        identity = self.identity_strategy.identify(material=_canonical(_identity_document(provisional)))
        return _replace_identity(provisional, identity)

    def derived_artifact(self, *, artifact_type: MultimodalArtifactType,
                         origin: ArtifactOrigin,
                         parent_assets: tuple[AssetParentReference, ...],
                         locators: tuple[MultimodalLocator, ...],
                         content_bytes: bytes, content_media_type: str,
                         provenance: ArtifactProvenance,
                         artifact_type_label: str | None = None,
                         mapping_status: MappingStatus = MappingStatus.PRESERVED,
                         mapping_limitation: str | None = None) -> DerivedMultimodalArtifact:
        digest = self.digest_strategy.compute(content_bytes)
        provisional = DerivedMultimodalArtifact(
            AssetIdentity("pending"), artifact_type, origin, parent_assets, locators,
            content_bytes, content_media_type, digest, provenance, artifact_type_label,
            mapping_status, mapping_limitation)
        identity = self.identity_strategy.identify(material=_canonical(_identity_document(provisional)))
        return _replace_identity(provisional, identity)


class MultimodalAssetRepository:
    """Append-only in-memory asset graph anchored to exact stored source revisions."""

    def __init__(self, *, source_revisions: SourceRevisionRepository,
                 digest_strategy: ContentDigestStrategy | None = None,
                 identity_strategy: AssetIdentityStrategy | None = None) -> None:
        self.source_revisions = source_revisions
        self.digest_strategy = digest_strategy or Sha256ContentDigestStrategy()
        self.identity_strategy = identity_strategy or Sha256AssetIdentityStrategy()
        self._extractions: dict[SourceRevisionReference, PdfExtractionOutput] = {}
        self._assets: dict[tuple[str, AssetIdentity], MultimodalAsset] = {}
        self._lock = RLock()

    def register_pdf_extraction(self, *, source_reference: SourceRevisionReference,
                                output: PdfExtractionOutput) -> None:
        """Bind M1.8's in-memory sidecar to one exact tenant/revision/extraction."""
        _validate_source_reference(source_reference)
        if type(output) is not PdfExtractionOutput:
            raise _error(AssetDiagnosticCode.MALFORMED_ASSET,
                         "A typed PDF extraction output is required.", source_reference.tenant_id)
        revision = self._get_revision(source_reference)
        identity = source_reference.extraction_identity
        if (output.extractor_id != identity.extractor_id
                or output.extractor_version != identity.extractor_version
                or output.extraction.input_digest != identity.input_digest
                or output.extraction.output_digest != identity.output_digest
                or output.source_bytes_digest != identity.input_digest
                or output.extraction != revision.extraction.source_result):
            raise _error(AssetDiagnosticCode.EXTRACTION_MISMATCH,
                         "PDF sidecar does not match this exact stored extraction and source revision.",
                         source_reference.tenant_id)
        with self._lock:
            previous = self._extractions.get(source_reference)
            if previous is not None and previous != output:
                raise _error(AssetDiagnosticCode.CONFLICTING_IDENTITY,
                             "Exact source extraction already has different PDF sidecar metadata.",
                             source_reference.tenant_id)
            self._extractions[source_reference] = output

    def put(self, *, tenant_id: str, asset: MultimodalAsset) -> MultimodalAsset:
        return self.put_many(tenant_id=tenant_id, assets=(asset,))[0]

    def put_many(self, *, tenant_id: str,
                 assets: tuple[MultimodalAsset, ...]) -> tuple[MultimodalAsset, ...]:
        """Validate an asset batch and its graph before one atomic insertion."""
        if (not isinstance(tenant_id, str) or not tenant_id
                or type(assets) is not tuple or not assets):
            raise _error(AssetDiagnosticCode.MALFORMED_ASSET,
                         "A tenant and non-empty immutable asset tuple are required.", tenant_id)
        with self._lock:
            candidate = dict(self._assets)
            batch_keys: set[tuple[str, AssetIdentity]] = set()
            for asset in assets:
                _validate_asset_shape(asset, tenant_id)
                key = (tenant_id, asset.asset_identity)
                if key in batch_keys:
                    raise _error(AssetDiagnosticCode.DUPLICATE_ASSET,
                                 "Asset identity is duplicated in the write batch.", tenant_id,
                                 asset.asset_identity)
                batch_keys.add(key)
                if key in self._assets:
                    code = (AssetDiagnosticCode.DUPLICATE_ASSET
                            if self._assets[key] == asset else AssetDiagnosticCode.CONFLICTING_IDENTITY)
                    raise _error(code, "Asset identity already exists and records are immutable.",
                                 tenant_id, asset.asset_identity)
                candidate[key] = asset

            _check_asset_cycles(tenant_id, candidate)
            for asset in assets:
                self._validate_asset(tenant_id, asset, candidate)
            # No mutation happens before all source, locator, provenance and graph checks pass.
            self._assets.update({(tenant_id, asset.asset_identity): asset for asset in assets})
            return assets

    def get(self, *, tenant_id: str, asset_identity: AssetIdentity) -> MultimodalAsset:
        if not isinstance(tenant_id, str) or not tenant_id or type(asset_identity) is not AssetIdentity:
            raise _error(AssetDiagnosticCode.MALFORMED_ASSET,
                         "Tenant and typed asset identity are required.", tenant_id)
        with self._lock:
            result = self._assets.get((tenant_id, asset_identity))
            if result is not None:
                return result
            if any(identity == asset_identity and owner != tenant_id
                   for owner, identity in self._assets):
                raise _error(AssetDiagnosticCode.CROSS_TENANT,
                             "Asset is scoped to a different tenant.", tenant_id, asset_identity)
        raise _error(AssetDiagnosticCode.MISSING_PARENT,
                     "Exact tenant-scoped asset identity was not found.", tenant_id, asset_identity)

    def validate_locator(self, *, tenant_id: str, locator: MultimodalLocator) -> None:
        _validate_locator_shape(locator)
        if locator.source_reference.tenant_id != tenant_id:
            raise _error(AssetDiagnosticCode.CROSS_TENANT,
                         "Locator and repository tenant do not match.", tenant_id)
        self._get_revision(locator.source_reference)
        output = self._extractions.get(locator.source_reference)
        if output is None:
            raise _error(AssetDiagnosticCode.EXTRACTION_NOT_REGISTERED,
                         "Exact PDF extraction sidecar is not registered for this revision.", tenant_id)
        matches = [page for page in output.pages
                   if page.page_id == locator.page_id
                   and page.page_index == locator.page_index
                   and page.page_number == locator.page_number]
        if not matches:
            raise _error(AssetDiagnosticCode.STALE_LOCATOR,
                         "Page locator is absent from the exact registered extraction.", tenant_id)
        if len(matches) != 1:
            raise _error(AssetDiagnosticCode.AMBIGUOUS_LOCATOR,
                         "Page ID/index/number is ambiguous in the exact extraction.", tenant_id)
        page = matches[0]
        # M1.8 width/height use the visible page.rect (rotation-applied). The locator
        # coordinate space is unrotated, so quarter turns swap its coordinate extent.
        expected_width, expected_height = float(page.width), float(page.height)
        if page.rotation in (90, 270):
            expected_width, expected_height = expected_height, expected_width
        if (not math.isclose(locator.page_width, expected_width, abs_tol=1e-6)
                or not math.isclose(locator.page_height, expected_height, abs_tol=1e-6)
                or locator.rotation != page.rotation):
            raise _error(AssetDiagnosticCode.INVALID_LOCATOR,
                         "Locator page dimensions or rotation disagree with exact PDF page metadata.", tenant_id)
        x0, y0, x1, y1 = locator.bounding_box
        if x0 < 0 or y0 < 0 or x1 > expected_width or y1 > expected_height:
            raise _error(AssetDiagnosticCode.INVALID_LOCATOR,
                         "Locator bounding box falls outside the declared unrotated page extent.", tenant_id)

    def resolve_locator(self, *, tenant_id: str, locator: MultimodalLocator,
                        asset_kind: AssetKind | None = None) -> MultimodalAsset:
        self.validate_locator(tenant_id=tenant_id, locator=locator)
        with self._lock:
            matches = [asset for (owner, _), asset in self._assets.items()
                       if owner == tenant_id and (asset_kind is None or asset.asset_kind is asset_kind)
                       and locator in _asset_locators(asset)]
        if not matches:
            raise _error(AssetDiagnosticCode.STALE_LOCATOR,
                         "No exact multimodal asset is bound to this locator.", tenant_id)
        if len(matches) != 1:
            raise _error(AssetDiagnosticCode.AMBIGUOUS_LOCATOR,
                         "Locator matches multiple exact multimodal assets.", tenant_id)
        return matches[0]

    def traverse(self, *, tenant_id: str,
                 asset_identity: AssetIdentity) -> tuple[MultimodalAsset, ...]:
        """Return deterministic parent-first depth-first asset lineage."""
        visited: set[AssetIdentity] = set()
        active: set[AssetIdentity] = set()
        ordered: list[MultimodalAsset] = []

        def visit(identity: AssetIdentity) -> None:
            if identity in active:
                raise _error(AssetDiagnosticCode.CYCLE,
                             "Cycle detected in multimodal asset lineage.", tenant_id, identity)
            if identity in visited:
                return
            item = self.get(tenant_id=tenant_id, asset_identity=identity)
            active.add(identity)
            for parent in sorted(item.parent_assets, key=lambda link: link.asset_identity.value):
                visit(parent.asset_identity)
            active.remove(identity)
            visited.add(identity)
            ordered.append(item)

        visit(asset_identity)
        return tuple(ordered)

    def derivatives(self, *, tenant_id: str,
                    parent_identity: AssetIdentity) -> tuple[MultimodalAsset, ...]:
        """Return direct derivatives in stable identity order without access inheritance."""
        self.get(tenant_id=tenant_id, asset_identity=parent_identity)
        with self._lock:
            children = [asset for (owner, _), asset in self._assets.items()
                        if owner == tenant_id and any(
                            parent.asset_identity == parent_identity for parent in asset.parent_assets)]
        return tuple(sorted(children, key=lambda asset: asset.asset_identity.value))

    def _get_revision(self, reference: SourceRevisionReference) -> SourceRevision:
        try:
            revision = self.source_revisions.get(
                tenant_id=reference.tenant_id, source_identity=reference.source_identity,
                revision_identity=reference.revision_identity)
        except SourceRevisionError as error:
            code = (AssetDiagnosticCode.CROSS_TENANT
                    if error.diagnostic.code.value == "cross_tenant_access"
                    else AssetDiagnosticCode.MISSING_SOURCE_REVISION)
            raise _error(code, "Exact source revision is unavailable for this asset.",
                         reference.tenant_id) from error
        if revision.extraction_identity != reference.extraction_identity:
            raise _error(AssetDiagnosticCode.EXTRACTION_MISMATCH,
                         "Asset extraction identity does not match the exact source revision.",
                         reference.tenant_id)
        return revision

    def _validate_asset(self, tenant_id, asset, candidate) -> None:
        references = _asset_source_references(asset)
        if not references:
            raise _error(AssetDiagnosticCode.INVALID_PROVENANCE,
                         "Asset must retain at least one exact source revision reference.", tenant_id,
                         asset.asset_identity)
        for reference in references:
            _validate_source_reference(reference)
            if reference.tenant_id != tenant_id:
                raise _error(AssetDiagnosticCode.CROSS_TENANT,
                             "Asset lineage crosses tenant boundaries.", tenant_id, asset.asset_identity)
            self._get_revision(reference)
        expected_digest = self.digest_strategy.compute(asset.content_bytes)
        if (not self.digest_strategy.is_valid(asset.content_digest)
                or asset.content_digest != expected_digest):
            raise _error(AssetDiagnosticCode.INVALID_DIGEST,
                         "Asset content digest does not match immutable output bytes.", tenant_id,
                         asset.asset_identity)
        expected_identity = self.identity_strategy.identify(
            material=_canonical(_identity_document(asset)))
        if asset.asset_identity != expected_identity:
            raise _error(AssetDiagnosticCode.INVALID_IDENTITY,
                         "Asset identity does not match the injected deterministic identity strategy.",
                         tenant_id, asset.asset_identity)

        if isinstance(asset, ExtractedImageAsset):
            self._validate_extraction_provenance(tenant_id, asset.source_reference,
                                                 asset.extraction_provenance)
            output = self._extractions.get(asset.source_reference)
            if output is None:
                raise _error(AssetDiagnosticCode.EXTRACTION_NOT_REGISTERED,
                             "Image asset requires its exact PDF extraction sidecar.", tenant_id,
                             asset.asset_identity)
            image_matches = [image for image in output.images
                             if image.image_id == f"{asset.page_id}-image-{asset.occurrence_index}"
                             and image.page_id == asset.page_id and image.page_index == asset.page_index
                             and image.page_number == asset.page_number]
            if len(image_matches) != 1 or image_matches[0].encoded_bytes != asset.content_bytes:
                raise _error(AssetDiagnosticCode.STALE_LOCATOR,
                             "Image bytes or occurrence do not match the exact extraction sidecar.", tenant_id,
                             asset.asset_identity)
            if asset.locator is not None and (
                    image_matches[0].bounding_box != asset.locator.bounding_box
                    or asset.locator.coordinate_system != image_matches[0].coordinate_system):
                raise _error(AssetDiagnosticCode.INVALID_LOCATOR,
                             "Image locator geometry does not match the exact extracted occurrence.", tenant_id,
                             asset.asset_identity)
            if asset.locator is None:
                if (asset.mapping_status is not MappingStatus.UNAVAILABLE
                        or not _nonempty(asset.mapping_limitation)):
                    raise _error(AssetDiagnosticCode.INVALID_LOCATOR,
                                 "Image without geometry must explicitly state its unavailable mapping.",
                                 tenant_id, asset.asset_identity)
            else:
                self.validate_locator(tenant_id=tenant_id, locator=asset.locator)
                if (asset.locator.source_reference != asset.source_reference
                        or asset.locator.page_id != asset.page_id
                        or asset.locator.page_index != asset.page_index
                        or asset.locator.page_number != asset.page_number
                        or asset.mapping_status is not MappingStatus.PRESERVED
                        or asset.mapping_limitation is not None):
                    raise _error(AssetDiagnosticCode.INVALID_LOCATOR,
                                 "Image locator and occurrence metadata disagree.", tenant_id,
                                 asset.asset_identity)
            self._validate_parent_links(tenant_id, asset.parent_assets, candidate)
            return

        if isinstance(asset, PageRegionAsset):
            self._validate_extraction_provenance(tenant_id, asset.source_reference,
                                                 asset.extraction_provenance)
            self.validate_locator(tenant_id=tenant_id, locator=asset.locator)
            if asset.locator.source_reference != asset.source_reference:
                raise _error(AssetDiagnosticCode.INVALID_LOCATOR,
                             "Page-region locator must bind to the asset's exact source revision.", tenant_id,
                             asset.asset_identity)
            if any(link.source_reference != asset.source_reference for link in asset.parent_assets):
                raise _error(AssetDiagnosticCode.EXTRACTION_MISMATCH,
                             "Page-region parent assets must come from the same exact source revision.",
                             tenant_id, asset.asset_identity)
            _validate_preprocessing(asset.preprocessing_provenance)
            expected_inputs = tuple(linked.content_digest
                                    for linked in self._parent_records(asset.parent_assets, candidate))
            if not expected_inputs:
                expected_inputs = (asset.source_reference.extraction_identity.input_digest,)
            if (asset.preprocessing_provenance.input_content_digests != expected_inputs
                    or asset.preprocessing_provenance.output_content_digest != asset.content_digest):
                raise _error(AssetDiagnosticCode.INVALID_PROVENANCE,
                             "Preprocessing provenance digests do not match exact page-region inputs and output.",
                             tenant_id, asset.asset_identity)
            self._validate_parent_links(tenant_id, asset.parent_assets, candidate)
            return

        self._validate_artifact(tenant_id, asset, candidate)

    def _validate_extraction_provenance(self, tenant_id, reference, provenance) -> None:
        _validate_extraction_provenance_shape(provenance)
        identity = reference.extraction_identity
        if (provenance.extractor_name != identity.extractor_id
                or provenance.extractor_version != identity.extractor_version
                or provenance.input_content_digest != identity.input_digest
                or provenance.extraction_output_digest != identity.output_digest):
            raise _error(AssetDiagnosticCode.INVALID_PROVENANCE,
                         "Extraction provenance does not match the exact extraction identity.", tenant_id)

    def _validate_parent_links(self, tenant_id, parent_links, candidate) -> None:
        for link in parent_links:
            if link.source_reference.tenant_id != tenant_id:
                raise _error(AssetDiagnosticCode.CROSS_TENANT,
                             "Parent asset belongs to another tenant.", tenant_id, link.asset_identity)
            parent = candidate.get((tenant_id, link.asset_identity))
            if parent is None:
                raise _error(AssetDiagnosticCode.MISSING_PARENT,
                             "Exact parent asset identity is not registered.", tenant_id, link.asset_identity)
            if link.source_reference not in _asset_source_references(parent):
                raise _error(AssetDiagnosticCode.EXTRACTION_MISMATCH,
                             "Parent asset reference does not match its stored exact source provenance.",
                             tenant_id, link.asset_identity)

    @staticmethod
    def _parent_records(parent_links, candidate):
        records = []
        for link in parent_links:
            value = candidate.get((link.source_reference.tenant_id, link.asset_identity))
            if value is not None:
                records.append(value)
        return tuple(records)

    def _validate_artifact(self, tenant_id, asset, candidate) -> None:
        if not asset.parent_assets:
            raise _error(AssetDiagnosticCode.MISSING_PARENT,
                         "Derived artifact requires explicit parent asset references.", tenant_id,
                         asset.asset_identity)
        self._validate_parent_links(tenant_id, asset.parent_assets, candidate)
        parent_records = self._parent_records(asset.parent_assets, candidate)
        if len(parent_records) != len(asset.parent_assets):
            raise _error(AssetDiagnosticCode.MISSING_PARENT,
                         "Derived artifact parent set is incomplete.", tenant_id, asset.asset_identity)
        expected_inputs = tuple(parent.content_digest for parent in parent_records)
        provenance = asset.provenance
        _validate_artifact_provenance(provenance, asset.origin)
        if (provenance.input_content_digests != expected_inputs
                or provenance.output_content_digest != asset.content_digest):
            raise _error(AssetDiagnosticCode.INVALID_PROVENANCE,
                         "Artifact provenance digests do not match its exact parents and output.", tenant_id,
                         asset.asset_identity)
        expected_refs = tuple(dict.fromkeys(link.source_reference for link in asset.parent_assets))
        if any(locator.source_reference not in expected_refs for locator in asset.locators):
            raise _error(AssetDiagnosticCode.INVALID_LOCATOR,
                         "Artifact locator must reference one of its exact parent source revisions.", tenant_id,
                         asset.asset_identity)
        parent_locators = {locator for parent in parent_records for locator in _asset_locators(parent)}
        if asset.locators:
            if (asset.mapping_status is not MappingStatus.PRESERVED
                    or asset.mapping_limitation is not None
                    or any(locator not in parent_locators for locator in asset.locators)):
                raise _error(AssetDiagnosticCode.INVALID_LOCATOR,
                             "Preserved artifact locators must exactly reuse verified parent locators.",
                             tenant_id, asset.asset_identity)
        elif (asset.mapping_status is not MappingStatus.UNAVAILABLE
              or not _nonempty(asset.mapping_limitation)):
            raise _error(AssetDiagnosticCode.INVALID_LOCATOR,
                         "Artifact without a source locator must state that mapping is unavailable.",
                         tenant_id, asset.asset_identity)
        for locator in asset.locators:
            self.validate_locator(tenant_id=tenant_id, locator=locator)


def _validate_asset_shape(asset, tenant_id):
    if type(asset) not in (ExtractedImageAsset, PageRegionAsset, DerivedMultimodalArtifact):
        raise _error(AssetDiagnosticCode.MALFORMED_ASSET,
                     "Unsupported or malformed multimodal asset type.", tenant_id)
    if (type(asset.asset_identity) is not AssetIdentity or not _nonempty(asset.asset_identity.value)
            or not isinstance(asset.content_bytes, bytes) or not asset.content_bytes
            or type(asset.asset_kind) is not AssetKind):
        raise _error(AssetDiagnosticCode.MALFORMED_ASSET,
                     "Asset identity, immutable bytes, or asset kind is malformed.", tenant_id,
                     asset.asset_identity if type(asset.asset_identity) is AssetIdentity else None)
    if isinstance(asset, ExtractedImageAsset):
        if (asset.asset_kind is not AssetKind.EXTRACTED_IMAGE
                or not _nonempty(asset.page_id) or type(asset.page_index) is not int or asset.page_index < 0
                or type(asset.page_number) is not int or asset.page_number < 1
                or type(asset.occurrence_index) is not int or asset.occurrence_index < 0
                or type(asset.parent_assets) is not tuple or asset.parent_assets):
            raise _error(AssetDiagnosticCode.MALFORMED_ASSET,
                         "Extracted image occurrence metadata is malformed.", tenant_id, asset.asset_identity)
        if type(asset.mapping_status) is not MappingStatus:
            raise _error(AssetDiagnosticCode.INVALID_LOCATOR,
                         "Image locator mapping status is malformed.", tenant_id, asset.asset_identity)
        if type(asset.extraction_provenance) is not ExtractionProvenance:
            raise _error(AssetDiagnosticCode.INVALID_PROVENANCE,
                         "Image extraction provenance is missing.", tenant_id, asset.asset_identity)
        if asset.locator is not None:
            _validate_locator_shape(asset.locator)
    elif isinstance(asset, PageRegionAsset):
        if (asset.asset_kind is not AssetKind.PAGE_REGION or type(asset.parent_assets) is not tuple
                or type(asset.extraction_provenance) is not ExtractionProvenance
                or type(asset.preprocessing_provenance) is not PreprocessingProvenance):
            raise _error(AssetDiagnosticCode.MALFORMED_ASSET,
                         "Page-region asset shape is malformed.", tenant_id, asset.asset_identity)
        _validate_locator_shape(asset.locator)
    else:
        if (asset.asset_kind is not AssetKind.DERIVED_ARTIFACT
                or type(asset.artifact_type) is not MultimodalArtifactType
                or type(asset.origin) is not ArtifactOrigin
                or type(asset.parent_assets) is not tuple or not asset.parent_assets
                or type(asset.locators) is not tuple
                or type(asset.mapping_status) is not MappingStatus
                or not isinstance(asset.content_media_type, str) or not asset.content_media_type.strip()
                or type(asset.provenance) is not ArtifactProvenance):
            raise _error(AssetDiagnosticCode.MALFORMED_ASSET,
                         "Derived multimodal artifact shape is malformed.", tenant_id, asset.asset_identity)
        if ((asset.artifact_type is MultimodalArtifactType.OTHER
             and not _nonempty(asset.artifact_type_label))
                or (asset.artifact_type is not MultimodalArtifactType.OTHER
                    and asset.artifact_type_label is not None)):
            raise _error(AssetDiagnosticCode.MALFORMED_ASSET,
                         "Other artifact outputs require an explicit type label; built-in types do not.",
                         tenant_id, asset.asset_identity)
        for locator in asset.locators:
            _validate_locator_shape(locator)
    if any(type(link) is not AssetParentReference
           or type(link.asset_identity) is not AssetIdentity
           or not _nonempty(link.asset_identity.value)
           or type(link.source_reference) is not SourceRevisionReference
           for link in asset.parent_assets):
        raise _error(AssetDiagnosticCode.MALFORMED_ASSET,
                     "Asset parent references are malformed.", tenant_id, asset.asset_identity)
    reference = (asset.source_reference if not isinstance(asset, DerivedMultimodalArtifact)
                 else None)
    if reference is not None:
        _validate_source_reference(reference)
        if reference.tenant_id != tenant_id:
            raise _error(AssetDiagnosticCode.CROSS_TENANT,
                         "Asset tenant does not match the repository tenant.", tenant_id,
                         asset.asset_identity)


def _validate_source_reference(reference):
    if (type(reference) is not SourceRevisionReference or not _nonempty(reference.tenant_id)
            or type(reference.source_identity) is not SourceIdentity
            or not _nonempty(reference.source_identity.value)
            or type(reference.revision_identity) is not RevisionIdentity
            or not _nonempty(reference.revision_identity.value)
            or type(reference.extraction_identity) is not ExtractionIdentity
            or not all(_nonempty(value) for value in (
                reference.extraction_identity.extractor_id,
                reference.extraction_identity.extractor_version,
                reference.extraction_identity.input_digest,
                reference.extraction_identity.output_digest))):
        raise _error(AssetDiagnosticCode.MALFORMED_ASSET,
                     "Exact source revision reference is malformed.",
                     reference.tenant_id if type(reference) is SourceRevisionReference else None)


def _validate_locator_shape(locator):
    if type(locator) is not MultimodalLocator:
        raise _error(AssetDiagnosticCode.INVALID_LOCATOR, "A typed multimodal locator is required.")
    _validate_source_reference(locator.source_reference)
    if (not _nonempty(locator.page_id) or type(locator.page_index) is not int or locator.page_index < 0
            or type(locator.page_number) is not int or locator.page_number < 1
            or locator.coordinate_system != PDF_COORDINATE_SYSTEM
            or type(locator.rotation) is not int or locator.rotation not in (0, 90, 180, 270)
            or not _positive_finite(locator.page_width) or not _positive_finite(locator.page_height)
            or type(locator.bounding_box) is not tuple or len(locator.bounding_box) != 4
            or not all(_finite(value) for value in locator.bounding_box)):
        raise _error(AssetDiagnosticCode.INVALID_LOCATOR,
                     "Multimodal locator page, coordinate system, dimensions, or box is malformed.",
                     locator.source_reference.tenant_id)
    x0, y0, x1, y1 = locator.bounding_box
    if x0 < 0 or y0 < 0 or x1 <= x0 or y1 <= y0:
        raise _error(AssetDiagnosticCode.INVALID_LOCATOR,
                     "Multimodal locator bounding box must be non-empty and non-negative.",
                     locator.source_reference.tenant_id)


def _validate_extraction_provenance_shape(value):
    if (type(value) is not ExtractionProvenance or not _nonempty(value.extractor_name)
            or not _nonempty(value.extractor_version) or not _valid_timestamp(value.processing_timestamp)
            or not _valid_digest_shape(value.input_content_digest)
            or not _valid_digest_shape(value.extraction_output_digest)
            or type(value.diagnostics) is not tuple
            or any(type(item) is not AssetProcessingDiagnostic for item in value.diagnostics)):
        raise _error(AssetDiagnosticCode.INVALID_PROVENANCE,
                     "Extraction provenance is missing, malformed, or lacks exact digests/timestamp.")


def _validate_preprocessing(value):
    if (type(value) is not PreprocessingProvenance or not _nonempty(value.preprocessor_name)
            or not _nonempty(value.preprocessor_version) or not _valid_digest_shape(value.configuration_digest)
            or not _valid_timestamp(value.processing_timestamp)
            or type(value.input_content_digests) is not tuple or not value.input_content_digests
            or any(not _valid_digest_shape(item) for item in value.input_content_digests)
            or not _valid_digest_shape(value.output_content_digest)
            or type(value.diagnostics) is not tuple
            or any(type(item) is not AssetProcessingDiagnostic for item in value.diagnostics)):
        raise _error(AssetDiagnosticCode.INVALID_PROVENANCE,
                     "Preprocessing provenance is missing, malformed, or lacks exact digests/timestamp.")


def _validate_artifact_provenance(value, origin):
    if (type(value) is not ArtifactProvenance or not _nonempty(value.processor_name)
            or not _nonempty(value.processor_version) or not _valid_timestamp(value.processing_timestamp)
            or type(value.input_content_digests) is not tuple or not value.input_content_digests
            or any(not _valid_digest_shape(item) for item in value.input_content_digests)
            or not _valid_digest_shape(value.output_content_digest)
            or type(value.diagnostics) is not tuple
            or any(type(item) is not AssetProcessingDiagnostic for item in value.diagnostics)
            or type(value.uncertainty) is not tuple
            or any(type(item) is not tuple or len(item) != 2
                   or not all(isinstance(part, str) and part for part in item)
                   for item in value.uncertainty)):
        raise _error(AssetDiagnosticCode.INVALID_PROVENANCE,
                     "Derived artifact provenance is missing, malformed, or lacks uncertainty metadata.")
    if origin is ArtifactOrigin.MODEL_INTERPRETATION:
        if (not _nonempty(value.model_name) or not _nonempty(value.model_version)
                or not _nonempty(value.prompt_template_version)):
            raise _error(AssetDiagnosticCode.INVALID_PROVENANCE,
                         "Model interpretations require exact model and prompt/template versions.")
    elif value.model_name is not None or value.model_version is not None:
        raise _error(AssetDiagnosticCode.INVALID_PROVENANCE,
                     "Non-model artifact origins cannot claim model provenance.")
    if (value.preprocessing_name is None) != (value.preprocessing_version is None):
        raise _error(AssetDiagnosticCode.INVALID_PROVENANCE,
                     "Preprocessing name and version must be supplied together.")
    if value.configuration_digest is not None and not _valid_digest_shape(value.configuration_digest):
        raise _error(AssetDiagnosticCode.INVALID_PROVENANCE,
                     "Optional configuration digest is malformed.")


def _check_asset_cycles(tenant_id, candidate):
    active: set[AssetIdentity] = set()
    visited: set[AssetIdentity] = set()

    def visit(identity):
        if identity in active:
            raise _error(AssetDiagnosticCode.CYCLE,
                         "Cycle detected in multimodal asset lineage.", tenant_id, identity)
        if identity in visited:
            return
        item = candidate.get((tenant_id, identity))
        if item is None:
            return
        active.add(identity)
        for parent in sorted(item.parent_assets, key=lambda link: link.asset_identity.value):
            if (tenant_id, parent.asset_identity) in candidate:
                visit(parent.asset_identity)
        active.remove(identity)
        visited.add(identity)

    for owner, identity in sorted(candidate, key=lambda key: (key[0], key[1].value)):
        if owner == tenant_id:
            visit(identity)


def _asset_source_references(asset):
    if isinstance(asset, DerivedMultimodalArtifact):
        return tuple(dict.fromkeys(link.source_reference for link in asset.parent_assets))
    return (asset.source_reference,)


def _asset_locators(asset):
    if isinstance(asset, ExtractedImageAsset):
        return (asset.locator,) if asset.locator is not None else ()
    if isinstance(asset, PageRegionAsset):
        return (asset.locator,)
    return asset.locators


def _identity_document(asset):
    common = {
        "schema": "multimodal-asset-identity-v1",
        "asset_kind": asset.asset_kind.value,
        "content_digest": asset.content_digest,
    }
    if isinstance(asset, ExtractedImageAsset):
        common.update({
            "source_reference": _source_document(asset.source_reference),
            "page_id": asset.page_id,
            "page_index": asset.page_index,
            "page_number": asset.page_number,
            "occurrence_index": asset.occurrence_index,
            "locator": _locator_document(asset.locator) if asset.locator else None,
        })
    elif isinstance(asset, PageRegionAsset):
        common.update({
            "source_reference": _source_document(asset.source_reference),
            "locator": _locator_document(asset.locator),
            "parent_assets": [_parent_document(parent) for parent in asset.parent_assets],
            "preprocessor_name": asset.preprocessing_provenance.preprocessor_name,
            "preprocessor_version": asset.preprocessing_provenance.preprocessor_version,
            "configuration_digest": asset.preprocessing_provenance.configuration_digest,
        })
    else:
        common.update({
            "artifact_type": asset.artifact_type.value,
            "artifact_type_label": asset.artifact_type_label,
            "origin": asset.origin.value,
            "mapping_status": asset.mapping_status.value,
            "mapping_limitation": asset.mapping_limitation,
            "parent_assets": [_parent_document(parent) for parent in asset.parent_assets],
            "locators": [_locator_document(locator) for locator in asset.locators],
            "content_media_type": asset.content_media_type,
            "processor_name": asset.provenance.processor_name,
            "processor_version": asset.provenance.processor_version,
            "model_name": asset.provenance.model_name,
            "model_version": asset.provenance.model_version,
            "prompt_template_version": asset.provenance.prompt_template_version,
            "preprocessing_name": asset.provenance.preprocessing_name,
            "preprocessing_version": asset.provenance.preprocessing_version,
            "configuration_digest": asset.provenance.configuration_digest,
        })
    return common


def serialize_multimodal_asset(asset: MultimodalAsset) -> bytes:
    """Deterministic provisional JSON serialization; not a shared wire format."""
    if type(asset) not in (ExtractedImageAsset, PageRegionAsset, DerivedMultimodalArtifact):
        raise _error(AssetDiagnosticCode.MALFORMED_ASSET,
                     "Unsupported or malformed multimodal asset type.")
    if isinstance(asset, DerivedMultimodalArtifact):
        tenant = (asset.parent_assets[0].source_reference.tenant_id
                  if asset.parent_assets and type(asset.parent_assets[0]) is AssetParentReference
                  and type(asset.parent_assets[0].source_reference) is SourceRevisionReference else "")
    else:
        tenant = (asset.source_reference.tenant_id
                  if type(asset.source_reference) is SourceRevisionReference else "")
    _validate_asset_shape(asset, tenant)
    return _canonical(_asset_document(asset))


def _asset_document(asset):
    document = _identity_document(asset)
    document["asset_identity"] = asset.asset_identity.value
    document["content_bytes_base64"] = base64.b64encode(asset.content_bytes).decode("ascii")
    if isinstance(asset, ExtractedImageAsset):
        document.update({
            "extraction_provenance": _extraction_provenance_document(asset.extraction_provenance),
            "mapping_status": asset.mapping_status.value,
            "mapping_limitation": asset.mapping_limitation,
            "parent_assets": [_parent_document(parent) for parent in asset.parent_assets],
        })
    elif isinstance(asset, PageRegionAsset):
        document.update({
            "extraction_provenance": _extraction_provenance_document(asset.extraction_provenance),
            "preprocessing_provenance": _preprocessing_document(asset.preprocessing_provenance),
        })
    else:
        document["provenance"] = _artifact_provenance_document(asset.provenance)
    return document


def _source_document(reference):
    identity = reference.extraction_identity
    return {
        "tenant_id": reference.tenant_id,
        "source_identity": reference.source_identity.value,
        "revision_identity": reference.revision_identity.value,
        "extraction_identity": {
            "extractor_id": identity.extractor_id,
            "extractor_version": identity.extractor_version,
            "input_digest": identity.input_digest,
            "output_digest": identity.output_digest,
        },
    }


def _locator_document(locator):
    return {
        "source_reference": _source_document(locator.source_reference),
        "page_id": locator.page_id,
        "page_index": locator.page_index,
        "page_number": locator.page_number,
        "bounding_box": list(locator.bounding_box),
        "coordinate_system": locator.coordinate_system,
        "page_width": locator.page_width,
        "page_height": locator.page_height,
        "rotation": locator.rotation,
    }


def _parent_document(parent):
    return {"asset_identity": parent.asset_identity.value,
            "source_reference": _source_document(parent.source_reference)}


def _extraction_provenance_document(value):
    return {
        "extractor_name": value.extractor_name,
        "extractor_version": value.extractor_version,
        "processing_timestamp": value.processing_timestamp,
        "input_content_digest": value.input_content_digest,
        "extraction_output_digest": value.extraction_output_digest,
        "diagnostics": [_diagnostic_document(item) for item in value.diagnostics],
    }


def _preprocessing_document(value):
    return {
        "preprocessor_name": value.preprocessor_name,
        "preprocessor_version": value.preprocessor_version,
        "configuration_digest": value.configuration_digest,
        "processing_timestamp": value.processing_timestamp,
        "input_content_digests": list(value.input_content_digests),
        "output_content_digest": value.output_content_digest,
        "diagnostics": [_diagnostic_document(item) for item in value.diagnostics],
    }


def _artifact_provenance_document(value):
    return {
        "processor_name": value.processor_name,
        "processor_version": value.processor_version,
        "processing_timestamp": value.processing_timestamp,
        "input_content_digests": list(value.input_content_digests),
        "output_content_digest": value.output_content_digest,
        "model_name": value.model_name,
        "model_version": value.model_version,
        "prompt_template_version": value.prompt_template_version,
        "preprocessing_name": value.preprocessing_name,
        "preprocessing_version": value.preprocessing_version,
        "configuration_digest": value.configuration_digest,
        "diagnostics": [_diagnostic_document(item) for item in value.diagnostics],
        "uncertainty": [[key, value] for key, value in value.uncertainty],
    }


def _diagnostic_document(value):
    return {"code": value.code, "message": value.message, "severity": value.severity.value}


def _canonical(value) -> bytes:
    try:
        return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                          separators=(",", ":")).encode("utf-8", errors="strict")
    except (TypeError, ValueError, UnicodeEncodeError) as error:
        raise _error(AssetDiagnosticCode.MALFORMED_ASSET,
                     "Asset fields cannot be encoded by the provisional JSON serializer.") from error


def _replace_identity(asset, identity):
    if isinstance(asset, ExtractedImageAsset):
        return ExtractedImageAsset(identity, asset.source_reference, asset.page_id, asset.page_index,
            asset.page_number, asset.occurrence_index, asset.content_bytes, asset.content_digest,
            asset.extraction_provenance, asset.locator, asset.mapping_status,
            asset.mapping_limitation, asset.parent_assets)
    if isinstance(asset, PageRegionAsset):
        return PageRegionAsset(identity, asset.source_reference, asset.locator, asset.content_bytes,
            asset.content_digest, asset.extraction_provenance, asset.preprocessing_provenance,
            asset.parent_assets)
    return DerivedMultimodalArtifact(identity, asset.artifact_type, asset.origin,
        asset.parent_assets, asset.locators, asset.content_bytes, asset.content_media_type,
        asset.content_digest, asset.provenance, asset.artifact_type_label,
        asset.mapping_status, asset.mapping_limitation)


def _valid_timestamp(value):
    if not isinstance(value, str) or not value:
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None and parsed.utcoffset() is not None


def _valid_digest_shape(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _positive_finite(value):
    return _finite(value) and value > 0


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def _nonempty(value):
    return isinstance(value, str) and bool(value) and value.strip() == value


def _error(code, message, tenant=None, asset=None):
    return MultimodalAssetError(AssetDiagnostic(code, message, AssetDiagnosticSeverity.ERROR,
        tenant if isinstance(tenant, str) else None,
        asset.value if type(asset) is AssetIdentity else None))

