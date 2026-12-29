"""M-D: inherited-handle discipline for the OCR worker.

The worker accepts only the exact handles the broker is authorized to pass
(``WorkerStartupConfig.inherited_handles``) and adopts nothing else. For each
expected handle it checks:

* the handle value matches an authorized spec (no stray adoption),
* the handle is currently valid (``GetHandleInformation`` succeeds),
* the handle names a pipe (``GetFileType`` == ``FILE_TYPE_PIPE``),
* no role or handle value is duplicated or missing.

Direction/access is taken from the authorized spec and used accordingly. **A
worker-side check cannot prove a handle was inherited exactly from the broker and
nowhere else, nor prove its granted access by introspection alone.** Proving exact
inheritance is the broker's job (M-E, via ``STARTUPINFOEX`` +
``PROC_THREAD_ATTRIBUTE_HANDLE_LIST`` and ``bInheritHandles=FALSE``); that is an
explicit, documented proof obligation, not something this module pretends to
settle. Enumerating and adopting arbitrary inherited handles is never done.

``HandleRegistry`` tracks ownership so every owned handle is closed on every exit
path (normal or exceptional), and unused ends are closed immediately.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes

_FILE_TYPE_PIPE = 0x0003
_FILE_TYPE_UNKNOWN = 0x0000


class HandleError(ValueError):
    """An inherited handle failed validation. Messages carry no secrets/paths."""


def _k32():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.GetHandleInformation.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k.GetHandleInformation.restype = wintypes.BOOL
    k.GetFileType.argtypes = [wintypes.HANDLE]
    k.GetFileType.restype = wintypes.DWORD
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    k.CloseHandle.restype = wintypes.BOOL
    return k


_K32 = _k32()


def handle_is_valid(handle: int) -> bool:
    flags = wintypes.DWORD()
    return bool(_K32.GetHandleInformation(wintypes.HANDLE(handle), ctypes.byref(flags)))


def handle_file_type(handle: int) -> int:
    return int(_K32.GetFileType(wintypes.HANDLE(handle)))


def _close(handle: int) -> None:
    if handle:
        _K32.CloseHandle(wintypes.HANDLE(handle))


class HandleRegistry:
    """Explicit ownership tracker; ``close_all`` is idempotent and total."""

    def __init__(self):
        self._owned: dict[str, int] = {}

    def adopt(self, role: str, handle: int) -> None:
        if role in self._owned:
            raise HandleError("handle role already owned")
        self._owned[role] = handle

    def get(self, role: str) -> int:
        return self._owned[role]

    def release(self, role: str) -> int:
        """Stop owning a handle (caller takes responsibility) and return it."""
        return self._owned.pop(role)

    def close(self, role: str) -> None:
        handle = self._owned.pop(role, 0)
        _close(handle)

    def close_all(self) -> None:
        while self._owned:
            _, handle = self._owned.popitem()
            _close(handle)

    @property
    def roles(self) -> tuple[str, ...]:
        return tuple(self._owned)


def validate_inherited_handles(specs: dict, provided: dict) -> HandleRegistry:
    """Validate the handles actually provided against the authorized specs.

    ``specs``: ``{role: InheritedHandleSpec}`` from the startup config.
    ``provided``: ``{role: handle_int}`` the worker was actually given.
    Returns a :class:`HandleRegistry` owning exactly the authorized handles. On any
    failure, nothing is adopted (the caller's provided handles are left untouched).
    """
    if set(provided) != set(specs):
        raise HandleError("provided handles do not match the authorized roles")
    seen_values: set[int] = set()
    registry = HandleRegistry()
    for role, spec in specs.items():
        handle = provided[role]
        if type(handle) is not int or handle <= 0:
            raise HandleError("invalid handle value")
        if handle != spec.handle:
            raise HandleError("provided handle is not the authorized handle for its role")
        if handle in seen_values:
            raise HandleError("duplicate handle value")
        seen_values.add(handle)
        if not handle_is_valid(handle):
            raise HandleError("inherited handle is not valid")
        if handle_file_type(handle) != _FILE_TYPE_PIPE:
            raise HandleError("inherited handle is not a pipe")
        registry.adopt(role, handle)
    return registry
