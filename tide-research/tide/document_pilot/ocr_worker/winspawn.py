"""M-E: create a worker process with *restricted* handle inheritance.

Verified authoritative contract (empirically, this machine, M-E bring-up):

* ``PROC_THREAD_ATTRIBUTE_HANDLE_LIST`` + ``bInheritHandles = TRUE`` inherits
  **exactly** the listed handles; an unrelated inheritable "sentinel" handle is
  NOT inherited (restriction proven).
* ``bInheritHandles = FALSE`` with a handle list makes ``CreateProcessW`` fail with
  ERROR_INVALID_PARAMETER (87). So the list REQUIRES ``TRUE`` — this supersedes the
  M-D note that assumed FALSE. The list, not FALSE, is what confines inheritance.
* Struct sizes on x64: STARTUPINFOEXW=112, STARTUPINFOW=104, PROCESS_INFORMATION=24.

Handle values are preserved across inheritance (the child sees the same numeric
value), so the broker passes those values to the child, but never treats a handle
number as proof of identity — the worker re-validates each handle (M-D
``worker_handles``), and the data/control peer identity is proven by SID (M-C).

Ownership/lifetime: the caller owns the returned process and thread handles and
must close them. The inheritable child-side handle copies are the caller's to close
after ``CreateProcessW`` returns (they have already been inherited); this module
never closes handles it did not create. On failure the attribute list and any
created process handles are cleaned up before raising.

M-G.2: an optional primary ``token`` routes creation through ``CreateProcessAsUserW``
(advapi32) instead of ``CreateProcessW`` so the worker runs under a *distinct*
account. The argument shape is identical bar the leading token, so the STARTUPINFOEXW
+ ``PROC_THREAD_ATTRIBUTE_HANDLE_LIST`` + ``bInheritHandles=TRUE`` + ``CREATE_SUSPENDED``
guarantees are preserved exactly. ``CreateProcessAsUserW`` runs in the caller's
context (unlike ``CreateProcessWithTokenW``/``CreateProcessWithLogonW`` via seclogon),
which is why handle inheritance is honored; it requires the caller to hold
``SeAssignPrimaryTokenPrivilege`` + ``SeIncreaseQuotaPrivilege``. Minting/validating
the token and closing it are the caller's concern (see ``token_launch``); this module
only chooses the creation API. With ``token is None`` the path is byte-for-byte the
pre-M-G.2 ``CreateProcessW`` behavior.
"""
from __future__ import annotations

from dataclasses import dataclass
import ctypes
from ctypes import wintypes

_LPVOID = wintypes.LPVOID
_SIZE_T = ctypes.c_size_t

_EXTENDED_STARTUPINFO_PRESENT = 0x00080000
_CREATE_SUSPENDED = 0x00000004
_CREATE_UNICODE_ENVIRONMENT = 0x00000400
_CREATE_NO_WINDOW = 0x08000000
_PROC_THREAD_ATTRIBUTE_HANDLE_LIST = 0x00020002
_HANDLE_FLAG_INHERIT = 0x00000001
_INVALID = ctypes.c_void_p(-1).value
_STILL_ACTIVE = 259


class SpawnError(OSError):
    """Worker process creation failed. Messages carry no secrets/paths."""


class _STARTUPINFOW(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR), ("lpDesktop", wintypes.LPWSTR),
                ("lpTitle", wintypes.LPWSTR), ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
                ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD), ("dwXCountChars", wintypes.DWORD),
                ("dwYCountChars", wintypes.DWORD), ("dwFillAttribute", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD),
                ("lpReserved2", ctypes.POINTER(ctypes.c_byte)), ("hStdInput", wintypes.HANDLE),
                ("hStdOutput", wintypes.HANDLE), ("hStdError", wintypes.HANDLE)]


class _STARTUPINFOEXW(ctypes.Structure):
    _fields_ = [("StartupInfo", _STARTUPINFOW), ("lpAttributeList", _LPVOID)]


class _PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE),
                ("dwProcessId", wintypes.DWORD), ("dwThreadId", wintypes.DWORD)]


def _load():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    k.InitializeProcThreadAttributeList.argtypes = [_LPVOID, wintypes.DWORD, wintypes.DWORD,
                                                    ctypes.POINTER(_SIZE_T)]
    k.InitializeProcThreadAttributeList.restype = wintypes.BOOL
    k.UpdateProcThreadAttribute.argtypes = [_LPVOID, wintypes.DWORD, ctypes.c_void_p, _LPVOID, _SIZE_T,
                                            _LPVOID, ctypes.POINTER(_SIZE_T)]
    k.UpdateProcThreadAttribute.restype = wintypes.BOOL
    k.DeleteProcThreadAttributeList.argtypes = [_LPVOID]
    k.CreateProcessW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, _LPVOID, _LPVOID, wintypes.BOOL,
                                 wintypes.DWORD, _LPVOID, wintypes.LPCWSTR,
                                 ctypes.POINTER(_STARTUPINFOEXW), ctypes.POINTER(_PROCESS_INFORMATION)]
    k.CreateProcessW.restype = wintypes.BOOL
    k.ResumeThread.argtypes = [wintypes.HANDLE]
    k.ResumeThread.restype = wintypes.DWORD
    k.SetHandleInformation.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD]
    k.SetHandleInformation.restype = wintypes.BOOL
    k.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k.GetExitCodeProcess.restype = wintypes.BOOL
    k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k.WaitForSingleObject.restype = wintypes.DWORD
    k.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    adv.CreateProcessAsUserW.argtypes = [
        wintypes.HANDLE, wintypes.LPCWSTR, wintypes.LPWSTR, _LPVOID, _LPVOID, wintypes.BOOL,
        wintypes.DWORD, _LPVOID, wintypes.LPCWSTR,
        ctypes.POINTER(_STARTUPINFOEXW), ctypes.POINTER(_PROCESS_INFORMATION)]
    adv.CreateProcessAsUserW.restype = wintypes.BOOL
    return k, adv


_K32, _ADV = _load()


@dataclass
class SpawnedProcess:
    process_handle: int
    thread_handle: int
    pid: int
    _resumed: bool = False
    _closed: bool = False

    def resume(self) -> None:
        if self._resumed:
            return
        if _K32.ResumeThread(wintypes.HANDLE(self.thread_handle)) == 0xFFFFFFFF:
            raise SpawnError("worker main thread could not be resumed")
        self._resumed = True

    def is_running(self) -> bool:
        code = wintypes.DWORD()
        if not _K32.GetExitCodeProcess(wintypes.HANDLE(self.process_handle), ctypes.byref(code)):
            return False
        return code.value == _STILL_ACTIVE

    def exit_code(self):
        code = wintypes.DWORD()
        if not _K32.GetExitCodeProcess(wintypes.HANDLE(self.process_handle), ctypes.byref(code)):
            return None
        return None if code.value == _STILL_ACTIVE else code.value

    def wait(self, timeout_ms: int) -> bool:
        """True if the process exited within the timeout."""
        return _K32.WaitForSingleObject(wintypes.HANDLE(self.process_handle), timeout_ms) == 0

    def terminate(self, exit_code: int = 1) -> None:
        if not self._closed:
            _K32.TerminateProcess(wintypes.HANDLE(self.process_handle), exit_code)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for h in (self.thread_handle, self.process_handle):
            if h:
                _K32.CloseHandle(wintypes.HANDLE(h))


def set_inheritable(handle: int, inheritable: bool) -> None:
    flag = _HANDLE_FLAG_INHERIT if inheritable else 0
    if not _K32.SetHandleInformation(wintypes.HANDLE(handle), _HANDLE_FLAG_INHERIT, flag):
        raise SpawnError("handle inheritance flag could not be set")


def spawn_with_handles(command_line: str, inherit_handles, *, suspended: bool = True,
                       env: dict | None = None, cwd: str | None = None,
                       token: int | None = None) -> SpawnedProcess:
    """Create a process inheriting EXACTLY ``inherit_handles`` (a list of handle ints).

    bInheritHandles is TRUE (required by the handle-list contract); the list confines
    inheritance to those handles. The process starts suspended by default so the
    caller can assign it to a Job Object before it runs any code.

    If ``token`` is a primary logon token, the process is created with
    ``CreateProcessAsUserW`` under that token's identity; otherwise with
    ``CreateProcessW`` under the caller's identity (unchanged pre-M-G.2 behavior).
    Everything else — handle-list attribute, suspended start, flags, env, cwd — is
    identical on both paths, so exact-inheritance holds across the identity boundary.
    """
    handles = [int(h) for h in inherit_handles]
    if not handles:
        raise SpawnError("a non-empty handle list is required")
    for h in handles:
        set_inheritable(h, True)

    size = _SIZE_T(0)
    _K32.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
    buffer = (ctypes.c_byte * size.value)()
    attr = ctypes.cast(buffer, _LPVOID)
    if not _K32.InitializeProcThreadAttributeList(attr, 1, 0, ctypes.byref(size)):
        raise SpawnError("proc-thread attribute list could not be initialized")
    try:
        handle_array = (wintypes.HANDLE * len(handles))(*[wintypes.HANDLE(h) for h in handles])
        if not _K32.UpdateProcThreadAttribute(
                attr, 0, ctypes.c_void_p(_PROC_THREAD_ATTRIBUTE_HANDLE_LIST),
                handle_array, ctypes.sizeof(handle_array), None, None):
            raise SpawnError("handle list attribute could not be set")

        startup = _STARTUPINFOEXW()
        startup.StartupInfo.cb = ctypes.sizeof(_STARTUPINFOEXW)
        startup.lpAttributeList = attr
        info = _PROCESS_INFORMATION()

        flags = _EXTENDED_STARTUPINFO_PRESENT | _CREATE_NO_WINDOW
        if suspended:
            flags |= _CREATE_SUSPENDED
        env_buf = None
        if env is not None:
            block = "".join(f"{k}={v}\0" for k, v in env.items()) + "\0"
            env_buf = ctypes.create_unicode_buffer(block)
            flags |= _CREATE_UNICODE_ENVIRONMENT

        cmd_buf = ctypes.create_unicode_buffer(command_line)
        if token is None:
            ok = _K32.CreateProcessW(None, cmd_buf, None, None, True, flags, env_buf, cwd,
                                     ctypes.byref(startup), ctypes.byref(info))
        else:
            ok = _ADV.CreateProcessAsUserW(wintypes.HANDLE(int(token)), None, cmd_buf, None, None, True,
                                           flags, env_buf, cwd, ctypes.byref(startup), ctypes.byref(info))
        if not ok:
            raise SpawnError(f"worker process could not be created (win32 error {ctypes.get_last_error()})")
        return SpawnedProcess(process_handle=info.hProcess, thread_handle=info.hThread, pid=info.dwProcessId,
                              _resumed=not suspended)
    finally:
        _K32.DeleteProcThreadAttributeList(attr)
