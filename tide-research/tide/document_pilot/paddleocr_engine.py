"""Optional PaddleOCR 3.x engine for the document pilot.

The backend is imported only when this engine is constructed without an injected
backend. Input is encoded image bytes; output polygons are axis-aligned to their
bounding rectangles and normalized to image width/height for OCRAdapter.

Provisioning vs. offline execution:
- ``model_loading_policy="explicit_local_paths"`` enforces explicit local model
  directories, a mandatory SHA-256 manifest and approved artifact for every enabled
  model, an exact file inventory, and loading only from a locked private copy.
- It does **not** guarantee air-gapped or offline execution by itself.
  ``PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK`` only bypasses PaddleX's startup
  host-connectivity probe; it does not disable model downloads or block network
  access. Guaranteed offline execution must be enforced outside this adapter
  (for example via Windows Firewall outbound rules, restricted execution
  accounts, or container/network isolation).

Model identity and image sizing (verified against paddleocr/paddlex 3.8.0):
- PaddleX compares the requested model name with ``Global.model_name`` in the
  model directory's ``inference.yml``. A directory given without a name is
  compared with the pipeline default (a PP-OCRv6 name), so the adapter always
  passes both.
- PaddleX prefers ``inference.json`` over ``inference.pdmodel`` when both exist, so
  only ``inference.json`` is supported and any other graph file is rejected.
- ``lang`` is ignored by PaddleOCR when model names or directories are given,
  so it is not passed. ``PaddleOCRConfig.language`` only labels evaluations.
- Detector sizing is always passed explicitly; see ``PaddleOCRConfig``.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
from importlib.util import find_spec
from math import isfinite
import os
from pathlib import Path
import sys
from typing import Any

from .model_staging import ModelStagingError, is_link, staged_models, verify_directory
from .ocr import OCRLine, OCRPageResult, OCRRequest, OCRTextBlock

LOCAL_MODEL_POLICY = "explicit_local_paths"
_CONFIG_FILE = "inference.yml"
RUNTIME_FILES = ("inference.json", "inference.pdiparams", _CONFIG_FILE)
# Repository files that may accompany a model. They must be listed and hashed like
# any other file, but PaddleX does not need them, so they are never staged.
METADATA_FILES = (".gitattributes", "README.md", "config.json")
_DET_LIMIT_TYPES = ("min", "max")
# PaddleX OCR pipeline `max_side_limit`; PaddleOCR exposes no argument for it.
PADDLEX_MAX_SIDE_LIMIT = 4000
_TRUTHY_ENV_VALUES = ("1", "true", "yes")
_HEX_DIGITS = frozenset("0123456789abcdef")

# Role -> approved PaddleX model name -> {artifact fingerprint: model version}.
# A name alone approves nothing: each real artifact needs a reviewed fingerprint
# (see model_fingerprint). None has been approved yet, so every model is refused.
# Approval procedure: docs/m1-9-5d1-model-integrity-hardening.md, section 5.
APPROVED_MODELS: dict[str, dict[str, dict[str, str]]] = {
    "detection": {
        "PP-OCRv5_mobile_det": {},
        "PP-OCRv5_server_det": {},
        "PP-OCRv6_medium_det": {},
        "PP-OCRv6_small_det": {},
        "PP-OCRv6_tiny_det": {},
    },
    "recognition": {
        "PP-OCRv5_mobile_rec": {},
        "PP-OCRv5_server_rec": {},
        "arabic_PP-OCRv5_mobile_rec": {},
        "cyrillic_PP-OCRv5_mobile_rec": {},
        "devanagari_PP-OCRv5_mobile_rec": {},
        "el_PP-OCRv5_mobile_rec": {},
        "en_PP-OCRv5_mobile_rec": {},
        "eslav_PP-OCRv5_mobile_rec": {},
        "korean_PP-OCRv5_mobile_rec": {},
        "latin_PP-OCRv5_mobile_rec": {},
        "ta_PP-OCRv5_mobile_rec": {},
        "te_PP-OCRv5_mobile_rec": {},
        "th_PP-OCRv5_mobile_rec": {},
        "PP-OCRv6_medium_rec": {},
        "PP-OCRv6_small_rec": {},
        "PP-OCRv6_tiny_rec": {},
    },
    "textline_orientation": {
        "PP-LCNet_x0_25_textline_ori": {},
        "PP-LCNet_x1_0_textline_ori": {},
    },
}


class PaddleOCREngineError(ValueError):
    """Text-free initialization or inference failure."""


def _is_sha256_hex(value: object) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(ch in _HEX_DIGITS for ch in value)


def _validate_model_config_file(config_path: Path, *, role: str) -> str:
    """Validate PaddleX inference YAML for a role and return its declared model name.

    This does not prove weight-to-graph compatibility or runtime executability.
    """
    try:
        raw_text = config_path.read_text(encoding="utf-8")
    except Exception:
        raise ValueError("local PaddleOCR model config is unreadable") from None
    if not raw_text.strip():
        raise ValueError("local PaddleOCR model config is empty")
    try:
        import yaml  # optional dependency (required by paddleocr itself)
    except ImportError:
        raise ValueError("PyYAML is required to identify local PaddleOCR models") from None
    try:
        data = yaml.safe_load(raw_text)
    except Exception:
        raise ValueError("local PaddleOCR model config is malformed") from None
    if not isinstance(data, dict):
        raise ValueError("local PaddleOCR model config is malformed")
    global_cfg = data.get("Global")
    model_name = global_cfg.get("model_name") if isinstance(global_cfg, dict) else None
    if not isinstance(model_name, str) or not model_name or model_name != model_name.strip():
        raise ValueError(f"local PaddleOCR {role} model config has no valid Global.model_name identity")
    preprocess = data.get("PreProcess")
    postprocess = data.get("PostProcess")
    if not isinstance(preprocess, dict) or not isinstance(postprocess, dict):
        raise ValueError("local PaddleOCR model config is incompatible")
    # Post-processors are those the PaddleX 3.8.0 predictor for each role can build.
    if role == "detection":
        compatible = postprocess.get("name") == "DBPostProcess"
    elif role == "recognition":
        char_dict = postprocess.get("character_dict")
        compatible = (postprocess.get("name") == "CTCLabelDecode"
                      and isinstance(char_dict, list) and bool(char_dict))
    elif role == "textline_orientation":
        topk = postprocess.get("Topk")
        labels = topk.get("label_list") if isinstance(topk, dict) else None
        # The OCR pipeline only accepts class 0 (0 degrees) or 1 (180 degrees).
        compatible = isinstance(topk, dict) and (
            labels is None or (isinstance(labels, list) and len(labels) == 2))
    else:
        raise ValueError("unknown PaddleOCR model role")
    if not compatible:
        raise ValueError(f"local PaddleOCR {role} model config is incompatible (model {model_name!r})")
    return model_name


def _absolute(value: str | Path) -> Path:
    """Absolute path without following a link in the final component."""
    path = Path(os.path.abspath(Path(value).expanduser()))
    return path.parent.resolve() / path.name


@dataclass(frozen=True, slots=True)
class LocalModelManifest:
    """Integrity manifest for one locally provisioned model.

    It must cover every file in the model directory. ``model_id`` is the exact
    PaddleX model name. The manifest is a claim by the caller: the model is trusted
    only if its fingerprint is also in ``APPROVED_MODELS``.
    """
    model_id: str
    model_version: str
    model_dir: Path
    required_files: tuple[str, ...]
    sha256_checksums: tuple[tuple[str, str], ...]

    def __post_init__(self):
        if not isinstance(self.model_id, str) or not self.model_id.strip():
            raise ValueError("invalid model manifest identifier")
        if not isinstance(self.model_version, str) or not self.model_version.strip():
            raise ValueError("invalid model manifest version")
        if not isinstance(self.model_dir, (str, Path)):
            raise ValueError("model manifest directory must be an explicit local path")
        if isinstance(self.model_dir, str):
            stripped = self.model_dir.strip()
            if not stripped or "://" in stripped:
                raise ValueError("model manifest directory must be an explicit local path")
        object.__setattr__(self, "model_dir", _absolute(self.model_dir))
        if type(self.required_files) is not tuple or not self.required_files:
            raise ValueError("model manifest required_files must be a non-empty tuple")
        seen_files: set[str] = set()
        for entry in self.required_files:
            if not isinstance(entry, str) or entry in seen_files:
                raise ValueError("invalid or duplicate model manifest file entry")
            if entry not in RUNTIME_FILES and entry not in METADATA_FILES:
                raise ValueError(f"unsupported model manifest file entry: {entry!r}")
            seen_files.add(entry)
        if not seen_files.issuperset(RUNTIME_FILES):
            raise ValueError(f"model manifest must list all of {', '.join(RUNTIME_FILES)}")
        if type(self.sha256_checksums) is not tuple or not self.sha256_checksums:
            raise ValueError("model manifest sha256_checksums must be a non-empty tuple")
        checksum_map: dict[str, str] = {}
        for item in self.sha256_checksums:
            if type(item) is not tuple or len(item) != 2:
                raise ValueError("invalid model manifest checksum entry")
            filename, digest = item
            if not isinstance(filename, str) or not _is_sha256_hex(digest):
                raise ValueError("invalid model manifest checksum entry")
            if filename in checksum_map:
                raise ValueError("duplicate model manifest checksum entry")
            checksum_map[filename] = digest
        if set(checksum_map) != seen_files:
            raise ValueError("model manifest checksums must match required_files exactly")


def model_fingerprint(manifest: LocalModelManifest) -> str:
    """SHA-256 over the names and digests of the three files PaddleX loads."""
    checksums = dict(manifest.sha256_checksums)
    return sha256("".join(f"{name}\0{checksums[name]}\n" for name in RUNTIME_FILES).encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class _LocalModel:
    """A source directory verified against its manifest and the approved artifacts."""
    directory: Path
    name: str
    version: str
    runtime_checksums: dict[str, str]


def _validate_model_directory(value: str | Path) -> Path:
    """Return an explicit local model directory as an absolute, non-link path."""
    if not isinstance(value, (str, Path)):
        raise ValueError("model directories must be explicit local paths")
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped or "://" in stripped:
            raise ValueError("model directories must be explicit local paths")
    path = _absolute(value)
    if not path.is_dir():
        raise ValueError("required local PaddleOCR model directory is missing")
    if is_link(os.lstat(path)):
        raise ValueError("model directory is a link or reparse point")
    return path


def _check_approved(manifest: LocalModelManifest, *, role: str) -> None:
    approved = APPROVED_MODELS[role].get(manifest.model_id)
    if approved is None:
        raise ValueError(f"{manifest.model_id!r} is not an approved {role} model name")
    fingerprint = model_fingerprint(manifest)
    if fingerprint not in approved:
        raise ValueError(f"{role} model {manifest.model_id!r} has no approved artifact "
                         f"with fingerprint {fingerprint}")
    if approved[fingerprint] != manifest.model_version:
        raise ValueError(f"{role} model manifest version does not match the approved artifact version")


def _check_config_identity(config_path: Path, name: str, *, role: str) -> None:
    declared = _validate_model_config_file(config_path, role=role)
    if declared != name:
        raise ValueError(f"{role} model identity mismatch: manifest model_id {name!r} "
                         f"but inference.yml declares {declared!r}")


def _load_local_model(value: str | Path, manifest: LocalModelManifest | None, *, role: str) -> _LocalModel:
    directory = _validate_model_directory(value)
    if manifest is None:
        raise ValueError(f"a {role} model manifest is required")
    if type(manifest) is not LocalModelManifest:
        raise ValueError("invalid model manifest")
    if manifest.model_dir != directory:
        raise ValueError("model manifest directory does not match configured model directory")
    _check_approved(manifest, role=role)
    checksums = dict(manifest.sha256_checksums)
    verify_directory(directory, checksums)
    _check_config_identity(directory / _CONFIG_FILE, manifest.model_id, role=role)
    return _LocalModel(directory, manifest.model_id, manifest.model_version,
                       {name: checksums[name] for name in RUNTIME_FILES})


def _load_enabled_models(config: PaddleOCRConfig) -> dict[str, _LocalModel]:
    """Validate every enabled model; keys are roles in a fixed order."""
    models = {
        "detection": _load_local_model(
            config.detection_model_dir, config.detection_model_manifest, role="detection"),
        "recognition": _load_local_model(
            config.recognition_model_dir, config.recognition_model_manifest, role="recognition"),
    }
    if config.use_textline_orientation:
        models["textline_orientation"] = _load_local_model(
            config.textline_orientation_model_dir, config.textline_orientation_model_manifest,
            role="textline_orientation")
    return models


def _describe_names(models: dict[str, _LocalModel]) -> str:
    return ";".join(f"{role}={model.name}" for role, model in models.items())


def _describe_versions(models: dict[str, _LocalModel]) -> str:
    return ";".join(f"{role}={model.version}" for role, model in models.items())


def _initialization_failure(error: Exception, models: dict[str, _LocalModel]) -> str:
    """Actionable diagnostic without echoing raw upstream messages or local paths."""
    text = str(error)
    if "Model name mismatch" in text:
        reason = "PaddleX rejected a model name that differs from its inference.yml"
    elif "No engine bindings registered" in text:
        reason = "the installed PaddleX does not support a configured model name"
    else:
        reason = "check that model files are valid for the installed PaddleOCR runtime"
    return f"PaddleOCR initialization failed ({type(error).__name__}): {reason} [{_describe_names(models)}]"


def _module_available(name: str) -> bool:
    if name in sys.modules:
        return sys.modules[name] is not None
    try:
        return find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _model_source_check_disabled() -> bool:
    """Return True if PaddleX's startup host-connectivity probe is bypassed.

    This environment variable does NOT disable model downloads or guarantee
    offline/air-gapped execution.
    """
    return os.environ.get("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "").strip().lower() in _TRUTHY_ENV_VALUES


@dataclass(frozen=True, slots=True)
class PaddleOCRConfig:
    """Explicit local PaddleOCR configuration.

    ``language`` labels evaluation fixtures; the recognition model determines what
    is actually recognized. Detector sizing: ``min`` upscales only when the short
    side is below ``text_det_limit_side_len``, ``max`` downscales only when the long
    side is above it. PaddleX then caps the long side at PADDLEX_MAX_SIDE_LIMIT and
    rounds both sides to multiples of 32. The defaults equal the PaddleX 3.8.0 OCR
    pipeline's and keep normal page images at native resolution up to that cap.

    Every enabled model needs a directory and a manifest for an approved artifact.
    """
    language: str = "en"
    device: str = "cpu"
    use_doc_orientation_classify: bool = False
    use_doc_unwarping: bool = False
    use_textline_orientation: bool = False
    text_det_limit_side_len: int = 64
    text_det_limit_type: str = "min"
    detection_model_dir: Path | None = None
    recognition_model_dir: Path | None = None
    textline_orientation_model_dir: Path | None = None
    detection_model_manifest: LocalModelManifest | None = None
    recognition_model_manifest: LocalModelManifest | None = None
    textline_orientation_model_manifest: LocalModelManifest | None = None
    model_loading_policy: str = LOCAL_MODEL_POLICY

    def __post_init__(self):
        if not isinstance(self.language, str) or not self.language.strip() or self.device not in ("cpu", "gpu"):
            raise ValueError("invalid PaddleOCR configuration")
        if (type(self.use_doc_orientation_classify) is not bool
                or type(self.use_doc_unwarping) is not bool
                or type(self.use_textline_orientation) is not bool):
            raise ValueError("PaddleOCR boolean options must be bool")
        if self.use_doc_orientation_classify or self.use_doc_unwarping:
            raise ValueError(
                "document orientation classification and unwarping are unsupported under explicit_local_paths"
            )
        if type(self.text_det_limit_side_len) is not int or self.text_det_limit_side_len <= 0:
            raise ValueError("invalid PaddleOCR image limit")
        if self.text_det_limit_side_len > PADDLEX_MAX_SIDE_LIMIT:
            raise ValueError(f"PaddleOCR image limit exceeds the PaddleX cap of {PADDLEX_MAX_SIDE_LIMIT}")
        if self.text_det_limit_type not in _DET_LIMIT_TYPES:
            raise ValueError("PaddleOCR image limit type must be 'min' or 'max'")
        if self.model_loading_policy != LOCAL_MODEL_POLICY:
            raise ValueError(
                "only explicit_local_paths model loading policy is supported "
                "(local paths alone do not imply air-gapped offline execution)"
            )
        if self.detection_model_dir is None or self.recognition_model_dir is None:
            raise ValueError("local detection and recognition model directories are required")
        if self.use_textline_orientation:
            if self.textline_orientation_model_dir is None:
                raise ValueError("local textline orientation model directory is required when enabled")
        else:
            if self.textline_orientation_model_dir is not None:
                raise ValueError("orientation model directory supplied while orientation is disabled")
            if self.textline_orientation_model_manifest is not None:
                raise ValueError("orientation model manifest supplied while orientation is disabled")
        for role, model in _load_enabled_models(self).items():
            object.__setattr__(self, f"{role}_model_dir", model.directory)


class PaddleOCREngine:
    """Adapter for the PaddleOCR 3.x `PaddleOCR.predict(input=ndarray)` API.

    Models are verified against mandatory manifests and approved artifacts, then
    loaded from a locked private copy that is deleted once loading finishes. This
    cannot by itself enforce air-gapped offline execution.
    ``model_name`` and ``model_version`` describe the validated local models, or
    stay unspecified when an injected backend may not use them.
    """
    name = "paddleocr"
    offline_execution_guaranteed = False

    def __init__(self, config: PaddleOCRConfig | None = None, *, backend: Any = None,
                 backend_version: str | None = None):
        if config is None:
            raise PaddleOCREngineError("local detection and recognition model directories are required")
        if not isinstance(config, PaddleOCRConfig):
            raise PaddleOCREngineError("invalid PaddleOCR configuration")
        self.config = config
        if backend is None:
            try:
                models = _load_enabled_models(self.config)
            except ValueError as error:
                raise PaddleOCREngineError(str(error)) from None
            if not _module_available("paddleocr") or not _module_available("paddle"):
                raise PaddleOCREngineError("PaddleOCR and PaddlePaddle are required.")
            if not _model_source_check_disabled():
                raise PaddleOCREngineError(
                    "PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK must be set to skip PaddleX startup "
                    "host-connectivity probes; this does not disable model downloads or guarantee "
                    "offline execution."
                )
            try:
                from paddleocr import PaddleOCR  # optional lazy import
                import paddle  # noqa: F401
                self.version = version("paddleocr")
                if not self.version.startswith("3."):
                    raise PaddleOCREngineError("PaddleOCR 3.x is required.")
                sources = {role: (model.directory, model.runtime_checksums) for role, model in models.items()}
                with staged_models(sources) as staged:
                    for role, model in models.items():
                        _check_config_identity(staged[role] / _CONFIG_FILE, model.name, role=role)
                    orientation = models.get("textline_orientation")
                    try:
                        backend = PaddleOCR(
                            device=self.config.device,
                            text_detection_model_name=models["detection"].name,
                            text_detection_model_dir=str(staged["detection"]),
                            text_recognition_model_name=models["recognition"].name,
                            text_recognition_model_dir=str(staged["recognition"]),
                            textline_orientation_model_name=(orientation.name if orientation else None),
                            textline_orientation_model_dir=(
                                str(staged["textline_orientation"]) if orientation else None),
                            use_doc_orientation_classify=False,
                            use_doc_unwarping=False,
                            use_textline_orientation=self.config.use_textline_orientation,
                            text_det_limit_side_len=self.config.text_det_limit_side_len,
                            text_det_limit_type=self.config.text_det_limit_type,
                        )
                    except ImportError:
                        raise
                    except Exception as error:
                        raise PaddleOCREngineError(_initialization_failure(error, models)) from None
                self.model_name = _describe_names(models)
                self.model_version = _describe_versions(models)
            except (ImportError, PackageNotFoundError):
                raise PaddleOCREngineError("PaddleOCR and PaddlePaddle are required.") from None
            except PaddleOCREngineError:
                raise
            except ModelStagingError as error:
                raise PaddleOCREngineError(str(error)) from None
            except Exception as error:
                raise PaddleOCREngineError(_initialization_failure(error, models)) from None
        else:
            self.version = backend_version or "injected-test-backend"
            self.model_name = None
            self.model_version = "unspecified"
        self._backend = backend

    def recognize(self, request: OCRRequest) -> OCRPageResult:
        try:
            import cv2
            import numpy as np
            image = cv2.imdecode(np.frombuffer(request.content_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
            if image is None or image.ndim != 3 or image.shape[0] < 1 or image.shape[1] < 1:
                raise ValueError()
            height, width = image.shape[:2]
            raw_results = self._backend.predict(input=image)
            parsed = _parse_results(raw_results, width=width, height=height, request=request,
                                    engine_version=self.version, model_name=self.model_name,
                                    model_version=self.model_version)
            return parsed
        except PaddleOCREngineError:
            raise
        except Exception:
            raise PaddleOCREngineError("PaddleOCR inference or output validation failed.") from None

    def recognize_image(self, image_bytes: bytes, *, language: str):
        """Evaluation-only entry point; returns text and observed line confidences."""
        if language != self.config.language:
            raise PaddleOCREngineError("Evaluation language differs from configured PaddleOCR language.")
        try:
            import cv2
            import numpy as np
            image = cv2.imdecode(np.frombuffer(image_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
            if image is None:
                raise ValueError()
            raw = self._backend.predict(input=image)
            if len(raw) != 1:
                raise ValueError()
            value = raw[0].json if hasattr(raw[0], "json") else raw[0]
            data = value.get("res", value)
            texts = data["rec_texts"]
            scores = data.get("rec_scores")
            if not isinstance(texts, (list, tuple)) or (scores is not None and len(scores) != len(texts)):
                raise ValueError()
            return "\n".join(texts), tuple(None for _ in texts) if scores is None else tuple(float(s) for s in scores)
        except Exception:
            raise PaddleOCREngineError("PaddleOCR evaluation inference failed.") from None


def _parse_results(raw, *, width: int, height: int, request: OCRRequest,
                   engine_version: str, model_version: str,
                   model_name: str | None = None) -> OCRPageResult:
    if raw is None:
        raise PaddleOCREngineError("PaddleOCR returned malformed output.")
    raw = list(raw)
    if len(raw) != 1:
        raise PaddleOCREngineError("Expected one PaddleOCR page result.")
    item = raw[0]
    data = item.json if hasattr(item, "json") else item
    if not isinstance(data, dict):
        raise PaddleOCREngineError("PaddleOCR returned malformed output.")
    data = data.get("res", data)
    if not isinstance(data, dict):
        raise PaddleOCREngineError("PaddleOCR returned malformed output.")
    texts, scores, boxes = data.get("rec_texts"), data.get("rec_scores"), data.get("rec_boxes")
    if not isinstance(texts, (list, tuple)) or not isinstance(boxes, (list, tuple)):
        raise PaddleOCREngineError("PaddleOCR returned malformed output.")
    if scores is not None and (not isinstance(scores, (list, tuple)) or len(scores) != len(texts)):
        raise PaddleOCREngineError("PaddleOCR returned malformed output.")
    if len(texts) != len(boxes):
        raise PaddleOCREngineError("PaddleOCR returned malformed output.")
    entries = []
    for i, (text, box) in enumerate(zip(texts, boxes)):
        if not isinstance(text, str) or not text.strip():
            raise PaddleOCREngineError("PaddleOCR returned malformed text.")
        coords = tuple(float(v) for v in box)
        if len(coords) != 4 or not all(isfinite(v) for v in coords):
            raise PaddleOCREngineError("PaddleOCR returned malformed coordinates.")
        x0, y0, x1, y1 = coords
        if x0 < 0 or y0 < 0 or x1 <= x0 or y1 <= y0 or x1 > width or y1 > height:
            raise PaddleOCREngineError("PaddleOCR coordinates exceed image bounds.")
        confidence = None if scores is None else float(scores[i])
        if confidence is not None and (not isfinite(confidence) or not 0 <= confidence <= 1):
            raise PaddleOCREngineError("PaddleOCR returned malformed confidence.")
        entries.append((y0, x0, i, text, (x0 / width, y0 / height, x1 / width, y1 / height), confidence))
    entries.sort(key=lambda e: (e[0], e[1], e[2]))
    lines = tuple(OCRLine(text, box, score) for _, _, _, text, box, score in entries)
    blocks = tuple(OCRTextBlock(text, box, score) for _, _, _, text, box, score in entries)
    return OCRPageResult(request, "paddleocr", engine_version, model_name, model_version,
                         request.preprocessing_version, blocks, lines)
