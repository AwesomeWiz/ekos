"""Check the PaddleOCR adapter against the real installed runtime (no pytest needed).

Run from the repository root:
    .venv-ocr\\Scripts\\python.exe tide-research\\tests\\paddleocr_runtime_check.py

Models here are synthetic: tiny untrained Paddle graphs generated in a temporary
directory and labelled with official model names. This verifies constructor
arguments, model-name resolution, detector sizing and verified staging. Synthetic
artifacts are approved in this process only. It downloads nothing, never calls
predict(), and says nothing about OCR quality or real model weights. One toy graph
is executed on zeros to show it still works after its staged files are deleted.
Outbound socket connections are refused inside this process.
"""
from __future__ import annotations

from hashlib import sha256
import inspect
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import warnings

_TMP = tempfile.TemporaryDirectory(prefix="ekos-paddle-check-", ignore_cleanup_errors=True)
ROOT = Path(_TMP.name)
os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
os.environ["PADDLE_PDX_CACHE_HOME"] = str(ROOT / "cache")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

CONNECTION_ATTEMPTS: list[object] = []


def _refuse(self, address):
    CONNECTION_ATTEMPTS.append(address)
    raise OSError("network disabled by paddleocr_runtime_check")


socket.socket.connect = _refuse
socket.socket.connect_ex = _refuse

import numpy as np  # noqa: E402
import paddle  # noqa: E402
import paddleocr  # noqa: E402
from paddleocr import PaddleOCR  # noqa: E402

from tide.document_pilot.paddleocr_engine import (  # noqa: E402
    APPROVED_MODELS, PADDLEX_MAX_SIDE_LIMIT, RUNTIME_FILES, LocalModelManifest, PaddleOCRConfig, PaddleOCREngine,
    model_fingerprint,
)

NORMALIZE = {"NormalizeImage": {"mean": [0.5, 0.5, 0.5], "std": [0.5, 0.5, 0.5], "scale": "1./255.", "order": "hwc"}}
CONFIGS = {
    "det": ([{"DetResizeForTest": {"resize_long": 960}}, NORMALIZE, {"ToCHWImage": None}],
            {"name": "DBPostProcess", "thresh": 0.3, "box_thresh": 0.6, "unclip_ratio": 1.5}),
    "rec": ([{"RecResizeImg": {"image_shape": [3, 48, 320]}}],
            {"name": "CTCLabelDecode", "character_dict": ["a", "b"]}),
    "ori": ([{"ResizeImage": {"size": [160, 80]}}, {"ToCHWImage": None}],
            {"Topk": {"topk": 1, "label_list": ["0_degree", "180_degree"]}}),
}
ROLES = {"det": "detection", "rec": "recognition", "ori": "textline_orientation"}
RESULTS: list[bool] = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}{'  ' + str(detail) if detail else ''}")


def make_model(kind, model_name):
    path = ROOT / f"{kind}-{len(list(ROOT.iterdir()))}"
    path.mkdir()
    layer = paddle.nn.Conv2D(3, 1, 1)
    layer.eval()
    paddle.jit.save(layer, str(path / "inference"),
                    input_spec=[paddle.static.InputSpec([None, 3, None, None], "float32", name="x")])
    ops, post = CONFIGS[kind]
    (path / "inference.yml").write_text(json.dumps(
        {"Global": {"model_name": model_name}, "PreProcess": {"transform_ops": ops}, "PostProcess": post}),
        encoding="utf-8")
    return path


def manifest_for(path, model_name):
    return LocalModelManifest(model_name, "synthetic", path, RUNTIME_FILES, tuple(
        (name, sha256((path / name).read_bytes()).hexdigest()) for name in RUNTIME_FILES))


def config_for(names, **options):
    """Create, approve and configure one synthetic model per kind."""
    for kind, name in names.items():
        path, role = make_model(kind, name), ROLES[kind]
        manifest = manifest_for(path, name)
        APPROVED_MODELS[role][name][model_fingerprint(manifest)] = manifest.model_version
        options.update({f"{role}_model_dir": path, f"{role}_model_manifest": manifest})
    return PaddleOCRConfig(**options)


def error_of(call):
    try:
        call()
    except Exception as error:
        return error
    return None


def main():
    print(f"python {sys.version.split()[0]}  {sys.executable}")
    print(f"paddleocr {paddleocr.__version__}  paddle {paddle.__version__}")
    accepted = set(inspect.signature(PaddleOCR.__init__).parameters)
    passed = {"text_detection_model_name", "text_detection_model_dir", "text_recognition_model_name",
              "text_recognition_model_dir", "textline_orientation_model_name", "textline_orientation_model_dir",
              "use_doc_orientation_classify", "use_doc_unwarping", "use_textline_orientation",
              "text_det_limit_side_len", "text_det_limit_type"}
    check("constructor accepts every named argument used", passed <= accepted, sorted(passed - accepted))

    v5_det, v5_rec = make_model("det", "PP-OCRv5_server_det"), make_model("rec", "en_PP-OCRv5_mobile_rec")

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        error = error_of(lambda: PaddleOCR(
            lang="en", device="cpu", text_detection_model_dir=str(v5_det), text_recognition_model_dir=str(v5_rec),
            use_doc_orientation_classify=False, use_doc_unwarping=False, use_textline_orientation=False))
    check("old call shape: PP-OCRv5 directories without names fail", "Model name mismatch" in str(error), error)
    check("old call shape: lang is reported as ignored", any("will be ignored" in str(w.message) for w in caught))

    engines = {}
    for det_name, rec_name in (("PP-OCRv5_server_det", "en_PP-OCRv5_mobile_rec"),
                               ("PP-OCRv5_mobile_det", "PP-OCRv5_mobile_rec"),
                               ("PP-OCRv6_medium_det", "PP-OCRv6_medium_rec")):
        config = config_for({"det": det_name, "rec": rec_name})
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            engine = PaddleOCREngine(config)
        pipeline = engine._backend.paddlex_pipeline._pipeline
        names = (pipeline.text_det_model.model_name, pipeline.text_rec_model.model_name)
        check(f"adapter initializes {det_name} + {rec_name}", names == (det_name, rec_name))
        check("  no ignored-lang warning", not any("will be ignored" in str(w.message) for w in caught))
        check("  provenance", engine.model_name == f"detection={det_name};recognition={rec_name}"
              and engine.model_version == "detection=synthetic;recognition=synthetic", engine.model_name)
        engines[det_name] = pipeline

    engine = PaddleOCREngine(config_for({"det": "PP-OCRv5_server_det", "rec": "en_PP-OCRv5_mobile_rec",
                                         "ori": "PP-LCNet_x1_0_textline_ori"}, use_textline_orientation=True))
    pipeline = engine._backend.paddlex_pipeline._pipeline
    check("adapter initializes textline orientation",
          pipeline.textline_orientation_model.model_name == "PP-LCNet_x1_0_textline_ori")

    staged_dir = Path(pipeline.text_det_model.model_dir)
    check("PaddleX loaded from staging, which is now deleted",
          staged_dir.parent.name.startswith("ekos-ocr-models-") and not staged_dir.parent.exists())
    output = pipeline.text_det_model.runner([np.zeros((1, 3, 32, 32), "float32")])
    check("toy graph still executes after staged files are deleted", output[0].shape == (1, 1, 32, 32))

    config = config_for({"det": "PP-OCRv5_server_det", "rec": "en_PP-OCRv5_mobile_rec"})
    attempts, real_init = [], PaddleOCR.__init__

    def attacked(self, **kwargs):
        real_init(self, **kwargs)
        target = str(Path(kwargs["text_detection_model_dir"]) / "inference.json")
        attempts.append(subprocess.run([sys.executable, "-I", "-c", "import sys; open(sys.argv[1], 'r+b')", target],
                                       capture_output=True, text=True, timeout=60))

    PaddleOCR.__init__ = attacked
    try:
        PaddleOCREngine(config)
    finally:
        PaddleOCR.__init__ = real_init
    check("staged graph is write-locked against another process during a real load",
          len(attempts) == 1 and "PermissionError" in attempts[0].stderr)

    det = config.detection_model_dir
    (det / "inference.pdmodel").write_bytes(b"unlisted graph")
    error = error_of(lambda: PaddleOCREngine(config))
    check("unlisted inference.pdmodel is rejected", "unlisted files" in str(error), error)
    (det / "inference.pdmodel").unlink()
    (det / "inference.json").write_bytes((det / "inference.json").read_bytes() + b" ")
    error = error_of(lambda: PaddleOCREngine(config))
    check("altered inference.json is rejected", "checksum mismatch" in str(error), error)

    seal = make_model("det", "PP-OCRv4_server_seal_det")
    error = error_of(lambda: PaddleOCRConfig(
        detection_model_dir=seal, detection_model_manifest=manifest_for(seal, "PP-OCRv4_server_seal_det"),
        recognition_model_dir=config.recognition_model_dir,
        recognition_model_manifest=config.recognition_model_manifest))
    check("model outside the role allowlist is rejected", "not an approved detection model name" in str(error), error)

    from paddlex.modules.image_classification.model_list import MODELS as CLASSIFIERS
    from paddlex.modules.text_detection.model_list import MODELS as DETECTORS
    from paddlex.modules.text_recognition.model_list import MODELS as RECOGNIZERS
    supported = {"detection": DETECTORS, "recognition": RECOGNIZERS, "textline_orientation": CLASSIFIERS}
    unsupported = [name for role, names in APPROVED_MODELS.items() for name in names if name not in supported[role]]
    check("every allowlisted name exists in the installed PaddleX for its role", not unsupported, unsupported)

    pipeline = engines["PP-OCRv5_server_det"]
    check("resolved detector sizing is explicit",
          (pipeline.text_det_limit_type, pipeline.text_det_limit_side_len, pipeline.text_det_max_side_limit)
          == ("min", 64, PADDLEX_MAX_SIDE_LIMIT))
    resize = pipeline.text_det_model.pre_tfs["Resize"]

    def resized(height, width, side, kind):
        image, _ = resize.resize(np.zeros((height, width, 3), np.uint8), side, kind, PADDLEX_MAX_SIDE_LIMIT)
        return image.shape[:2]

    check("old sizing (min, 12000) inflates a 640x480 image", resized(480, 640, 12000, "min") == (3008, 4000),
          resized(480, 640, 12000, "min"))
    check("new default keeps a 640x480 image", resized(480, 640, 64, "min") == (480, 640), resized(480, 640, 64, "min"))
    check("new default keeps an A4 200 dpi page", resized(2339, 1654, 64, "min") == (2336, 1664),
          resized(2339, 1654, 64, "min"))
    check("max/960 downscales the A4 page", max(resized(2339, 1654, 960, "max")) == 960,
          resized(2339, 1654, 960, "max"))

    cached = [p for p in (ROOT / "cache").rglob("*") if p.is_file()] if (ROOT / "cache").exists() else []
    check("no files appeared in the PaddleX model cache", not cached, cached)
    check("no outbound connection attempts", not CONNECTION_ATTEMPTS, CONNECTION_ATTEMPTS)
    print(f"{sum(RESULTS)}/{len(RESULTS)} checks passed")
    return 0 if all(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
