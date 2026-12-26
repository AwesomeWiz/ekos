"""Replaceable OCR contracts and a conservative engine availability probe.

OCR remains a separate derivative from native PDF text. This module performs no
recognition unless a caller supplies a qualified engine implementation.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from math import isfinite
from typing import Protocol

from .multimodal_assets import (
    AssetIdentity, MultimodalLocator, SourceRevisionReference,
    AssetParentReference, ArtifactOrigin, ArtifactProvenance,
    MultimodalArtifactType, MultimodalAssetFactory, MultimodalAssetRepository,
    AssetProcessingDiagnostic,
)
from .lineage import MappingStatus
from .pdf_extract import PDF_COORDINATE_SYSTEM


@dataclass(frozen=True, slots=True)
class OCRRequest:
    source_reference: SourceRevisionReference
    parent_extraction_identity: object
    asset_identity: AssetIdentity
    input_content_digest: str
    content_bytes: bytes
    locator: MultimodalLocator
    tenant_id: str | None = None
    preprocessing_version: str = "identity-v1"


@dataclass(frozen=True, slots=True)
class OCRDiagnostic:
    code: str
    message: str
    severity: str = "warning"


@dataclass(frozen=True, slots=True)
class OCRTextBlock:
    text: str
    bounding_box: tuple[float, float, float, float]
    confidence: float | None = None


@dataclass(frozen=True, slots=True)
class OCRWord(OCRTextBlock):
    pass


@dataclass(frozen=True, slots=True)
class OCRLine(OCRTextBlock):
    words: tuple[OCRWord, ...] = ()


@dataclass(frozen=True, slots=True)
class OCRLimits:
    max_input_bytes: int = 20_000_000
    max_dimension: int = 12000
    max_output_chars: int = 200_000
    max_blocks: int = 10000
    max_words: int = 50000


class OCRExecutionError(ValueError):
    """Text-free failure boundary; engine exception details are intentionally hidden."""


@dataclass(frozen=True, slots=True)
class OCRPageResult:
    request: OCRRequest
    engine_name: str
    engine_version: str
    model_name: str | None
    model_version: str | None
    preprocessing_version: str
    blocks: tuple[OCRTextBlock, ...]
    lines: tuple[OCRLine, ...]
    diagnostics: tuple[OCRDiagnostic, ...] = ()


class OCREngine(Protocol):
    name: str
    version: str
    model_name: str | None
    model_version: str | None

    def recognize(self, request: OCRRequest) -> OCRPageResult: ...


def validate_result(result: OCRPageResult) -> None:
    """Reject malformed confidence and geometry; None means genuinely unknown."""
    if type(result) is not OCRPageResult:
        raise ValueError("invalid OCR result")
    if (not result.engine_name or not result.engine_version or not result.preprocessing_version
            or type(result.blocks) is not tuple or type(result.lines) is not tuple):
        raise ValueError("invalid OCR metadata")
    for block in (*result.blocks, *result.lines, *(word for line in result.lines for word in line.words)):
        if (not block.text or len(block.bounding_box) != 4
                or not all(type(n) in (int, float) and isfinite(n) for n in block.bounding_box)
                or block.bounding_box[2] < block.bounding_box[0]
                or block.bounding_box[3] < block.bounding_box[1]
                or (block.confidence is not None and
                    (type(block.confidence) not in (int, float) or not isfinite(block.confidence)
                     or not 0 <= block.confidence <= 1))):
            raise ValueError("invalid OCR geometry, text, or confidence")


class OCRAdapter:
    """Validate exact registered inputs, execute injected OCR, and register a derivative."""
    def __init__(self, *, repository: MultimodalAssetRepository,
                 engine: OCREngine, factory: MultimodalAssetFactory | None = None,
                 limits: OCRLimits | None = None):
        self.repository, self.engine = repository, engine
        self.factory, self.limits = factory or MultimodalAssetFactory(), limits or OCRLimits()

    def run(self, request: OCRRequest):
        try:
            tenant = request.tenant_id or request.source_reference.tenant_id
            if tenant != request.source_reference.tenant_id:
                raise ValueError()
            if len(request.content_bytes) > self.limits.max_input_bytes:
                raise ValueError()
            if sha256(request.content_bytes).hexdigest() != request.input_content_digest:
                raise ValueError()
            self.repository.validate_locator(tenant_id=tenant, locator=request.locator)
            if request.locator.source_reference != request.source_reference:
                raise ValueError()
            parent = self.repository.get(tenant_id=tenant, asset_identity=request.asset_identity)
            if (parent.source_reference != request.source_reference or parent.content_digest != request.input_content_digest
                    or parent.content_bytes != request.content_bytes):
                raise ValueError()
            if request.locator.page_width > self.limits.max_dimension or request.locator.page_height > self.limits.max_dimension:
                raise ValueError()
        except Exception:
            raise OCRExecutionError("OCR request denied.") from None
        try:
            result = self.engine.recognize(request)
            validate_result(result)
            if result.request != request or result.engine_name != self.engine.name or result.engine_version != self.engine.version:
                raise ValueError()
            blocks = result.blocks + result.lines
            words = tuple(word for line in result.lines for word in line.words)
            if (sum(len(item.text) for item in blocks) > self.limits.max_output_chars
                    or len(blocks) > self.limits.max_blocks or len(words) > self.limits.max_words):
                raise ValueError()
            mapped = tuple(_map_block(item, request.locator) for item in blocks)
            payload = json.dumps({"text": [item.text for item in blocks], "boxes": mapped,
                                  "confidence": [item.confidence for item in blocks],
                                  "lines": [{"text": line.text, "box": _map_block(line, request.locator),
                                             "confidence": line.confidence,
                                             "words": [{"text": word.text,
                                                        "box": _map_block(word, request.locator),
                                                        "confidence": word.confidence} for word in line.words]}
                                            for line in result.lines]},
                                 ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
            artifact = self.factory.derived_artifact(
                artifact_type=MultimodalArtifactType.OCR_TEXT, origin=ArtifactOrigin.OCR_TRANSCRIPTION,
                parent_assets=(AssetParentReference(request.asset_identity, request.source_reference),),
                locators=(request.locator,), content_bytes=payload, content_media_type="application/json",
                provenance=ArtifactProvenance("ocr-adapter", "1", "1970-01-01T00:00:00+00:00",
                    (request.input_content_digest,), sha256(payload).hexdigest(),
                    preprocessing_name="ocr-input", preprocessing_version=result.preprocessing_version,
                    diagnostics=tuple(AssetProcessingDiagnostic(d.code, d.message) for d in result.diagnostics),
                    uncertainty=(("confidence", "absent where engine supplied no score"),
                                 ("engine", result.engine_name), ("engine_version", result.engine_version),
                                 ("model", result.model_name or "not applicable"),
                                 ("model_version", result.model_version or "not applicable"))),
                mapping_status=MappingStatus.PRESERVED)
            return self.repository.put(tenant_id=tenant, asset=artifact)
        except Exception:
            raise OCRExecutionError("OCR execution failed.") from None


def _map_block(block: OCRTextBlock, locator: MultimodalLocator):
    if locator.coordinate_system != PDF_COORDINATE_SYSTEM:
        raise ValueError("unsupported OCR coordinate mapping")
    x0, y0, x1, y1 = block.bounding_box
    if locator.rotation not in (0, 90, 180, 270):
        raise ValueError("unsupported page rotation")
    # OCR boxes are normalized to the page-region image [0,1]. Map affine region coordinates.
    left, top, right, bottom = locator.bounding_box
    return (left + x0 * (right-left), top + y0 * (bottom-top),
            left + x1 * (right-left), top + y1 * (bottom-top))


def qualify_available_engines() -> tuple[tuple[str, str], ...]:
    """Report callable binaries without installing or fetching anything."""
    import shutil
    found = []
    executable = shutil.which("tesseract")
    if executable:
        found.append(("tesseract", executable))
    try:
        import paddleocr  # noqa: F401
        found.append(("paddleocr", "python package present; models unverified"))
    except ImportError:
        pass
    return tuple(found)
