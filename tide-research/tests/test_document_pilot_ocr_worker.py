"""M-A adversarial tests: atomic Windows staging and path/handle binding.

These exercise real Windows filesystem operations on the local NTFS development
volume (no mocking of the native APIs for the security-critical paths). They first
reproduce the D.1 Finding 2.1 path/handle-divergence bypass against a faithful
transcription of the vulnerable D.1 staging sequence, then show the D.2 staging
blocks the identical attack at the staging root, an intermediate (model) directory
and an ancestor directory.

No OCR runs, no models are downloaded, no network is used.
"""
from __future__ import annotations

from hashlib import sha256
import os
from pathlib import Path
import shutil
import sys

import pytest

# Import-time guard: this module imports Windows-only extension modules (``_winapi``)
# and ``win_fs``, which binds ntdll/kernel32/advapi32 via ``ctypes.WinDLL`` at import.
# Both raise on Linux, which would break *collection* (not just execution) in the
# hosted CI job, which runs on ubuntu-latest. A per-test skipif cannot help, because
# the failure happens before any test is selected.
if sys.platform != "win32":  # pragma: no cover - CI runs this branch on Linux
    pytest.skip("Windows-only: real NTFS staging and native handle binding",
                allow_module_level=True)

import _winapi

import tide.document_pilot.model_staging as staging
from tide.document_pilot.model_staging import ModelStagingError, staged_models
from tide.document_pilot.ocr_worker import win_fs
from tide.document_pilot.paddleocr_engine import RUNTIME_FILES

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="model staging is Windows-only")
_SDDL = "D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;OW)"
_GOOD = b"GOOD"
_EVIL = b"EVIL"


def _model(directory: Path, *, body: bytes = _GOOD) -> tuple[Path, dict[str, str]]:
    directory.mkdir(parents=True)
    checksums = {}
    for name in RUNTIME_FILES:
        payload = body + b"-" + name.encode()
        (directory / name).write_bytes(payload)
        checksums[name] = sha256(payload).hexdigest()
    return directory, checksums


def _junction(link: Path, target: Path) -> None:
    """Create a junction at ``link`` pointing to ``target``."""
    _winapi.CreateJunction(str(target), str(link))


@pytest.fixture
def nt_base(tmp_path, monkeypatch):
    """Point staging at an observable NTFS base directory."""
    base = tmp_path / "base"
    base.mkdir()
    monkeypatch.setattr(staging.tempfile, "gettempdir", lambda: str(base))
    return base


@pytest.fixture
def models(tmp_path):
    det, det_sums = _model(tmp_path / "src-det")
    rec, rec_sums = _model(tmp_path / "src-rec")
    return {"detection": (det, det_sums), "recognition": (rec, rec_sums)}


# --- win_fs native primitives (real filesystem) -----------------------------

@windows_only
def test_atomic_create_succeeds_on_ntfs(tmp_path):
    held = win_fs.create_private_directory(tmp_path / "d", _SDDL)
    try:
        assert held.path.is_dir()
        assert not win_fs.handle_is_reparse_point(held.handle)
        assert win_fs.handle_filesystem(held.handle) == "NTFS"
        assert win_fs.path_identity(held.path) == held.identity
        held.verify_identity()  # no error
    finally:
        held.close()
    os.rmdir(held.path)


@windows_only
def test_repeated_creation_fails_closed_with_collision(tmp_path):
    held = win_fs.create_private_directory(tmp_path / "d", _SDDL)
    try:
        with pytest.raises(win_fs.WinFsError):
            win_fs.create_private_directory(tmp_path / "d", _SDDL)
    finally:
        held.close()
    os.rmdir(held.path)


@windows_only
def test_held_handle_blocks_rename_and_removal(tmp_path):
    held = win_fs.create_private_directory(tmp_path / "d", _SDDL)
    try:
        with pytest.raises(OSError):
            os.rename(held.path, held.path.with_name("d-x"))
        with pytest.raises(OSError):
            os.rmdir(held.path)
    finally:
        held.close()
    os.rmdir(held.path)


@windows_only
def test_reparse_backed_base_is_rejected(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    _junction(link, real)
    with pytest.raises(win_fs.WinFsError):
        win_fs.assert_supported_staging_base(link)


@windows_only
def test_unc_base_is_rejected():
    with pytest.raises(win_fs.WinFsError):
        win_fs.assert_supported_staging_base(Path(r"\\server\share\models"))


@windows_only
def test_unsupported_filesystem_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setattr(win_fs, "handle_filesystem", lambda handle: "ReFS")
    with pytest.raises(win_fs.WinFsError):
        win_fs.assert_supported_staging_base(tmp_path)
    monkeypatch.setattr(win_fs, "handle_filesystem", lambda handle: "FAT32")
    with pytest.raises(win_fs.WinFsError):
        win_fs.assert_supported_staging_base(tmp_path)


@pytest.mark.skipif(True, reason="deferred: requires a real ReFS/exFAT volume on the target machine")
def test_real_non_ntfs_volume_is_rejected():  # pragma: no cover - target-machine check
    raise AssertionError("must be run on a machine with a ReFS or exFAT volume")


@windows_only
def test_file_identity_detects_substituted_directory(tmp_path):
    """Real junction interposition: a path resolved through a junction yields a
    different file identity than the original held object (ancestor-swap detector)."""
    root = tmp_path / "R"
    model = root / "model"
    root.mkdir()
    model.mkdir()
    (model / "inference.json").write_bytes(_GOOD)
    original = win_fs.path_identity(model)
    # Move the real tree aside and interpose a junction R -> X with an evil model.
    attacker = tmp_path / "X"
    (attacker / "model").mkdir(parents=True)
    (attacker / "model" / "inference.json").write_bytes(_EVIL)
    os.rename(root, tmp_path / "R-aside")
    _junction(root, attacker)
    redirected = win_fs.path_identity(model)
    assert redirected != original  # attack DETECTED by identity divergence
    assert (model / "inference.json").read_bytes() == _EVIL  # path now reads evil


@windows_only
def test_verify_identity_raises_when_path_is_redirected(tmp_path, monkeypatch):
    """verify() acts on identity divergence even if a lock somehow failed to block it."""
    held = win_fs.create_private_directory(tmp_path / "d", _SDDL)
    try:
        monkeypatch.setattr(win_fs, "path_identity", lambda path: (0, b"\x00" * 16))
        with pytest.raises(win_fs.WinFsError, match="no longer resolves"):
            held.verify_identity()
    finally:
        held.close()
    os.rmdir(held.path)


# --- staged_models integration (real) ---------------------------------------

@windows_only
def test_normal_staging_succeeds_and_cleans_up(nt_base, models):
    with staged_models(models) as staged:
        root = staged["detection"].parent
        assert root.parent == nt_base.resolve()
        assert (staged["detection"] / "inference.json").read_bytes() == _GOOD + b"-inference.json"
    assert not root.exists()
    assert not list(nt_base.iterdir())


@windows_only
def test_handles_close_and_tree_removed_on_exception(nt_base, models):
    captured = {}
    with pytest.raises(RuntimeError):
        with staged_models(models) as staged:
            captured["root"] = staged["detection"].parent
            raise RuntimeError("load failed")
    assert not captured["root"].exists()
    assert not list(nt_base.iterdir())


@windows_only
def test_root_level_extra_entry_is_detected(nt_base, models):
    with pytest.raises(ModelStagingError, match="staging root"):
        with staged_models(models) as staged:
            (staged["detection"].parent / "unexpected").mkdir()
    assert not list(nt_base.iterdir())


@windows_only
def test_intermediate_model_dir_cannot_be_renamed_or_removed(nt_base, models):
    with staged_models(models) as staged:
        model_dir = staged["detection"]
        with pytest.raises(OSError):
            os.rmdir(model_dir)
        with pytest.raises(OSError):
            os.rename(model_dir, model_dir.with_name("swapped"))


@windows_only
def test_staging_root_cannot_be_renamed_or_removed(nt_base, models):
    with staged_models(models) as staged:
        root = staged["detection"].parent
        with pytest.raises(OSError):
            os.rename(root, root.with_name("swapped-root"))
        with pytest.raises(OSError):
            os.rmdir(root)


@windows_only
def test_cleanup_does_not_follow_a_replaced_root_junction(tmp_path):
    """A junction left where a staging dir was must be removed as the link, never
    followed into an unrelated target."""
    victim = tmp_path / "victim"
    victim.mkdir()
    (victim / "precious.txt").write_text("keep me")
    staging_root = tmp_path / "ekos-root"
    staging_root.mkdir()
    _junction(staging_root / "detection", victim)  # a junction inside the tree
    staging._remove_tree(staging_root)
    assert not staging_root.exists()
    assert (victim / "precious.txt").exists()  # target untouched


# --- D.1 Finding 2.1 reproduction and D.2 block ------------------------------

def _vulnerable_stage(models, root, attack_after_mkdir, attack_after_lock):
    """Faithful transcription of the D.1 staging sequence (NO atomic create, NO
    held directory handle, NO identity binding) used only to reproduce the D.1
    Finding 2.1 bypass. It verifies inventory by PATH and digests by HANDLE, as
    D.1 did."""
    staged, locks = {}, []
    for key, (source, checksums) in models.items():
        directory = root / key
        directory.mkdir()                      # non-atomic, unheld
        staged[key] = directory
        attack_after_mkdir(directory)          # window A
        for name, expected in checksums.items():
            shutil.copyfile(source / name, directory / name)
            locks.append((staging._open_locked(directory / name), name, expected, directory / name))
    attack_after_lock(staged)                  # window B
    for key, (_, checksums) in models.items():  # inventory by PATH (D.1)
        assert {p.name for p in staged[key].iterdir()} == set(checksums)
    for handle, name, expected, _ in locks:     # digest by HANDLE (D.1)
        handle.seek(0)
        assert sha256(handle.read()).hexdigest() == expected
    return staged, locks


@windows_only
def test_d1_poc_reproduces_the_finding_2_1_bypass(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    det, det_sums = _model(tmp_path / "src")
    landing = tmp_path / "landing"  # where the GOOD copies and locks land via the junction
    landing.mkdir()
    evil, _ = _model(tmp_path / "evil", body=_EVIL)  # swapped in at window B

    def after_mkdir(directory):
        # Replace the just-created empty dir with a junction to attacker landing
        # storage, so the good copies and the locked handles land there.
        os.rmdir(directory)
        _junction(directory, landing)

    def after_lock(staged):
        # Remove the junction and put a real directory of evil files in its place,
        # while the locked handles still refer to the good files in ``landing``.
        directory = staged["detection"]
        os.rmdir(directory)
        shutil.copytree(evil, directory)

    staged, locks = _vulnerable_stage({"detection": (det, det_sums)}, root, after_mkdir, after_lock)
    try:
        loaded = (staged["detection"] / "inference.json").read_bytes()
        # D.1 verifies all pass, yet the path the loader uses holds evil bytes.
        assert loaded.startswith(_EVIL), "D.1 PoC did not reproduce; evidence invalid"
    finally:
        for handle, _, _, _ in locks:
            handle.close()


@windows_only
@pytest.mark.parametrize("where", ["intermediate", "root"])
def test_d2_blocks_the_finding_2_1_attack(nt_base, tmp_path, monkeypatch, where):
    """The identical rmdir+junction swap, driven at the same two windows, is blocked
    by D.2: the held directory cannot be removed, so no bypass occurs. EVIL is never
    loaded."""
    det, det_sums = _model(tmp_path / "src")
    attacker = tmp_path / "attacker"
    _model(attacker / "payload", body=_EVIL)
    observed = {"evil_loaded": False, "swaps_attempted": 0, "swaps_succeeded": 0}

    def target_dir(staged):
        return staged["detection"].parent if where == "root" else staged["detection"]

    real_copyfile = staging.shutil.copyfile
    state = {"staged": None, "armed": False}

    def attack(directory):
        observed["swaps_attempted"] += 1
        try:
            os.rmdir(directory)                       # blocked: held, no delete-share
            _junction(directory, attacker / "payload")
            observed["swaps_succeeded"] += 1
        except OSError:
            pass

    def hooked_copyfile(src, dst):
        # window A: first copy of the detection model
        if not state["armed"]:
            state["armed"] = True
            attack(Path(dst).parent if where == "intermediate" else Path(dst).parent.parent)
        return real_copyfile(src, dst)

    monkeypatch.setattr(staging.shutil, "copyfile", hooked_copyfile)

    try:
        with staged_models({"detection": (det, det_sums)}) as staged:
            loaded = (staged["detection"] / "inference.json").read_bytes()
            if loaded.startswith(_EVIL):
                observed["evil_loaded"] = True
    except ModelStagingError:
        pass  # fail-closed is an acceptable outcome

    assert observed["swaps_attempted"] >= 1
    assert observed["swaps_succeeded"] == 0, "held directory was swapped (bypass)"
    assert observed["evil_loaded"] is False, "D.2 failed: evil bytes were loaded"
    assert not list(nt_base.iterdir())
