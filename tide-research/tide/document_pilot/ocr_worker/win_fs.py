"""Isolated native Windows filesystem primitives for secure model staging (M-A).

All ``ntdll``/``kernel32``/``advapi32`` calls used to bind staged model files to
the exact filesystem objects whose contents were verified live in this module, so
the rest of the code base stays free of raw Win32. The constants, structure
layouts and semantics below were verified empirically on the local NTFS volume
during M-A (see docs/m1-9-5d2-m-a-atomic-staging.md), not assumed:

* ``NtCreateFile`` with ``FILE_CREATE | FILE_DIRECTORY_FILE`` atomically creates a
  directory and returns a handle to it in one call, with no window between
  creation and the handle being held. A fresh ``FILE_CREATE`` directory cannot be
  a reparse point. Verified: status ``0x00000000``, ``Information == FILE_CREATED``.
* A share mode of ``FILE_SHARE_READ`` only (no ``FILE_SHARE_DELETE``) blocks any
  rename or removal of the held directory by another handle with a sharing
  violation (``ERROR_SHARING_VIOLATION``), while still allowing the current
  process to create the model files *inside* that directory. Verified: rename and
  rmdir both blocked with WinError 32; child-file creation succeeds.
* A name collision fails closed with ``STATUS_OBJECT_NAME_COLLISION`` (0xC0000035).
* ``GetFileInformationByHandleEx(FileIdInfo)`` yields a 128-bit volume-serial +
  file-id identity that differs between distinct directories, and differs between
  a held handle and a path that has been redirected through a junction (the core
  ancestor-substitution detector). Verified against a planted ancestor junction.
* ``GetFinalPathNameByHandle`` canonicalises a handle's real path.
* ``GetVolumeInformationByHandleW`` reports the filesystem name; only local NTFS
  is supported (ReFS deliberately treated as unsupported until independently
  verified; FAT/exFAT, UNC/network and reparse-backed roots are rejected).

Every operation fails closed. Public error messages never contain filesystem
paths. Handles are owned by :class:`HeldDirectory`; a failed create leaks none.
"""
from __future__ import annotations

from dataclasses import dataclass
import ctypes
from ctypes import wintypes
import os
from pathlib import Path

# --- verified constants -----------------------------------------------------
_FILE_CREATE = 0x00000002
_FILE_DIRECTORY_FILE = 0x00000001
_FILE_OPEN_REPARSE_POINT = 0x00200000
_FILE_SYNCHRONOUS_IO_NONALERT = 0x00000020
_OBJ_CASE_INSENSITIVE = 0x00000040
_FILE_ATTRIBUTE_NORMAL = 0x00000080
_FILE_ATTRIBUTE_REPARSE_POINT = 0x00000400
_FILE_CREATED = 2  # IO_STATUS_BLOCK.Information after a successful FILE_CREATE
_STATUS_SUCCESS = 0x00000000
# DesiredAccess: list + traverse + read-attributes + synchronize + read the
# security descriptor. FILE_READ_ATTRIBUTES (0x0080) is required by
# GetFileInformationByHandle (reparse-point check).
_DIR_ACCESS = 0x0001 | 0x0020 | 0x0080 | 0x00100000 | 0x00020000
_SHARE_READ = 0x00000001  # NO write/delete share: blocks rename and removal.
# CreateFileW flags for opening an existing directory by path without traversing
# a final-component reparse point.
_GENERIC_READ = 0x80000000
_OPEN_EXISTING = 3
_FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
_FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
_FILE_ID_INFO_CLASS = 18  # FILE_INFO_BY_HANDLE_CLASS.FileIdInfo
_SUPPORTED_FILESYSTEMS = frozenset({"NTFS"})

_PVOID = ctypes.c_void_p
_INVALID_HANDLE = ctypes.c_void_p(-1).value


class WinFsError(OSError):
    """A native filesystem operation failed; messages never expose local paths."""


# --- structures (layouts verified on this platform) -------------------------
class _UNICODE_STRING(ctypes.Structure):
    _fields_ = [("Length", wintypes.USHORT),
                ("MaximumLength", wintypes.USHORT),
                ("Buffer", wintypes.LPWSTR)]


class _OBJECT_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Length", wintypes.ULONG),
                ("RootDirectory", wintypes.HANDLE),
                ("ObjectName", ctypes.POINTER(_UNICODE_STRING)),
                ("Attributes", wintypes.ULONG),
                ("SecurityDescriptor", _PVOID),
                ("SecurityQualityOfService", _PVOID)]


class _IO_STATUS_UNION(ctypes.Union):
    _fields_ = [("Status", ctypes.c_long), ("Pointer", _PVOID)]


class _IO_STATUS_BLOCK(ctypes.Structure):
    _fields_ = [("u", _IO_STATUS_UNION), ("Information", ctypes.c_void_p)]


class _FILE_ID_128(ctypes.Structure):
    _fields_ = [("Identifier", ctypes.c_ubyte * 16)]


class _FILE_ID_INFO(ctypes.Structure):
    _fields_ = [("VolumeSerialNumber", ctypes.c_ulonglong), ("FileId", _FILE_ID_128)]


class _BY_HANDLE_FILE_INFORMATION(ctypes.Structure):
    _fields_ = [("dwFileAttributes", wintypes.DWORD),
                ("ftCreationTime", ctypes.c_ulonglong),
                ("ftLastAccessTime", ctypes.c_ulonglong),
                ("ftLastWriteTime", ctypes.c_ulonglong),
                ("dwVolumeSerialNumber", wintypes.DWORD),
                ("nFileSizeHigh", wintypes.DWORD),
                ("nFileSizeLow", wintypes.DWORD),
                ("nNumberOfLinks", wintypes.DWORD),
                ("nFileIndexHigh", wintypes.DWORD),
                ("nFileIndexLow", wintypes.DWORD)]


# --- libraries --------------------------------------------------------------
def _load():
    ntdll = ctypes.WinDLL("ntdll", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    ntdll.NtCreateFile.restype = ctypes.c_long
    ntdll.NtCreateFile.argtypes = [
        ctypes.POINTER(wintypes.HANDLE), wintypes.DWORD, ctypes.POINTER(_OBJECT_ATTRIBUTES),
        ctypes.POINTER(_IO_STATUS_BLOCK), ctypes.POINTER(ctypes.c_longlong), wintypes.ULONG,
        wintypes.ULONG, wintypes.ULONG, wintypes.ULONG, _PVOID, wintypes.ULONG]
    ntdll.RtlNtStatusToDosError.restype = wintypes.ULONG
    ntdll.RtlNtStatusToDosError.argtypes = [ctypes.c_long]
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, _PVOID,
                                wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.GetFileInformationByHandleEx.argtypes = [wintypes.HANDLE, ctypes.c_int, _PVOID, wintypes.DWORD]
    k32.GetFileInformationByHandleEx.restype = wintypes.BOOL
    k32.GetFileInformationByHandle.argtypes = [wintypes.HANDLE, ctypes.POINTER(_BY_HANDLE_FILE_INFORMATION)]
    k32.GetFileInformationByHandle.restype = wintypes.BOOL
    k32.GetFinalPathNameByHandleW.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
    k32.GetFinalPathNameByHandleW.restype = wintypes.DWORD
    k32.GetVolumeInformationByHandleW.argtypes = [
        wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD), wintypes.LPWSTR, wintypes.DWORD]
    k32.GetVolumeInformationByHandleW.restype = wintypes.BOOL
    k32.LocalFree.argtypes = [wintypes.HLOCAL]
    adv.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(_PVOID), _PVOID]
    adv.ConvertStringSecurityDescriptorToSecurityDescriptorW.restype = wintypes.BOOL
    return ntdll, k32, adv


_NTDLL, _K32, _ADV = _load()


FileIdentity = tuple  # (volume_serial: int, file_id: bytes[16])


# --- low-level handle queries ----------------------------------------------
def _valid(handle: int | None) -> bool:
    return handle not in (None, 0, _INVALID_HANDLE)


def _close(handle: int | None) -> None:
    if _valid(handle):
        _K32.CloseHandle(wintypes.HANDLE(handle))


def handle_identity(handle: int) -> FileIdentity:
    """Return ``(volume_serial, 16-byte file id)`` for an open handle, or raise."""
    info = _FILE_ID_INFO()
    if not _K32.GetFileInformationByHandleEx(wintypes.HANDLE(handle), _FILE_ID_INFO_CLASS,
                                             ctypes.byref(info), ctypes.sizeof(info)):
        raise WinFsError("file identity could not be read")
    return (int(info.VolumeSerialNumber), bytes(info.FileId.Identifier))


def handle_is_reparse_point(handle: int) -> bool:
    info = _BY_HANDLE_FILE_INFORMATION()
    if not _K32.GetFileInformationByHandle(wintypes.HANDLE(handle), ctypes.byref(info)):
        raise WinFsError("file attributes could not be read")
    return bool(info.dwFileAttributes & _FILE_ATTRIBUTE_REPARSE_POINT)


def handle_final_path(handle: int) -> str:
    """Canonical path of the object a handle refers to (``\\\\?\\`` form)."""
    length = _K32.GetFinalPathNameByHandleW(wintypes.HANDLE(handle), None, 0, 0)
    if not length:
        raise WinFsError("final path could not be resolved")
    buffer = ctypes.create_unicode_buffer(length)
    written = _K32.GetFinalPathNameByHandleW(wintypes.HANDLE(handle), buffer, length, 0)
    if not written or written >= length:
        raise WinFsError("final path could not be resolved")
    return buffer.value


def handle_filesystem(handle: int) -> str:
    name = ctypes.create_unicode_buffer(64)
    if not _K32.GetVolumeInformationByHandleW(wintypes.HANDLE(handle), None, 0, None, None, None,
                                              name, ctypes.sizeof(name) // ctypes.sizeof(ctypes.c_wchar)):
        raise WinFsError("volume filesystem could not be determined")
    return name.value


def _open_directory_handle(path: str) -> int:
    """Open an existing directory without following a final-component reparse point."""
    handle = _K32.CreateFileW(path, _GENERIC_READ, _SHARE_READ, None, _OPEN_EXISTING,
                              _FILE_FLAG_BACKUP_SEMANTICS | _FILE_FLAG_OPEN_REPARSE_POINT, None)
    if not _valid(handle):
        raise WinFsError("directory could not be opened")
    return handle


def path_identity(path: Path) -> FileIdentity:
    """Identity of whatever the *path* resolves to right now (reparse-aware).

    Opened without following a final-component reparse point, so a junction put in
    place of the final component is seen as its own (different) object; a junction
    in an ancestor still redirects the resolution and yields a different identity.
    Comparing this with a held handle's identity detects directory substitution.
    """
    handle = _open_directory_handle(str(path))
    try:
        return handle_identity(handle)
    finally:
        _close(handle)


# --- supported-filesystem gate ----------------------------------------------
def assert_supported_staging_base(base: Path) -> None:
    """Fail closed unless ``base`` is a local NTFS directory that is not a reparse point.

    Rejects ReFS (unverified), FAT/exFAT, UNC/network and reparse-backed
    (e.g. OneDrive placeholder) roots. API availability alone is never treated as
    support.
    """
    try:
        resolved = str(base)
    except Exception:
        raise WinFsError("staging base path is invalid") from None
    if resolved.startswith("\\\\") or resolved.startswith("//"):
        raise WinFsError("staging base must be a local path")
    handle = _open_directory_handle(resolved)
    try:
        if handle_is_reparse_point(handle):
            raise WinFsError("staging base is a reparse point")
        final = handle_final_path(handle)
        if final.startswith("\\\\?\\UNC\\") or final.startswith("\\\\?\\\\"):
            raise WinFsError("staging base resolves to a network location")
        filesystem = handle_filesystem(handle)
        if filesystem not in _SUPPORTED_FILESYSTEMS:
            raise WinFsError("staging base filesystem is unsupported")
    finally:
        _close(handle)


# --- atomic create-and-hold -------------------------------------------------
@dataclass
class HeldDirectory:
    """A directory created atomically and held open to deny rename/removal.

    ``identity`` and ``final_path`` are captured at creation. While ``handle`` is
    held, no other handle can rename or remove the directory. Call :meth:`close`
    exactly once (``staged_models`` does this in its ``finally``).
    """
    path: Path
    handle: int
    identity: FileIdentity
    final_path: str
    _closed: bool = False

    def verify_identity(self) -> None:
        """Re-assert that the directory has not been swapped: not a reparse point,
        the handle's live identity and final path are unchanged, and the *path*
        still resolves to the same filesystem object the handle holds."""
        if self._closed:
            raise WinFsError("directory handle already closed")
        if handle_is_reparse_point(self.handle):
            raise WinFsError("staged directory became a reparse point")
        if handle_identity(self.handle) != self.identity:
            raise WinFsError("staged directory identity changed")
        if handle_final_path(self.handle) != self.final_path:
            raise WinFsError("staged directory path changed")
        if path_identity(self.path) != self.identity:
            raise WinFsError("staged directory path no longer resolves to the held object")

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            _close(self.handle)


def _security_descriptor(sddl: str) -> _PVOID:
    descriptor = _PVOID()
    if not _ADV.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, 1, ctypes.byref(descriptor), None):
        raise WinFsError("private staging permissions could not be prepared")
    return descriptor


def create_private_directory(path: Path, sddl: str) -> HeldDirectory:
    """Atomically create ``path`` as a directory, apply ``sddl``, and hold it open.

    Fails closed on collision, access denied, missing parent, unsupported
    filesystem, or any unexpected native result, leaking no handle.
    """
    descriptor = _security_descriptor(sddl)
    nt_path = "\\??\\" + os.fspath(path)
    name_buffer = ctypes.create_unicode_buffer(nt_path)
    length = len(nt_path) * ctypes.sizeof(ctypes.c_wchar)
    unicode_name = _UNICODE_STRING(length, length + ctypes.sizeof(ctypes.c_wchar),
                                   ctypes.cast(name_buffer, wintypes.LPWSTR))
    attributes = _OBJECT_ATTRIBUTES(ctypes.sizeof(_OBJECT_ATTRIBUTES), None,
                                    ctypes.pointer(unicode_name), _OBJ_CASE_INSENSITIVE, descriptor, None)
    handle = wintypes.HANDLE()
    status_block = _IO_STATUS_BLOCK()
    try:
        status = _NTDLL.NtCreateFile(
            ctypes.byref(handle), _DIR_ACCESS, ctypes.byref(attributes), ctypes.byref(status_block),
            None, _FILE_ATTRIBUTE_NORMAL, _SHARE_READ, _FILE_CREATE,
            _FILE_DIRECTORY_FILE | _FILE_OPEN_REPARSE_POINT | _FILE_SYNCHRONOUS_IO_NONALERT, None, 0)
    finally:
        _K32.LocalFree(descriptor)
    if (status & 0xFFFFFFFF) != _STATUS_SUCCESS:
        # Translate to a Win32 error for a generic, path-free diagnostic.
        dos = _NTDLL.RtlNtStatusToDosError(ctypes.c_long(status))
        raise WinFsError(f"atomic directory creation failed (win32 error {dos})")
    raw = handle.value
    if not _valid(raw):
        raise WinFsError("atomic directory creation returned no handle")
    try:
        if status_block.Information != _FILE_CREATED:
            raise WinFsError("atomic directory creation did not create a new directory")
        if handle_is_reparse_point(raw):
            raise WinFsError("atomically created directory is a reparse point")
        identity = handle_identity(raw)
        final_path = handle_final_path(raw)
        if handle_filesystem(raw) not in _SUPPORTED_FILESYSTEMS:
            raise WinFsError("staging filesystem is unsupported")
    except BaseException:
        _close(raw)
        raise
    return HeldDirectory(Path(path), raw, identity, final_path)
