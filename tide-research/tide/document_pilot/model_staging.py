"""Exact inventory, verification and private staging of local model files.

Verified files are copied into a newly created private directory tree, then opened
with a share mode that denies writing, deletion and renaming to every process, and
hashed through those open handles. The handles stay open while the caller loads the
models, so the bytes loaded are the bytes hashed, subject to the limits below.

M-A (D.2) binding against path/handle divergence (D.1 Finding 2.1): the staging
root and each model directory are created *atomically* and held open with a share
mode that forbids their rename or removal while held (see ``ocr_worker.win_fs``).
Before and after the load, each held directory's handle identity, canonical path
and reparse state are re-checked, and each staged file's locked-handle identity is
compared with the identity its path resolves to now. A same-user process that tries
to replace a staging directory (including via a junction at the directory itself,
an intermediate component, or an ancestor) is therefore detected and staging fails
closed. Staging is supported only on a local NTFS volume; ReFS is treated as
unsupported until independently verified, and FAT/exFAT, UNC/network and
reparse-backed (e.g. OneDrive placeholder) roots are rejected.

These are Windows sharing locks, not read-only permissions. A file that another
process already has open or mapped for writing cannot be locked, and staging fails.
The locks do not stop an administrator, kernel code or code in this process. New
files added to a model directory are detected after loading; an added entry at the
staging root is rejected by the root-level inventory.
"""
from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
import ctypes
from hashlib import sha256
import hmac
import os
from pathlib import Path
import secrets
import shutil
import stat
import sys
import tempfile
from typing import BinaryIO

_CHUNK_SIZE = 1024 * 1024
# Protected DACL (nothing inherited): SYSTEM, Administrators and the owner only.
_PRIVATE_SDDL = "D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;OW)"


class ModelStagingError(ValueError):
    """Model files failed inventory, verification or staging."""


def is_link(info: os.stat_result) -> bool:
    """True for symlinks, junctions and any other Windows reparse point."""
    attributes = getattr(info, "st_file_attributes", 0)
    return stat.S_ISLNK(info.st_mode) or bool(attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def list_model_files(directory: Path) -> frozenset[str]:
    """Return the names in a flat model directory; reject anything but regular files."""
    try:
        if is_link(os.lstat(directory)):
            raise ModelStagingError("model directory is a link or reparse point")
        names = set()
        with os.scandir(directory) as entries:
            for entry in entries:
                info = os.lstat(entry.path)
                if is_link(info):
                    raise ModelStagingError(f"model directory contains a link or reparse point: {entry.name!r}")
                if not stat.S_ISREG(info.st_mode):
                    raise ModelStagingError(f"model directory contains a non-file entry: {entry.name!r}")
                names.add(entry.name)
    except OSError:
        raise ModelStagingError("model directory cannot be listed") from None
    return frozenset(names)


def _check_inventory(directory: Path, expected: frozenset[str]) -> None:
    actual = list_model_files(directory)
    if actual - expected:
        raise ModelStagingError(f"model directory contains unlisted files: {sorted(actual - expected)}")
    if expected - actual:
        raise ModelStagingError(f"model directory is missing listed files: {sorted(expected - actual)}")


def _check_digest(handle: BinaryIO, name: str, expected: str) -> None:
    digest = sha256()
    handle.seek(0)
    while chunk := handle.read(_CHUNK_SIZE):
        digest.update(chunk)
    if not hmac.compare_digest(digest.hexdigest(), expected):
        raise ModelStagingError(f"model manifest checksum mismatch: {name!r}")


def verify_directory(directory: Path, checksums: Mapping[str, str]) -> None:
    """Require exactly the listed files, each with its listed SHA-256."""
    _check_inventory(directory, frozenset(checksums))
    for name, expected in checksums.items():
        try:
            with (directory / name).open("rb") as handle:
                _check_digest(handle, name, expected)
        except OSError:
            raise ModelStagingError(f"model file cannot be read: {name!r}") from None


def _kernel32():
    from ctypes import wintypes
    library = ctypes.WinDLL("kernel32", use_last_error=True)
    library.CreateFileW.restype = wintypes.HANDLE
    library.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    library.CreateDirectoryW.argtypes = (wintypes.LPCWSTR, wintypes.LPVOID)
    library.LocalFree.argtypes = (wintypes.HLOCAL,)
    return library


def _check_root_inventory(root: Path, expected_keys: frozenset[str]) -> None:
    """The staging root must contain exactly the model subdirectories, nothing else.

    Closes the D.1 root-level inventory gap: an entry added at the root during a
    load (which the per-model inventory never saw) is rejected here.
    """
    try:
        if is_link(os.lstat(root)):
            raise ModelStagingError("staging root is a link or reparse point")
        names: set[str] = set()
        with os.scandir(root) as entries:
            for entry in entries:
                info = os.lstat(entry.path)
                if is_link(info):
                    raise ModelStagingError(f"staging root contains a link or reparse point: {entry.name!r}")
                if not stat.S_ISDIR(info.st_mode):
                    raise ModelStagingError(f"staging root contains an unexpected entry: {entry.name!r}")
                names.add(entry.name)
    except OSError:
        raise ModelStagingError("staging root cannot be listed") from None
    if names != set(expected_keys):
        raise ModelStagingError("staging root inventory does not match the staged models")


def _remove_tree(root: Path) -> None:
    """Delete our staging tree without following a reparse point into another target.

    If any component has been replaced by a junction/symlink, the link itself is
    removed (``os.rmdir``/``os.remove`` do not touch a reparse point's target), and
    recursion never descends through it, so cleanup cannot delete an unrelated
    directory.
    """
    try:
        info = os.lstat(root)
    except OSError:
        return
    if is_link(info):
        try:
            (os.rmdir if stat.S_ISDIR(info.st_mode) else os.remove)(root)
        except OSError:
            pass
        return
    try:
        with os.scandir(root) as entries:
            for entry in entries:
                child = Path(entry.path)
                try:
                    child_info = os.lstat(child)
                except OSError:
                    continue
                if is_link(child_info):
                    try:
                        (os.rmdir if stat.S_ISDIR(child_info.st_mode) else os.remove)(child)
                    except OSError:
                        pass
                elif stat.S_ISDIR(child_info.st_mode):
                    _remove_tree(child)
                else:
                    try:
                        os.remove(child)
                    except OSError:
                        pass
    except OSError:
        pass
    try:
        os.rmdir(root)
    except OSError:
        pass


def _open_locked(path: Path) -> BinaryIO:
    """Open for reading while denying write, delete and rename to all processes."""
    import msvcrt
    generic_read, share_read, open_existing, open_reparse_point = 0x80000000, 0x1, 3, 0x00200000
    handle = _kernel32().CreateFileW(str(path), generic_read, share_read, None, open_existing,
                                     open_reparse_point, None)
    if handle is None or handle == ctypes.c_void_p(-1).value:
        raise ModelStagingError(f"staged model file could not be locked: {path.name!r}")
    return os.fdopen(msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY), "rb")


@contextmanager
def staged_models(models: Mapping[str, tuple[Path, Mapping[str, str]]],
                  *, verify_private_acl: bool = True) -> Iterator[dict[str, Path]]:
    """Yield locked, verified private copies of ``{key: (directory, {file: sha256})}``.

    Only the files named are copied. Inventory and digests are checked once the
    locks are held and again when the caller's block completes. The copies are
    deleted on exit.

    M-G.4: with ``verify_private_acl`` (default on) each staged directory's *actual*
    security descriptor is audited through the OS on every verification pass — owner
    must be this (worker) identity and the DACL must be protected and grant only
    SYSTEM, Administrators and that owner. A staged tree that is not private fails
    closed, so a widened DACL or a changed owner cannot go unnoticed between
    verification and use.
    """
    if sys.platform != "win32":
        raise ModelStagingError("verified model staging is only implemented for Windows")
    import msvcrt

    from .ocr_worker import model_acl, win32, win_fs

    try:
        base = Path(tempfile.gettempdir()).resolve()
    except OSError:
        raise ModelStagingError("staging base is unavailable") from None
    try:
        win_fs.assert_supported_staging_base(base)
    except win_fs.WinFsError:
        raise ModelStagingError("staging base is not a supported local NTFS directory") from None

    root_held: win_fs.HeldDirectory | None = None
    held_dirs: list[win_fs.HeldDirectory] = []
    # (open file object, name, expected digest, staged path)
    locks: list[tuple[BinaryIO, str, str, Path]] = []
    staged: dict[str, Path] = {}

    def _locked_identity(handle: BinaryIO) -> object:
        return win_fs.handle_identity(msvcrt.get_osfhandle(handle.fileno()))

    def verify() -> None:
        # 1. No staging directory was swapped: each held handle's identity, path and
        #    reparse state are unchanged, and the path still resolves to that object.
        assert root_held is not None
        root_held.verify_identity()
        _check_root_inventory(root_held.path, frozenset(models))
        for held in held_dirs:
            held.verify_identity()
        # 2. Exact per-model file inventory (regular files only).
        for key, (_, checksums) in models.items():
            _check_inventory(staged[key], frozenset(checksums))
        # 2b. Each staged directory is still PRIVATE to this identity (M-G.4): owner
        #     unchanged and DACL still protected and owner/SYSTEM/Admins-only. This is
        #     an OS-evaluated check, not a restatement of the SDDL we asked for.
        if verify_private_acl:
            try:
                staging_owner = win32.current_user_sid()
                model_acl.assert_staged_entry_private(root_held.path,
                                                      expected_owner_sid=staging_owner)
                for key in models:
                    model_acl.assert_staged_entry_private(staged[key],
                                                          expected_owner_sid=staging_owner)
                # Staged FILES too (M-G audit defect D6): the directory audit alone could
                # not see a file whose own DACL was widened after the copy. Files inherit
                # the protected tree's ACEs, so they carry AI/ID rather than P.
                for _, _, _, staged_path in locks:
                    model_acl.assert_staged_entry_private(staged_path,
                                                          expected_owner_sid=staging_owner,
                                                          require_protected=False)
            except model_acl.AclError:
                raise ModelStagingError("staged model tree is not private to the staging identity") from None
            except OSError:
                raise ModelStagingError("staged model tree permissions could not be verified") from None
        # 3. Each locked file still resolves, by path, to the exact locked object.
        for handle, name, _, path in locks:
            try:
                path_identity = win_fs.path_identity(path)
            except win_fs.WinFsError:
                raise ModelStagingError(f"staged model file cannot be re-resolved: {name!r}") from None
            if _locked_identity(handle) != path_identity:
                raise ModelStagingError(f"staged model file path/handle mismatch: {name!r}")
        # 4. Digests through the locked handles: bytes verified == bytes loaded.
        for handle, name, expected, _ in locks:
            _check_digest(handle, name, expected)

    try:
        try:
            root_held = win_fs.create_private_directory(
                base / f"ekos-ocr-models-{secrets.token_hex(16)}", _PRIVATE_SDDL)
            for key, (source, checksums) in models.items():
                staged[key] = root_held.path / key
                held_dirs.append(win_fs.create_private_directory(staged[key], _PRIVATE_SDDL))
                for name, expected in checksums.items():
                    shutil.copyfile(source / name, staged[key] / name)
                    locks.append((_open_locked(staged[key] / name), name, expected, staged[key] / name))
        except win_fs.WinFsError:
            raise ModelStagingError("model files could not be staged") from None
        except OSError:
            raise ModelStagingError("model files could not be staged") from None
        verify()
        yield dict(staged)
        verify()
    finally:
        for handle, _, _, _ in locks:
            handle.close()
        for held in held_dirs:
            held.close()
        if root_held is not None:
            root_held.close()
            _remove_tree(root_held.path)
