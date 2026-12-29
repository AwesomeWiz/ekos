"""Adversarial tests for local OCR model integrity. Models are placeholders; no OCR runs."""
from dataclasses import replace
import mmap
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

import tide.document_pilot.model_staging as staging
import tide.document_pilot.paddleocr_engine as engine_module
from tide.document_pilot.model_staging import ModelStagingError, staged_models, verify_directory
from tide.document_pilot.paddleocr_engine import (
    RUNTIME_FILES, LocalModelManifest, PaddleOCRConfig, PaddleOCREngine, PaddleOCREngineError,
)
from test_document_pilot_paddleocr import (
    DET, ORI, REC, _config_text, _contents, _install_fake_paddle, _isolated_approvals, _manifest_for, _models,
    _yaml_available, approve, make_config, windows_only,
)  # the underscore-prefixed fixtures are autouse


@pytest.fixture
def dirs(tmp_path):
    return {"detection_model_dir": _models(tmp_path, "det"), "recognition_model_dir": _models(tmp_path, "rec")}


@pytest.fixture
def load(monkeypatch):
    """Construct the engine through a fake PaddleOCR, optionally attacking during the load."""
    def run(config, during_load=None):
        monkeypatch.setenv("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
        captured = {}
        _install_fake_paddle(monkeypatch, version="3.8.0", captured=captured, during_load=during_load)
        return PaddleOCREngine(config), captured
    return run


@pytest.fixture
def private_temp(tmp_path, monkeypatch):
    """Direct staging into an observable directory."""
    root = tmp_path / "staging-root"
    root.mkdir()
    monkeypatch.setattr(staging.tempfile, "gettempdir", lambda: str(root))
    return root


def _junction(link, target):
    import _winapi
    _winapi.CreateJunction(str(target), str(link))


def _checksums(directory):
    return dict(_manifest_for(directory).sha256_checksums)


# --- manifests and approval -------------------------------------------------

@pytest.mark.parametrize("role", ["detection", "recognition", "textline_orientation"])
def test_every_enabled_model_requires_a_manifest(tmp_path, dirs, role):
    extra = {"use_textline_orientation": True, "textline_orientation_model_dir": _models(tmp_path, "ori")}
    make_config(**dirs, **extra)
    with pytest.raises(ValueError, match=f"{role} model manifest is required"):
        make_config(**dirs, **extra, **{f"{role}_model_manifest": None})


def test_manifest_shape_is_strict(dirs):
    det = dirs["detection_model_dir"]
    manifest = _manifest_for(det)
    fields = {name: getattr(manifest, name) for name in LocalModelManifest.__slots__}
    with pytest.raises(TypeError):
        LocalModelManifest(**fields, note="unsupported field")
    with pytest.raises(TypeError):
        LocalModelManifest(**{k: v for k, v in fields.items() if k != "model_version"})
    for name in ("inference.pdmodel", "inference.yaml", "inference.onnx", "model.safetensors",
                 "sub/inference.json", "../inference.json", "INFERENCE.JSON"):
        files = RUNTIME_FILES + (name,)
        with pytest.raises(ValueError, match="unsupported model manifest file entry"):
            _manifest_for(det, files=files, checksums=tuple((f, "0" * 64) for f in files))
    with pytest.raises(ValueError, match="invalid model manifest"):
        make_config(**dirs, detection_model_manifest={"model_id": DET})


def test_shipped_registry_approves_no_artifacts():
    source = Path(engine_module.__file__).read_text(encoding="utf-8")
    namespace = {}
    start = source.index("APPROVED_MODELS: dict")
    exec(source[start:source.index("\n}\n", start) + 3], namespace)
    registry = namespace["APPROVED_MODELS"]
    assert set(registry) == {"detection", "recognition", "textline_orientation"}
    assert all(artifacts == {} for names in registry.values() for artifacts in names.values())
    names = [name for role in registry.values() for name in role]
    assert len(names) == len(set(names))  # no name is approved for two roles


def test_known_name_with_unapproved_artifact_is_rejected(dirs):
    # Name, inference.yml and manifest all agree; only the reviewed fingerprint is missing.
    with pytest.raises(ValueError, match="no approved artifact with fingerprint [0-9a-f]{64}"):
        make_config(**dirs, detection_model_manifest=_manifest_for(dirs["detection_model_dir"]))


def test_manifest_cannot_relabel_an_approved_version(dirs):
    manifest = approve(_manifest_for(dirs["detection_model_dir"]), "detection")
    with pytest.raises(ValueError, match="version does not match"):
        make_config(**dirs, detection_model_manifest=replace(manifest, model_version="other"))


def test_unknown_name_is_rejected(tmp_path, dirs):
    odd = _models(tmp_path, "det-odd", config_text=_config_text("detection", model_name="my-model"))
    with pytest.raises(ValueError, match="'my-model' is not an approved detection model name"):
        make_config(**{**dirs, "detection_model_dir": odd})


@pytest.mark.parametrize("role, kind, name", [
    ("detection", "detection", "PP-OCRv4_server_seal_det"),  # accepted before this change
    ("textline_orientation", "textline_orientation", "PP-LCNet_x1_0_doc_ori"),  # accepted before this change
    ("detection", "detection", REC),
    ("recognition", "recognition", DET),
    ("textline_orientation", "textline_orientation", DET),
])
def test_wrong_role_models_are_rejected(tmp_path, dirs, role, kind, name):
    wrong = _models(tmp_path, "wrong", role=kind, config_text=_config_text(kind, model_name=name))
    kwargs = {**dirs, f"{role}_model_dir": wrong}
    if role == "textline_orientation":
        kwargs["use_textline_orientation"] = True
    with pytest.raises(ValueError, match=f"not an approved {role} model name"):
        make_config(**kwargs)


# --- directory inventory ----------------------------------------------------

@pytest.mark.parametrize("name", [
    "inference.pdmodel", "inference.onnx", "inference.om", "inference.yaml", "model.safetensors",
    "model_state.pdparams", "inference.pdparams", "notes.txt", "README.md", ".hidden",
])
def test_unlisted_files_are_rejected(dirs, name):
    manifest = approve(_manifest_for(dirs["detection_model_dir"]), "detection")
    (dirs["detection_model_dir"] / name).write_bytes(b"x")
    with pytest.raises(ValueError, match="unlisted files"):
        make_config(**dirs, detection_model_manifest=manifest)


def test_original_inference_json_bypass_is_closed(dirs):
    """Approve pdmodel, then add an unlisted inference.json for PaddleX to prefer."""
    det = dirs["detection_model_dir"]
    (det / "inference.json").rename(det / "inference.pdmodel")
    legacy = ("inference.pdmodel", "inference.pdiparams", "inference.yml")
    with pytest.raises(ValueError, match="unsupported model manifest file entry"):
        _manifest_for(det, files=legacy)
    # Below the manifest layer, the inventory rejects the added graph on its own.
    checksums = {name: staging.sha256((det / name).read_bytes()).hexdigest() for name in legacy}
    verify_directory(det, checksums)
    (det / "inference.json").write_bytes(b"attacker graph")
    with pytest.raises(ModelStagingError, match=r"unlisted files: \['inference.json'\]"):
        verify_directory(det, checksums)


def test_listed_metadata_is_verified_but_not_staged(dirs, load):
    if sys.platform != "win32":
        pytest.skip("model staging is Windows-only")
    det = dirs["detection_model_dir"]
    (det / "README.md").write_bytes(b"model card")
    manifest = approve(_manifest_for(det, files=RUNTIME_FILES + ("README.md",)), "detection")
    config = make_config(**dirs, detection_model_manifest=manifest)
    _, captured = load(config)
    assert captured["loaded"]["text_detection_model_dir"] == _contents(det)
    (det / "README.md").write_bytes(b"changed")
    with pytest.raises(PaddleOCREngineError, match="checksum mismatch: 'README.md'"):
        load(config)


def test_nested_directories_are_rejected(dirs):
    (dirs["detection_model_dir"] / "nested").mkdir()
    with pytest.raises(ValueError, match="non-file entry: 'nested'"):
        make_config(**dirs)


def test_file_symlink_is_rejected(tmp_path, dirs):
    det = dirs["detection_model_dir"]
    manifest = approve(_manifest_for(det), "detection")
    outside = tmp_path / "outside.json"
    shutil.move(det / "inference.json", outside)
    try:
        (det / "inference.json").symlink_to(outside)
    except OSError:
        pytest.skip("creating file symlinks needs a Windows privilege")
    with pytest.raises(ValueError, match="link or reparse point: 'inference.json'"):
        make_config(**dirs, detection_model_manifest=manifest)


def test_link_detection_covers_symlinks_and_reparse_points():
    import stat
    from types import SimpleNamespace
    assert staging.is_link(SimpleNamespace(st_mode=stat.S_IFLNK))
    assert staging.is_link(SimpleNamespace(st_mode=stat.S_IFREG, st_file_attributes=0x400))
    assert not staging.is_link(SimpleNamespace(st_mode=stat.S_IFREG, st_file_attributes=0x20))


@windows_only
def test_junctions_are_rejected(tmp_path, dirs):
    outside = _models(tmp_path, "det-outside")
    link = tmp_path / "det-link"
    _junction(link, outside)
    with pytest.raises(ValueError, match="link or reparse point"):
        make_config(**{**dirs, "detection_model_dir": link})
    _junction(dirs["detection_model_dir"] / "escape", outside)
    with pytest.raises(ValueError, match="link or reparse point: 'escape'"):
        make_config(**dirs)


# --- replacement between configuration and load ------------------------------

@windows_only
@pytest.mark.parametrize("attack", ["content", "extra-graph", "directory", "junction", "removed"])
def test_source_changes_after_configuration_are_rejected(tmp_path, dirs, load, attack):
    config = make_config(**dirs)
    det = dirs["detection_model_dir"]
    if attack == "content":
        (det / "inference.json").write_bytes(b"attacker graph")
    elif attack == "extra-graph":
        (det / "inference.pdmodel").write_bytes(b"attacker graph")
    else:
        det.rename(tmp_path / "moved")
        if attack == "directory":
            (_models(tmp_path, "det") / "inference.json").write_bytes(b"attacker graph")
        elif attack == "junction":
            _junction(det, tmp_path / "moved")
    called = []
    with pytest.raises(PaddleOCREngineError):
        load(config, during_load=called.append)
    assert not called


@windows_only
def test_source_swapped_during_copy_is_rejected(dirs, load, monkeypatch, private_temp):
    def swap(source, target):
        Path(target).write_bytes(b"attacker graph" if source.name == "inference.json" else source.read_bytes())
    config = make_config(**dirs)
    monkeypatch.setattr(staging.shutil, "copyfile", swap)
    called = []
    with pytest.raises(PaddleOCREngineError, match="checksum mismatch: 'inference.json'"):
        load(config, during_load=called.append)
    assert not called and not list(private_temp.iterdir())


# --- staged copy -------------------------------------------------------------

_ATTACK = """
import os, sys
path, other = sys.argv[1:]
def attempt(name, call):
    try: call(); print(name, 'SUCCEEDED')
    except OSError: print(name, 'blocked')
attempt('write', lambda: open(path, 'r+b').close())
attempt('truncate', lambda: open(path, 'wb').close())
attempt('delete', lambda: os.remove(path))
attempt('replace', lambda: os.replace(other, path))
attempt('rename-model-dir', lambda: os.rename(os.path.dirname(path), os.path.dirname(path) + '-x'))
root = os.path.dirname(os.path.dirname(path))
attempt('rename-staging-dir', lambda: os.rename(root, root + '-x'))
"""


@windows_only
def test_other_processes_cannot_change_staged_files_during_load(tmp_path, dirs, load):
    other = tmp_path / "attacker.bin"
    other.write_bytes(b"attacker graph")
    outputs = []

    def attack(kwargs):
        for key in ("text_detection_model_dir", "text_recognition_model_dir"):
            for name in RUNTIME_FILES:
                done = subprocess.run([sys.executable, "-I", "-c", _ATTACK, str(Path(kwargs[key]) / name), str(other)],
                                      capture_output=True, text=True, timeout=60)
                outputs.append(done.stdout.split("\n")[:-1])

    engine, captured = load(make_config(**dirs), during_load=attack)
    assert len(outputs) == 6
    assert all(len(lines) == 6 and all(line.endswith("blocked") for line in lines) for lines in outputs), outputs
    assert captured["loaded"]["text_detection_model_dir"] == _contents(dirs["detection_model_dir"])


@windows_only
def test_file_added_to_staging_during_load_rejects_the_engine(dirs, load, private_temp):
    # Windows sharing locks cannot stop new files, so this is detected after the load.
    def attack(kwargs):
        (Path(kwargs["text_detection_model_dir"]) / "inference.pdmodel").write_bytes(b"attacker graph")
    with pytest.raises(PaddleOCREngineError, match="unlisted files"):
        load(make_config(**dirs), during_load=attack)
    assert not list(private_temp.iterdir())


@windows_only
@pytest.mark.parametrize("mapped", [False, True])
def test_existing_writer_prevents_locking(dirs, load, monkeypatch, private_temp, mapped):
    real, writers = staging._open_locked, []

    def with_writer(path):
        writer = open(path, "r+b")
        writers.append(writer)
        if mapped:
            writers.append(mmap.mmap(writer.fileno(), 0))
            writer.close()
        return real(path)

    monkeypatch.setattr(staging, "_open_locked", with_writer)
    try:
        with pytest.raises(PaddleOCREngineError, match="could not be locked"):
            load(make_config(**dirs))
    finally:
        for writer in writers:
            writer.close()


@windows_only
def test_staging_directory_is_private_and_removed(tmp_path, dirs, private_temp):
    det = dirs["detection_model_dir"]
    with staged_models({"detection": (det, _checksums(det))}) as staged:
        root = staged["detection"].parent
        assert root.parent == private_temp.resolve()
        for target in (root, staged["detection"] / "inference.json"):
            acl = subprocess.run(["icacls", str(target), "/findsid", "*S-1-5-11"], capture_output=True, text=True)
            assert str(target) not in acl.stdout  # no entry for Authenticated Users
        sddl = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "(Get-Acl -LiteralPath $env:EKOS_ACL_PATH).Sddl"],
            env={**os.environ, "EKOS_ACL_PATH": str(root)}, capture_output=True, text=True, timeout=60).stdout.strip()
        dacl = sddl[sddl.index("D:"):]
        assert dacl.startswith("D:P")  # nothing inherited from %TEMP%
        assert sorted(ace.rsplit(";", 1)[1] for ace in dacl.split(")") if ";" in ace) == ["BA", "OW", "SY"]
    assert not root.exists()


@windows_only
@pytest.mark.parametrize("failure", [RuntimeError("bad graph"), KeyboardInterrupt()])
def test_staging_is_removed_when_loading_fails(dirs, load, private_temp, failure):
    def fail(kwargs):
        raise failure
    expected = PaddleOCREngineError if isinstance(failure, Exception) else KeyboardInterrupt
    with pytest.raises(expected):
        load(make_config(**dirs), during_load=fail)
    assert not list(private_temp.iterdir())


def test_staging_fails_closed_off_windows(dirs, monkeypatch):
    det = dirs["detection_model_dir"]
    monkeypatch.setattr(staging.sys, "platform", "linux")
    with pytest.raises(ModelStagingError, match="only implemented for Windows"):
        with staged_models({"detection": (det, _checksums(det))}):
            pytest.fail("staging must not run")


@windows_only
def test_orientation_model_is_staged_only_when_enabled(tmp_path, dirs, load):
    ori = _models(tmp_path, "ori")
    engine, captured = load(make_config(**dirs, use_textline_orientation=True, textline_orientation_model_dir=ori))
    assert captured["loaded"]["textline_orientation_model_dir"] == _contents(ori)
    assert engine.model_name.endswith(f"textline_orientation={ORI}")
    _, captured = load(make_config(**dirs))
    assert captured["textline_orientation_model_dir"] is None
    assert set(captured["loaded"]) == {"text_detection_model_dir", "text_recognition_model_dir"}


def test_injected_backend_still_requires_verified_configuration(dirs):
    with pytest.raises(ValueError, match="manifest is required"):
        PaddleOCRConfig(**dirs)
