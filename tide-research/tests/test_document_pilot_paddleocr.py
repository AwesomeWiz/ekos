from hashlib import sha256
from importlib.util import find_spec
import json
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace

import pytest

import tide.document_pilot.paddleocr_engine as paddleocr_module
from tide.document_pilot.paddleocr_engine import (
    LOCAL_MODEL_POLICY,
    PADDLEX_MAX_SIDE_LIMIT,
    RUNTIME_FILES,
    LocalModelManifest,
    PaddleOCRConfig,
    PaddleOCREngine,
    PaddleOCREngineError,
    _parse_results,
    model_fingerprint,
)
from tide.document_pilot.ocr import OCRAdapter
from test_document_pilot_ocr import setup_case

DET, REC, ORI = "PP-OCRv5_server_det", "en_PP-OCRv5_mobile_rec", "PP-LCNet_x1_0_textline_ori"
_ROLE_NAMES = {"detection": DET, "recognition": REC, "textline_orientation": ORI}
_ROLE_POSTPROCESS = {
    "detection": {"name": "DBPostProcess"},
    "recognition": {"name": "CTCLabelDecode", "character_dict": ["a"]},
    "textline_orientation": {"Topk": {"topk": 1, "label_list": ["0_degree", "180_degree"]}},
}


def _config_text(role, *, model_name=None, postprocess=None):
    """inference.yml content, written as JSON (a YAML subset)."""
    return json.dumps({"Global": {"model_name": model_name or _ROLE_NAMES[role]},
                       "PreProcess": {"transform_ops": []},
                       "PostProcess": _ROLE_POSTPROCESS[role] if postprocess is None else postprocess})


@pytest.fixture(autouse=True)
def _yaml_available(monkeypatch):
    """Interpreters without PyYAML get a JSON-only stand-in; the adapter requires yaml."""
    if find_spec("yaml") is None:
        fake_yaml = ModuleType("yaml")
        fake_yaml.safe_load = json.loads
        monkeypatch.setitem(sys.modules, "yaml", fake_yaml)


@pytest.fixture(autouse=True)
def _isolated_approvals(monkeypatch):
    """Tests approve synthetic artifacts in a copy; the real registry stays empty."""
    monkeypatch.setattr(paddleocr_module, "APPROVED_MODELS", {
        role: {name: dict(artifacts) for name, artifacts in names.items()}
        for role, names in paddleocr_module.APPROVED_MODELS.items()})


windows_only = pytest.mark.skipif(sys.platform != "win32", reason="model staging is Windows-only")


class Backend:
    def __init__(self, result): self.result = result
    def predict(self, *, input): return self.result


def result(texts, scores, boxes):
    return [SimpleNamespace(json={"res": {"rec_texts": texts, "rec_scores": scores,
                                            "rec_boxes": boxes}})]


def _infer_role(name):
    if name.startswith("rec"):
        return "recognition"
    if name.startswith("ori"):
        return "textline_orientation"
    return "detection"


def _models(root, name, *, graph="inference.json", weights="inference.pdiparams",
            config="inference.yml", role=None, config_text=None):
    path = root / name
    path.mkdir()
    if graph is not None:
        (path / graph).write_text("{}")
    if weights is not None:
        (path / weights).write_bytes(b"model")
    if config is not None:
        text = _config_text(role or _infer_role(name)) if config_text is None else config_text
        (path / config).write_text(text, encoding="utf-8")
    return path


def _manifest_for(model_dir, *, model_id=DET, model_version="fixture-v1",
                  files=("inference.json", "inference.pdiparams", "inference.yml"),
                  checksums=None):
    if checksums is None:
        checksums = tuple(
            (name, sha256((model_dir / name).read_bytes()).hexdigest())
            for name in files
        )
    return LocalModelManifest(
        model_id=model_id,
        model_version=model_version,
        model_dir=model_dir,
        required_files=files,
        sha256_checksums=checksums,
    )


def approve(manifest, role):
    approved = paddleocr_module.APPROVED_MODELS[role].get(manifest.model_id)
    if approved is not None:  # only names already in the allowlist can be approved
        approved[model_fingerprint(manifest)] = manifest.model_version
    return manifest


def make_config(**kwargs):
    """PaddleOCRConfig with approved manifests added for complete model directories."""
    for role in _ROLE_NAMES:
        directory, key = kwargs.get(f"{role}_model_dir"), f"{role}_model_manifest"
        if key in kwargs or not isinstance(directory, (str, Path)):
            continue
        directory = Path(directory)
        if all((directory / name).is_file() for name in RUNTIME_FILES):
            try:
                model_id = json.loads((directory / "inference.yml").read_text())["Global"]["model_name"]
            except (ValueError, KeyError, TypeError):
                model_id = None
            if not isinstance(model_id, str) or not model_id or model_id != model_id.strip():
                model_id = _ROLE_NAMES[role]
            kwargs[key] = approve(_manifest_for(directory, model_id=model_id), role)
    return PaddleOCRConfig(**kwargs)


def _contents(directory):
    return {name: (directory / name).read_bytes() for name in RUNTIME_FILES}


def _install_fake_paddle(monkeypatch, *, version="3.1.0", captured=None, during_load=None):
    fake_paddleocr = ModuleType("paddleocr")

    class FakePaddleOCR:
        def __init__(self, **kwargs):
            if captured is not None:
                captured.update(kwargs)
                captured["loaded"] = {
                    key: {f.name: f.read_bytes() for f in Path(value).iterdir()}
                    for key, value in kwargs.items() if key.endswith("_model_dir") and value}
            if during_load is not None:
                during_load(kwargs)

    fake_paddleocr.PaddleOCR = FakePaddleOCR
    fake_paddle = ModuleType("paddle")
    monkeypatch.setitem(sys.modules, "paddleocr", fake_paddleocr)
    monkeypatch.setitem(sys.modules, "paddle", fake_paddle)
    monkeypatch.setattr(paddleocr_module, "version", lambda pkg: version)


def test_configuration_and_lazy_injected_initialization(tmp_path):
    config = make_config(language="en", device="cpu",
        detection_model_dir=_models(tmp_path, "det"), recognition_model_dir=_models(tmp_path, "rec"))
    engine = PaddleOCREngine(config,
                             backend=Backend([]))
    assert engine.version == "injected-test-backend"
    assert engine.config.device == "cpu"
    assert engine.config.detection_model_dir == (tmp_path / "det").resolve()
    assert engine.config.recognition_model_dir == (tmp_path / "rec").resolve()
    with pytest.raises(ValueError): make_config(device="tpu",
        detection_model_dir=config.detection_model_dir, recognition_model_dir=config.recognition_model_dir)


def test_output_normalization_confidence_and_stable_order():
    *_, request = setup_case()
    parsed = _parse_results(result(["second", "first"], [0.8, 0.9],
        [[50, 40, 90, 60], [10, 10, 30, 25]]), width=100, height=100,
        request=request, engine_version="3.x", model_version="PP-OCRv5")
    assert tuple(line.text for line in parsed.lines) == ("first", "second")
    assert parsed.lines[0].bounding_box == (0.1, 0.1, 0.3, 0.25)
    assert parsed.lines[0].confidence == 0.9


def test_empty_page_and_missing_confidence():
    *_, request = setup_case()
    parsed = _parse_results(result([], [], []), width=100, height=100, request=request,
                            engine_version="3.x", model_version="PP-OCRv5")
    assert parsed.blocks == parsed.lines == ()
    parsed = _parse_results(result(["x"], None, [[0, 0, 10, 10]]), width=100, height=100,
                            request=request, engine_version="3.x", model_version="PP-OCRv5")
    assert parsed.lines[0].confidence is None


@pytest.mark.parametrize("raw", [None, [], [SimpleNamespace(json={"res": {}})],
    result(["x"], [1.2], [[0, 0, 3, 3]]), result(["x"], [0.5], [[0, 0, 101, 3]])])
def test_malformed_outputs_are_rejected(raw):
    *_, request = setup_case()
    with pytest.raises(PaddleOCREngineError):
        _parse_results(raw, width=100, height=100, request=request,
                       engine_version="3.x", model_version="PP-OCRv5")


def test_real_backend_initialization_is_optional_and_explicit(tmp_path):
    with pytest.raises(PaddleOCREngineError, match="required"):
        PaddleOCREngine()
    if find_spec("paddleocr") is None:
        config = make_config(detection_model_dir=_models(tmp_path, "det"),
                                 recognition_model_dir=_models(tmp_path, "rec"))
        with pytest.raises(PaddleOCREngineError, match="required"):
            PaddleOCREngine(config)


def test_omitted_model_paths_and_non_explicit_policy_fail_closed(tmp_path):
    det = _models(tmp_path, "det")
    rec = _models(tmp_path, "rec")
    assert LOCAL_MODEL_POLICY == "explicit_local_paths"
    assert PaddleOCREngine.offline_execution_guaranteed is False
    with pytest.raises(ValueError, match="local detection and recognition"):
        make_config()
    with pytest.raises(ValueError, match="local detection and recognition"):
        make_config(detection_model_dir=det)
    with pytest.raises(ValueError, match="local detection and recognition"):
        make_config(recognition_model_dir=rec)
    for policy in ("local_only", "download", "auto", ""):
        with pytest.raises(ValueError, match="explicit_local_paths"):
            make_config(detection_model_dir=det, recognition_model_dir=rec,
                            model_loading_policy=policy)


@windows_only
def test_source_check_env_var_is_not_a_download_prohibition(tmp_path, monkeypatch):
    monkeypatch.setenv("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
    captured = {}
    _install_fake_paddle(monkeypatch, version="3.1.0", captured=captured)
    with pytest.raises(PaddleOCREngineError, match="required"):
        PaddleOCREngine()
    with pytest.raises(ValueError, match="local detection and recognition"):
        make_config()
    det = _models(tmp_path, "det")
    rec = _models(tmp_path, "rec")
    config = make_config(detection_model_dir=det, recognition_model_dir=rec)
    engine = PaddleOCREngine(config)
    assert engine.offline_execution_guaranteed is False
    assert captured["loaded"]["text_detection_model_dir"] == _contents(det)
    assert captured["loaded"]["text_recognition_model_dir"] == _contents(rec)

    monkeypatch.delenv("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", raising=False)
    with pytest.raises(PaddleOCREngineError, match="does not disable model downloads"):
        PaddleOCREngine(config)


@windows_only
def test_valid_model_manifests_and_tamper_detection(tmp_path, monkeypatch):
    det = _models(tmp_path, "det")
    rec = _models(tmp_path, "rec")
    ori = _models(tmp_path, "ori")
    det_m = approve(_manifest_for(det, model_id=DET, model_version="v1"), "detection")
    rec_m = approve(_manifest_for(rec, model_id=REC, model_version="v1"), "recognition")
    ori_m = approve(_manifest_for(ori, model_id=ORI, model_version="v1"), "textline_orientation")

    with pytest.raises(ValueError, match="manifest supplied while orientation is disabled"):
        make_config(detection_model_dir=det, recognition_model_dir=rec,
                        detection_model_manifest=det_m, recognition_model_manifest=rec_m,
                        textline_orientation_model_manifest=ori_m)

    config = make_config(
        detection_model_dir=det,
        recognition_model_dir=rec,
        textline_orientation_model_dir=ori,
        detection_model_manifest=det_m,
        recognition_model_manifest=rec_m,
        textline_orientation_model_manifest=ori_m,
        use_textline_orientation=True,
    )
    monkeypatch.setenv("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
    captured = {}
    _install_fake_paddle(monkeypatch, version="3.2.0", captured=captured)
    engine = PaddleOCREngine(config)
    assert engine.offline_execution_guaranteed is False
    assert captured["loaded"]["textline_orientation_model_dir"] == _contents(ori)

    # Tamper with weights after config creation; real init must re-verify and fail closed.
    (rec / "inference.pdiparams").write_bytes(b"tampered-weights")
    with pytest.raises(PaddleOCREngineError, match="checksum mismatch"):
        PaddleOCREngine(config)


@pytest.mark.parametrize("bad_kwargs", [
    {"model_id": " "},
    {"model_version": ""},
    {"files": (), "checksums": ()},
    {"files": ("../escape", "inference.pdiparams", "inference.yml"),
     "checksums": (("../escape", "0" * 64), ("inference.pdiparams", "0" * 64), ("inference.yml", "0" * 64))},
    {"files": ("/abs/path", "inference.pdiparams", "inference.yml"),
     "checksums": (("/abs/path", "0" * 64), ("inference.pdiparams", "0" * 64), ("inference.yml", "0" * 64))},
    {"files": ("sub\\file", "inference.pdiparams", "inference.yml"),
     "checksums": (("sub\\file", "0" * 64), ("inference.pdiparams", "0" * 64), ("inference.yml", "0" * 64))},
    {"files": ("inference.json", "inference.json", "inference.yml")},
    {"checksums": (("inference.json", "bad"), ("inference.pdiparams", "0" * 64), ("inference.yml", "0" * 64))},
    {"checksums": (("inference.json", "A" * 64), ("inference.pdiparams", "0" * 64), ("inference.yml", "0" * 64))},
    {"checksums": (("inference.json", "0" * 64), ("inference.pdiparams", "0" * 64))},
    {"checksums": (("inference.json", "0" * 64), ("inference.pdiparams", "0" * 64), ("inference.yml", "0" * 64), ("extra", "0" * 64))},
])
def test_invalid_model_manifest_fields_fail_closed(tmp_path, bad_kwargs):
    det = _models(tmp_path, "det")
    with pytest.raises(ValueError):
        _manifest_for(det, **bad_kwargs)


def test_model_manifest_directory_and_group_mismatches_fail_closed(tmp_path):
    det = _models(tmp_path, "det")
    rec = _models(tmp_path, "rec")
    wrong_dir_manifest = _manifest_for(det, model_id=REC)
    with pytest.raises(ValueError, match="directory does not match"):
        make_config(detection_model_dir=det, recognition_model_dir=rec,
                        recognition_model_manifest=wrong_dir_manifest)

    with pytest.raises(ValueError, match="must list all of"):
        _manifest_for(det, files=("inference.json", "inference.yml"))

    bad_digest = tuple(
        (name, "0" * 64 if name == "inference.pdiparams" else sha256((det / name).read_bytes()).hexdigest())
        for name in ("inference.json", "inference.pdiparams", "inference.yml")
    )
    with pytest.raises(ValueError, match="checksum mismatch"):
        make_config(detection_model_dir=det, recognition_model_dir=rec,
                        detection_model_manifest=approve(_manifest_for(det, checksums=bad_digest), "detection"))


def test_incompatible_or_empty_model_configs_fail_closed(tmp_path):
    rec = _models(tmp_path, "rec")
    empty_cfg = _models(tmp_path, "det-empty", config_text="   \n")
    with pytest.raises(ValueError, match="empty"):
        make_config(detection_model_dir=empty_cfg, recognition_model_dir=rec)

    malformed = _models(tmp_path, "det-bad-yaml", config_text="Global: [unclosed\n")
    with pytest.raises(ValueError, match="malformed"):
        make_config(detection_model_dir=malformed, recognition_model_dir=rec)

    missing_post_name = _models(tmp_path, "det-no-post",
                                config_text=_config_text("detection", postprocess={}))
    with pytest.raises(ValueError, match="detection model config is incompatible"):
        make_config(detection_model_dir=missing_post_name, recognition_model_dir=rec)

    det = _models(tmp_path, "det-ok")
    missing_dict = _models(tmp_path, "rec-no-dict",
                           config_text=_config_text("recognition", postprocess={"name": "CTCLabelDecode"}))
    with pytest.raises(ValueError, match="recognition model config is incompatible"):
        make_config(detection_model_dir=det, recognition_model_dir=missing_dict)


@pytest.mark.parametrize("kwargs", [
    {"use_doc_orientation_classify": True},
    {"use_doc_unwarping": True},
    {"use_doc_orientation_classify": "false"},
    {"use_doc_unwarping": 0},
    {"use_textline_orientation": "false"},
])
def test_unsupported_doc_models_and_non_bool_flags_are_rejected(tmp_path, kwargs):
    det = _models(tmp_path, "det")
    rec = _models(tmp_path, "rec")
    with pytest.raises(ValueError):
        make_config(detection_model_dir=det, recognition_model_dir=rec, **kwargs)


@pytest.mark.parametrize("bad_value", ["", "   ", "https://example.com/model", "file:///tmp/model", 123, True])
def test_invalid_model_directory_inputs_are_rejected(tmp_path, bad_value):
    rec = _models(tmp_path, "rec")
    with pytest.raises(ValueError):
        make_config(detection_model_dir=bad_value, recognition_model_dir=rec)


def test_missing_directory_and_incomplete_or_empty_model_files_are_rejected(tmp_path):
    rec = _models(tmp_path, "rec")
    with pytest.raises(ValueError, match="missing"):
        make_config(detection_model_dir=tmp_path / "does-not-exist", recognition_model_dir=rec)
    for name in RUNTIME_FILES:
        bad = _models(tmp_path, f"missing-{name}")
        manifest = approve(_manifest_for(bad), "detection")
        (bad / name).unlink()
        with pytest.raises(ValueError, match="missing listed files"):
            make_config(detection_model_dir=bad, recognition_model_dir=rec, detection_model_manifest=manifest)
    empty_file_dir = _models(tmp_path, "empty-weight")
    manifest = approve(_manifest_for(empty_file_dir), "detection")
    (empty_file_dir / "inference.pdiparams").write_bytes(b"")
    with pytest.raises(ValueError, match="checksum mismatch"):
        make_config(detection_model_dir=empty_file_dir, recognition_model_dir=rec, detection_model_manifest=manifest)


def test_str_paths_are_accepted(tmp_path):
    det = _models(tmp_path, "det")
    rec = _models(tmp_path, "rec")
    config = make_config(detection_model_dir=str(det), recognition_model_dir=str(rec))
    assert config.detection_model_dir == det.resolve()
    assert config.recognition_model_dir == rec.resolve()


def test_textline_orientation_model_directory_rules(tmp_path):
    det = _models(tmp_path, "det")
    rec = _models(tmp_path, "rec")
    ori = _models(tmp_path, "ori")
    with pytest.raises(ValueError, match="orientation model directory is required"):
        make_config(detection_model_dir=det, recognition_model_dir=rec,
                        use_textline_orientation=True)
    with pytest.raises(ValueError, match="orientation is disabled"):
        make_config(detection_model_dir=det, recognition_model_dir=rec,
                        use_textline_orientation=False, textline_orientation_model_dir=ori)
    enabled = make_config(detection_model_dir=det, recognition_model_dir=rec,
                              use_textline_orientation=True, textline_orientation_model_dir=str(ori))
    assert enabled.textline_orientation_model_dir == ori.resolve()


@windows_only
def test_real_init_revalidates_files_and_requires_source_check_disabled(tmp_path, monkeypatch):
    det = _models(tmp_path, "det")
    rec = _models(tmp_path, "rec")
    ori = _models(tmp_path, "ori")
    config = make_config(device="gpu", detection_model_dir=det, recognition_model_dir=rec,
                             use_textline_orientation=True, textline_orientation_model_dir=ori)
    monkeypatch.delenv("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", raising=False)
    captured = {}
    _install_fake_paddle(monkeypatch, version="3.1.0", captured=captured)

    with pytest.raises(PaddleOCREngineError, match="PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"):
        PaddleOCREngine(config)
    assert captured == {}

    monkeypatch.setenv("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
    engine = PaddleOCREngine(config)
    assert engine.version == "3.1.0"
    loaded = captured.pop("loaded")
    staged = {role: Path(captured.pop(f"{role}_model_dir"))
              for role in ("text_detection", "text_recognition", "textline_orientation")}
    for role, source in zip(staged, (det, rec, ori)):
        assert loaded[f"{role}_model_dir"] == _contents(source)
        assert staged[role] != source.resolve() and not staged[role].exists()
    assert captured == {
        "device": "gpu",
        "text_detection_model_name": DET,
        "text_recognition_model_name": REC,
        "textline_orientation_model_name": ORI,
        "use_doc_orientation_classify": False,
        "use_doc_unwarping": False,
        "use_textline_orientation": True,
        "text_det_limit_side_len": 64,
        "text_det_limit_type": "min",
    }

    (rec / "inference.pdiparams").unlink()
    with pytest.raises(PaddleOCREngineError, match="missing listed files"):
        PaddleOCREngine(config)


def test_real_init_rejects_paddleocr_2x_and_non_config(tmp_path, monkeypatch):
    det = _models(tmp_path, "det")
    rec = _models(tmp_path, "rec")
    config = make_config(detection_model_dir=det, recognition_model_dir=rec)
    monkeypatch.setenv("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
    _install_fake_paddle(monkeypatch, version="2.9.1")
    with pytest.raises(PaddleOCREngineError, match="3.x"):
        PaddleOCREngine(config)
    with pytest.raises(PaddleOCREngineError, match="invalid PaddleOCR configuration"):
        PaddleOCREngine("not-a-config")  # type: ignore[arg-type]


@windows_only
def test_real_init_passes_none_for_disabled_textline_orientation(tmp_path, monkeypatch):
    det = _models(tmp_path, "det")
    rec = _models(tmp_path, "rec")
    config = make_config(device="cpu", detection_model_dir=det, recognition_model_dir=rec)
    monkeypatch.setenv("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "1")
    captured = {}
    _install_fake_paddle(monkeypatch, version="3.2.0", captured=captured)
    PaddleOCREngine(config)
    assert captured["device"] == "cpu"
    assert captured["textline_orientation_model_dir"] is None
    assert captured["textline_orientation_model_name"] is None
    assert captured["use_doc_orientation_classify"] is False
    assert captured["use_doc_unwarping"] is False
    assert captured["use_textline_orientation"] is False


def test_invalid_language_and_limit_are_rejected(tmp_path):
    det = _models(tmp_path, "det")
    rec = _models(tmp_path, "rec")
    with pytest.raises(ValueError):
        make_config(language=" ", detection_model_dir=det, recognition_model_dir=rec)
    with pytest.raises(ValueError):
        make_config(text_det_limit_side_len=0, detection_model_dir=det, recognition_model_dir=rec)
    with pytest.raises(ValueError):
        make_config(text_det_limit_side_len=True, detection_model_dir=det, recognition_model_dir=rec)


def test_end_to_end_paddle_adapter_registers_ocr_artifact(tmp_path):
    *_, repository, factory, image, request = setup_case()
    config = make_config(detection_model_dir=_models(tmp_path, "det"),
                             recognition_model_dir=_models(tmp_path, "rec"))
    engine = PaddleOCREngine(config, backend=Backend(result(["readable"], [0.97], [[0, 0, 2, 2]])))
    artifact = OCRAdapter(repository=repository, engine=engine, factory=factory).run(request)
    assert artifact.artifact_type.value == "ocr_text"
    assert artifact.provenance.uncertainty
    assert repository.get(tenant_id=request.source_reference.tenant_id,
                          asset_identity=artifact.asset_identity) == artifact


def _real_init(monkeypatch, config, captured=None):
    monkeypatch.setenv("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
    captured = {} if captured is None else captured
    _install_fake_paddle(monkeypatch, version="3.8.0", captured=captured)
    return PaddleOCREngine(config), captured


@windows_only
@pytest.mark.parametrize("det_name, rec_name", [
    ("PP-OCRv5_server_det", "en_PP-OCRv5_mobile_rec"),
    ("PP-OCRv5_mobile_det", "PP-OCRv5_server_rec"),
    ("PP-OCRv6_medium_det", "PP-OCRv6_medium_rec"),
])
def test_model_names_come_from_config_and_drive_provenance(tmp_path, monkeypatch, det_name, rec_name):
    # Directory names deliberately claim another version; they must be ignored.
    det = _models(tmp_path, "PP-OCRv4_det", role="detection",
                  config_text=_config_text("detection", model_name=det_name))
    rec = _models(tmp_path, "PP-OCRv4_rec", role="recognition",
                  config_text=_config_text("recognition", model_name=rec_name))
    config = make_config(
        detection_model_dir=det, recognition_model_dir=rec,
        detection_model_manifest=approve(
            _manifest_for(det, model_id=det_name, model_version="rev-d"), "detection"))
    engine, captured = _real_init(monkeypatch, config)
    assert captured["text_detection_model_name"] == det_name
    assert captured["text_recognition_model_name"] == rec_name
    assert engine.model_name == f"detection={det_name};recognition={rec_name}"
    assert engine.model_version == "detection=rev-d;recognition=fixture-v1"
    *_, request = setup_case()
    parsed = _parse_results(result([], [], []), width=10, height=10, request=request,
                            engine_version=engine.version, model_name=engine.model_name,
                            model_version=engine.model_version)
    assert (parsed.model_name, parsed.model_version) == (engine.model_name, engine.model_version)


@windows_only
def test_orientation_identity_is_passed_and_recorded(tmp_path, monkeypatch):
    config = make_config(
        detection_model_dir=_models(tmp_path, "det"), recognition_model_dir=_models(tmp_path, "rec"),
        use_textline_orientation=True, textline_orientation_model_dir=_models(tmp_path, "ori"))
    engine, captured = _real_init(monkeypatch, config)
    assert captured["textline_orientation_model_name"] == ORI
    assert engine.model_name.endswith(f";textline_orientation={ORI}")


@pytest.mark.parametrize("postprocess", [
    {"name": "Topk"},
    {"Topk": {"topk": 1, "label_list": ["0", "90", "180", "270"]}},
])
def test_incompatible_orientation_configs_are_rejected(tmp_path, postprocess):
    ori = _models(tmp_path, "ori", config_text=_config_text("textline_orientation", postprocess=postprocess))
    with pytest.raises(ValueError, match="textline_orientation model config is incompatible"):
        make_config(detection_model_dir=_models(tmp_path, "det"),
                        recognition_model_dir=_models(tmp_path, "rec"),
                        use_textline_orientation=True, textline_orientation_model_dir=ori)


def test_swapped_model_roles_are_rejected(tmp_path):
    with pytest.raises(ValueError, match="not an approved detection model name"):
        make_config(detection_model_dir=_models(tmp_path, "rec"),
                        recognition_model_dir=_models(tmp_path, "det"))


def test_manifest_and_config_identity_mismatch_is_rejected(tmp_path):
    det, rec = _models(tmp_path, "det"), _models(tmp_path, "rec")
    with pytest.raises(ValueError, match="identity mismatch.*PP-OCRv6_medium_det.*PP-OCRv5_server_det"):
        make_config(detection_model_dir=det, recognition_model_dir=rec,
                        detection_model_manifest=approve(
                        _manifest_for(det, model_id="PP-OCRv6_medium_det"), "detection"))


@pytest.mark.parametrize("global_section", [None, {}, {"model_name": ""}, {"model_name": " PP-OCRv5_server_det"},
                                            {"model_name": 5}])
def test_missing_or_invalid_model_identity_is_rejected(tmp_path, global_section):
    text = json.dumps({"Global": global_section, "PreProcess": {}, "PostProcess": {"name": "DBPostProcess"}})
    with pytest.raises(ValueError, match="no valid Global.model_name"):
        make_config(detection_model_dir=_models(tmp_path, "PP-OCRv5_server_det", config_text=text),
                        recognition_model_dir=_models(tmp_path, "rec"))


def test_missing_yaml_parser_fails_closed(tmp_path, monkeypatch):
    det, rec = _models(tmp_path, "det"), _models(tmp_path, "rec")
    monkeypatch.setitem(sys.modules, "yaml", None)
    with pytest.raises(ValueError, match="PyYAML is required"):
        make_config(detection_model_dir=det, recognition_model_dir=rec)


@windows_only
def test_language_is_not_forwarded(tmp_path, monkeypatch):
    config = make_config(language="korean", detection_model_dir=_models(tmp_path, "det"),
                             recognition_model_dir=_models(tmp_path, "rec"))
    engine, captured = _real_init(monkeypatch, config)
    assert "lang" not in captured and "ocr_version" not in captured
    with pytest.raises(PaddleOCREngineError, match="language differs"):
        engine.recognize_image(b"", language="en")


@windows_only
def test_detector_resizing_is_explicit_configurable_and_bounded(tmp_path, monkeypatch):
    dirs = {"detection_model_dir": _models(tmp_path, "det"), "recognition_model_dir": _models(tmp_path, "rec")}
    config = make_config(text_det_limit_type="max", text_det_limit_side_len=960, **dirs)
    _, captured = _real_init(monkeypatch, config)
    assert (captured["text_det_limit_type"], captured["text_det_limit_side_len"]) == ("max", 960)
    make_config(text_det_limit_side_len=PADDLEX_MAX_SIDE_LIMIT, **dirs)
    for bad in ({"text_det_limit_side_len": PADDLEX_MAX_SIDE_LIMIT + 1}, {"text_det_limit_side_len": 12000},
                {"text_det_limit_type": "resize_long"}, {"text_det_limit_type": None}):
        with pytest.raises(ValueError, match="image limit"):
            make_config(**bad, **dirs)


@windows_only
@pytest.mark.parametrize("message, hint", [
    ("Model name mismatch: expected 'a' but config has 'b' in C:/secret", "differs from its inference.yml"),
    ("No engine bindings registered for model 'x'.", "does not support a configured model name"),
    ("failure at C:/secret/path", "check that model files are valid"),
])
def test_backend_init_errors_are_actionable_without_raw_messages(tmp_path, monkeypatch, message, hint):
    config = make_config(detection_model_dir=_models(tmp_path, "det"),
                             recognition_model_dir=_models(tmp_path, "rec"))
    monkeypatch.setenv("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
    _install_fake_paddle(monkeypatch, version="3.8.0")

    def fail(**kwargs):
        raise ValueError(message)

    monkeypatch.setattr(sys.modules["paddleocr"], "PaddleOCR", fail)
    with pytest.raises(PaddleOCREngineError) as caught:
        PaddleOCREngine(config)
    assert hint in str(caught.value) and "ValueError" in str(caught.value) and DET in str(caught.value)
    assert "secret" not in str(caught.value)


def test_injected_backend_does_not_claim_model_provenance(tmp_path):
    engine = PaddleOCREngine(make_config(detection_model_dir=_models(tmp_path, "det"),
                                             recognition_model_dir=_models(tmp_path, "rec")), backend=Backend([]))
    assert engine.model_name is None and engine.model_version == "unspecified"
