"""M-C: Windows IPC transport primitives implementing the M-B protocol.

This layer is independent of broker/worker orchestration: it provides named-pipe
servers/clients, anonymous-pipe pairs, peer-SID inspection, impersonation with
guaranteed revert, and framed send/recv that drives the M-B ``protocol`` module.
It does NOT create processes, manage Job Objects, load models or run OCR.

Native constants and structure layouts were verified empirically on this Windows
machine during M-C bring-up (named-pipe create/connect, ``FILE_FLAG_FIRST_PIPE_INSTANCE``
collision = Win32 error 5, ``ConnectNamedPipe`` success/``ERROR_PIPE_CONNECTED``,
``GetNamedPipeClientProcessId`` + process-token SID, ``ImpersonateNamedPipeClient``
+ ``OpenThreadToken`` + ``RevertToSelf``, ``CreatePipe`` + ``SetHandleInformation``);
see docs/m1-9-5d2-m-c-windows-ipc.md for the verification basis.

Security model (see the doc for detail):

* **Peer SID verification is primary via the peer *process* token**
  (``GetNamedPipeClientProcessId`` / ``GetNamedPipeServerProcessId`` ->
  ``OpenProcess`` -> ``OpenProcessToken`` -> ``TokenUser``). This does not depend
  on the client's chosen impersonation level, so a client cannot evade it by
  connecting at anonymous level.
* **Impersonation is secondary** and only yields a usable identity if the client
  grants at least ``SecurityIdentification``. :func:`impersonate_client` always
  reverts, even on exception.
* A pipe DACL alone does **not** prove peer identity; the SID check does.
* **Protocol-level nonce validation (M-B) is not a substitute for OS SID
  authentication.** Both are required by later milestones.
"""
from __future__ import annotations

from collections import deque
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import secrets
import threading as _threading

from . import protocol

# --- verified constants -----------------------------------------------------
CONTROL_PIPE_NAME = r"\\.\pipe\ekos-ocr-control"
_DATA_PIPE_PREFIX = r"\\.\pipe\ekos-ocr-data-"

_PIPE_ACCESS_DUPLEX = 0x00000003
_FILE_FLAG_FIRST_PIPE_INSTANCE = 0x00080000
_PIPE_TYPE_BYTE = 0x00000000
_PIPE_READMODE_BYTE = 0x00000000
_PIPE_WAIT = 0x00000000
_PIPE_REJECT_REMOTE_CLIENTS = 0x00000008
_PIPE_UNLIMITED_INSTANCES = 255

_GENERIC_READ = 0x80000000
_GENERIC_WRITE = 0x40000000
_OPEN_EXISTING = 3
_SECURITY_SQOS_PRESENT = 0x00100000
_SECURITY_IDENTIFICATION = 0x00010000
_SECURITY_IMPERSONATION = 0x00020000

_TOKEN_QUERY = 0x0008
_TOKEN_USER_CLASS = 1
_TOKEN_TYPE_CLASS = 8          # TOKEN_INFORMATION_CLASS.TokenType
_TOKEN_PRIMARY = 1            # TOKEN_TYPE.TokenPrimary (2 == TokenImpersonation)
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_HANDLE_FLAG_INHERIT = 0x00000001

_ERROR_FILE_NOT_FOUND = 2
_ERROR_ACCESS_DENIED = 5
_ERROR_BROKEN_PIPE = 109
_ERROR_PIPE_BUSY = 231
_ERROR_NO_DATA = 232
_ERROR_PIPE_NOT_CONNECTED = 233
_ERROR_ALREADY_EXISTS = 183
_ERROR_PIPE_CONNECTED = 535
_ERROR_NO_TOKEN = 1008

_INVALID_HANDLE = ctypes.c_void_p(-1).value
_READ_CHUNK = 64 * 1024
# Default control-pipe DACL grants the owner and SYSTEM only; production callers
# pass the explicit {TIDE SID, broker SID} set.
_SDDL_SYSTEM_ACE = "(A;;FA;;;SY)"


class Win32Error(OSError):
    """A native transport call failed; messages never contain paths or secrets."""


class PipeEOF(Win32Error):
    """The peer closed the pipe with no partial frame pending."""


class PipeTruncated(Win32Error):
    """The pipe closed mid-frame (a partial frame was buffered)."""


class BrokenPipe(Win32Error):
    """A write failed because the peer is gone."""


# --- structures -------------------------------------------------------------
_PVOID = ctypes.c_void_p


class _SECURITY_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("nLength", wintypes.DWORD), ("lpSecurityDescriptor", _PVOID),
                ("bInheritHandle", wintypes.BOOL)]


class _SID_AND_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Sid", _PVOID), ("Attributes", wintypes.DWORD)]


class _TOKEN_USER(ctypes.Structure):
    _fields_ = [("User", _SID_AND_ATTRIBUTES)]


def _load():
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    k32.CreateNamedPipeW.restype = wintypes.HANDLE
    k32.CreateNamedPipeW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                                     wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, _PVOID]
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, _PVOID,
                                wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    k32.ConnectNamedPipe.argtypes = [wintypes.HANDLE, _PVOID]
    k32.ConnectNamedPipe.restype = wintypes.BOOL
    k32.DisconnectNamedPipe.argtypes = [wintypes.HANDLE]
    k32.GetNamedPipeClientProcessId.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.ULONG)]
    k32.GetNamedPipeClientProcessId.restype = wintypes.BOOL
    k32.GetNamedPipeServerProcessId.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.ULONG)]
    k32.GetNamedPipeServerProcessId.restype = wintypes.BOOL
    k32.WriteFile.argtypes = [wintypes.HANDLE, _PVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), _PVOID]
    k32.WriteFile.restype = wintypes.BOOL
    k32.ReadFile.argtypes = [wintypes.HANDLE, _PVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), _PVOID]
    k32.ReadFile.restype = wintypes.BOOL
    k32.FlushFileBuffers.argtypes = [wintypes.HANDLE]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CreatePipe.argtypes = [ctypes.POINTER(wintypes.HANDLE), ctypes.POINTER(wintypes.HANDLE), _PVOID, wintypes.DWORD]
    k32.CreatePipe.restype = wintypes.BOOL
    k32.SetHandleInformation.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD]
    k32.SetHandleInformation.restype = wintypes.BOOL
    k32.GetHandleInformation.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k32.GetHandleInformation.restype = wintypes.BOOL
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    k32.GetCurrentThread.restype = wintypes.HANDLE
    k32.LocalFree.argtypes = [wintypes.HLOCAL]
    adv.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    adv.OpenProcessToken.restype = wintypes.BOOL
    adv.OpenThreadToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, ctypes.POINTER(wintypes.HANDLE)]
    adv.OpenThreadToken.restype = wintypes.BOOL
    adv.ImpersonateNamedPipeClient.argtypes = [wintypes.HANDLE]
    adv.ImpersonateNamedPipeClient.restype = wintypes.BOOL
    adv.RevertToSelf.restype = wintypes.BOOL
    adv.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, _PVOID, wintypes.DWORD,
                                        ctypes.POINTER(wintypes.DWORD)]
    adv.GetTokenInformation.restype = wintypes.BOOL
    adv.ConvertSidToStringSidW.argtypes = [_PVOID, ctypes.POINTER(wintypes.LPWSTR)]
    adv.ConvertSidToStringSidW.restype = wintypes.BOOL
    adv.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(_PVOID), _PVOID]
    adv.ConvertStringSecurityDescriptorToSecurityDescriptorW.restype = wintypes.BOOL
    adv.LookupAccountNameW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, _PVOID, ctypes.POINTER(wintypes.DWORD),
                                       wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD), _PVOID]
    adv.LookupAccountNameW.restype = wintypes.BOOL
    return k32, adv


_K32, _ADV = _load()


# --- handle helpers ---------------------------------------------------------
def _valid(handle) -> bool:
    return handle not in (None, 0, _INVALID_HANDLE)


def _close(handle) -> None:
    if _valid(handle):
        _K32.CloseHandle(wintypes.HANDLE(handle))


def _last_error() -> int:
    return ctypes.get_last_error()


# --- SID / token ------------------------------------------------------------
def _token_sid(token: int) -> str:
    size = wintypes.DWORD()
    _ADV.GetTokenInformation(wintypes.HANDLE(token), _TOKEN_USER_CLASS, None, 0, ctypes.byref(size))
    buffer = (ctypes.c_byte * size.value)()
    if not _ADV.GetTokenInformation(wintypes.HANDLE(token), _TOKEN_USER_CLASS, buffer, size.value,
                                    ctypes.byref(size)):
        raise Win32Error("token user could not be read")
    token_user = ctypes.cast(buffer, ctypes.POINTER(_TOKEN_USER)).contents
    string_sid = wintypes.LPWSTR()
    if not _ADV.ConvertSidToStringSidW(token_user.User.Sid, ctypes.byref(string_sid)):
        raise Win32Error("SID could not be converted")
    try:
        return string_sid.value
    finally:
        _K32.LocalFree(string_sid)


def current_user_sid() -> str:
    """String SID of the account this process runs as."""
    token = wintypes.HANDLE()
    if not _ADV.OpenProcessToken(_K32.GetCurrentProcess(), _TOKEN_QUERY, ctypes.byref(token)):
        raise Win32Error("process token could not be opened")
    try:
        return _token_sid(token.value)
    finally:
        _close(token.value)


def _process_sid(pid: int) -> str:
    process = _K32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not _valid(process):
        raise Win32Error("peer process could not be opened")
    token = wintypes.HANDLE()
    try:
        if not _ADV.OpenProcessToken(process, _TOKEN_QUERY, ctypes.byref(token)):
            raise Win32Error("peer process token could not be opened")
        try:
            return _token_sid(token.value)
        finally:
            _close(token.value)
    finally:
        _close(process)


def process_token_sid(process_handle: int) -> str:
    """String SID of the user of a process identified by an *already-open* handle.

    Companion to :func:`_process_sid` (which opens by pid): M-G's broker already owns
    the worker process handle returned by ``CreateProcessAsUserW`` and validates the
    child's identity directly from that handle — ``OpenProcessToken(TOKEN_QUERY)`` ->
    ``TokenUser`` — before resuming it. This reads the OS-held token, never any
    attacker- or payload-supplied value.
    """
    token = wintypes.HANDLE()
    if not _ADV.OpenProcessToken(wintypes.HANDLE(process_handle), _TOKEN_QUERY, ctypes.byref(token)):
        raise Win32Error("process token could not be opened")
    try:
        return _token_sid(token.value)
    finally:
        _close(token.value)


def token_user_sid(token_handle: int) -> str:
    """String SID of a token's user (``TokenUser``). The caller owns the handle."""
    return _token_sid(token_handle)


def token_is_primary(token_handle: int) -> bool:
    """True iff the token is a *primary* token (``TokenType == TokenPrimary``).

    A worker logon token must be primary to drive ``CreateProcessAsUserW``; an
    impersonation token is rejected by the caller (fail closed).
    """
    value = wintypes.DWORD()
    size = wintypes.DWORD()
    if not _ADV.GetTokenInformation(wintypes.HANDLE(token_handle), _TOKEN_TYPE_CLASS,
                                    ctypes.byref(value), ctypes.sizeof(value), ctypes.byref(size)):
        raise Win32Error("token type could not be read")
    return value.value == _TOKEN_PRIMARY


def account_sid(account: str) -> str:
    """Resolve an account name (e.g. a service account) to a string SID.

    Used by later milestones to build pipe DACLs for the broker/worker accounts.
    """
    sid_size = wintypes.DWORD(0)
    domain_size = wintypes.DWORD(0)
    use = wintypes.DWORD()
    _ADV.LookupAccountNameW(None, account, None, ctypes.byref(sid_size), None, ctypes.byref(domain_size),
                            ctypes.byref(use))
    if sid_size.value == 0:
        raise Win32Error("account could not be resolved")
    sid_buffer = (ctypes.c_byte * sid_size.value)()
    domain_buffer = ctypes.create_unicode_buffer(domain_size.value)
    if not _ADV.LookupAccountNameW(None, account, sid_buffer, ctypes.byref(sid_size),
                                   domain_buffer, ctypes.byref(domain_size), ctypes.byref(use)):
        raise Win32Error("account could not be resolved")
    string_sid = wintypes.LPWSTR()
    if not _ADV.ConvertSidToStringSidW(sid_buffer, ctypes.byref(string_sid)):
        raise Win32Error("SID could not be converted")
    try:
        return string_sid.value
    finally:
        _K32.LocalFree(string_sid)


def sids_equal(left: str, right: str) -> bool:
    """Case-insensitive string-SID comparison (string SIDs are canonical).

    An empty or missing SID is never equal to anything, **including another empty SID**:
    two *unknown* identities must not compare as the *same* identity. No current caller
    can reach that case (the observed side always comes from a live process token), so
    this is defence in depth against a future caller that compares two unset values and
    reads "equal" as "authorized" (M-G audit finding D8).
    """
    if not (isinstance(left, str) and isinstance(right, str)):
        return False
    if not left or not right:
        return False
    return left.upper() == right.upper()


# --- DACL -------------------------------------------------------------------
def build_pipe_sddl(allowed_sids: Iterable[str]) -> str:
    """Protected DACL granting read+write to each allowed SID and full to SYSTEM.

    Nothing is inherited (``D:P``) and no other account is granted access.
    """
    allowed = [sid for sid in allowed_sids]
    if not allowed or not all(isinstance(sid, str) and sid.startswith("S-") for sid in allowed):
        raise Win32Error("invalid SID in pipe DACL")
    aces = "".join(f"(A;;FRFW;;;{sid})" for sid in allowed)
    return "D:P" + aces + _SDDL_SYSTEM_ACE


@contextmanager
def _security_attributes(sddl: str, *, inherit: bool = False):
    descriptor = _PVOID()
    if not _ADV.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, 1, ctypes.byref(descriptor), None):
        raise Win32Error("pipe security descriptor could not be prepared")
    try:
        attributes = _SECURITY_ATTRIBUTES(ctypes.sizeof(_SECURITY_ATTRIBUTES), descriptor, inherit)
        yield attributes
    finally:
        _K32.LocalFree(descriptor)


# --- framed transport over one connected handle -----------------------------
class FramedTransport:
    """Framed send/recv over one connected pipe handle, driving the M-B protocol.

    Owns the handle. Partial reads/writes are handled; one pipe read is never
    assumed to be one frame. EOF, truncation and broken-pipe are surfaced
    explicitly; there is no silent reconnect or replay.
    """

    def __init__(self, handle: int, *, channel, limits: protocol.Limits = protocol.DEFAULT_LIMITS,
                 owns_handle: bool = True):
        self._handle = handle
        self._channel = protocol.Channel(channel)
        self._limits = limits
        self._decoder = protocol.FrameDecoder(limits)
        self._ready: deque = deque()   # complete frames decoded but not yet returned
        self._owns = owns_handle
        self._closed = False

    def send(self, message: protocol.Message) -> None:
        data = protocol.encode_frame(message, self._limits)
        view = memoryview(data)
        written_total = 0
        while written_total < len(data):
            chunk = view[written_total:]
            written = wintypes.DWORD()
            ok = _K32.WriteFile(wintypes.HANDLE(self._handle), ctypes.c_char_p(bytes(chunk)), len(chunk),
                                ctypes.byref(written), None)
            if not ok:
                error = _last_error()
                if error in (_ERROR_BROKEN_PIPE, _ERROR_NO_DATA, _ERROR_PIPE_NOT_CONNECTED):
                    raise BrokenPipe("pipe closed during write")
                raise Win32Error("pipe write failed")
            if written.value == 0:
                raise BrokenPipe("pipe accepted no bytes")
            written_total += written.value

    def recv(self) -> protocol.Message:
        """Return the next validated message, or raise PipeEOF/PipeTruncated.

        Multiple frames arriving in one read are queued and returned one per call;
        a read that yields no complete frame triggers another read.
        """
        while not self._ready:
            chunk = self._read_chunk()
            if chunk is None:  # EOF
                if self._decoder.pending_bytes:
                    raise PipeTruncated("pipe closed mid-frame")
                raise PipeEOF("pipe closed by peer")
            self._ready.extend(self._decoder.feed(chunk))
        json_bytes, binary = self._ready.popleft()
        return protocol.decode_message(json_bytes, binary, channel=self._channel, limits=self._limits)

    def _read_chunk(self):
        buffer = ctypes.create_string_buffer(_READ_CHUNK)
        read = wintypes.DWORD()
        ok = _K32.ReadFile(wintypes.HANDLE(self._handle), buffer, _READ_CHUNK, ctypes.byref(read), None)
        if not ok:
            error = _last_error()
            if error in (_ERROR_BROKEN_PIPE, _ERROR_NO_DATA, _ERROR_PIPE_NOT_CONNECTED):
                return None
            raise Win32Error("pipe read failed")
        if read.value == 0:
            return None
        return buffer.raw[:read.value]

    @property
    def handle(self) -> int:
        return self._handle

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            if self._owns:
                _close(self._handle)


# --- named-pipe server / connection -----------------------------------------
class PipeConnection:
    """A single connected named-pipe endpoint (one session's worth of state).

    Each connection owns its handle and its own decoder, so concurrent sessions
    never share framing state. ``is_server`` selects which peer-id call is used.
    """

    def __init__(self, handle: int, *, is_server: bool, channel,
                 limits: protocol.Limits = protocol.DEFAULT_LIMITS):
        self._handle = handle
        self._is_server = is_server
        self.transport = FramedTransport(handle, channel=channel, limits=limits, owns_handle=False)

    def peer_pid(self) -> int:
        pid = wintypes.ULONG()
        call = _K32.GetNamedPipeClientProcessId if self._is_server else _K32.GetNamedPipeServerProcessId
        if not call(wintypes.HANDLE(self._handle), ctypes.byref(pid)):
            raise Win32Error("peer process id could not be read")
        return pid.value

    def peer_sid(self) -> str:
        """Authoritative peer SID via the peer *process* token (SQOS-independent)."""
        return _process_sid(self.peer_pid())

    def verify_peer_sid(self, allowed_sids: Iterable[str]) -> str:
        actual = self.peer_sid()
        if not any(sids_equal(actual, allowed) for allowed in allowed_sids):
            raise Win32Error("peer identity is not authorized")
        return actual

    @property
    def handle(self) -> int:
        return self._handle

    def disconnect(self, *, flush: bool = True) -> None:
        if self._is_server:
            # Flush first (default): DisconnectNamedPipe discards data still buffered
            # in the pipe that the client has not yet read. FlushFileBuffers blocks
            # until the client drains everything we have written, so a cooperative
            # peer still receives the final reply. With flush=False the flush is
            # skipped: FlushFileBuffers can block indefinitely against a stalled or
            # hostile client, so a bounded teardown (abort) forgoes delivery of
            # anything still buffered rather than block. See abort().
            if flush:
                _K32.FlushFileBuffers(wintypes.HANDLE(self._handle))
            _K32.DisconnectNamedPipe(wintypes.HANDLE(self._handle))

    def close(self, *, flush: bool = True) -> None:
        self.transport.close()
        self.disconnect(flush=flush)
        _close(self._handle)

    def abort(self) -> None:
        """Bounded teardown: close WITHOUT FlushFileBuffers.

        FlushFileBuffers blocks until the client drains buffered data; a stalled or
        hostile client could otherwise block teardown indefinitely (M-E demonstrated
        defect). abort() disconnects without waiting, so teardown is bounded; data
        still buffered to a non-draining peer is discarded. Normal cooperative
        close() still flushes, so ordinary message delivery is unchanged.
        """
        self.close(flush=False)


def _create_pipe_instance(name: str, sddl: str, *, first: bool, max_instances: int) -> int:
    open_mode = _PIPE_ACCESS_DUPLEX | (_FILE_FLAG_FIRST_PIPE_INSTANCE if first else 0)
    pipe_mode = _PIPE_TYPE_BYTE | _PIPE_READMODE_BYTE | _PIPE_WAIT | _PIPE_REJECT_REMOTE_CLIENTS
    with _security_attributes(sddl) as attributes:
        handle = _K32.CreateNamedPipeW(name, open_mode, pipe_mode, max_instances,
                                       _READ_CHUNK, _READ_CHUNK, 0, ctypes.byref(attributes))
    if not _valid(handle):
        error = _last_error()
        if first and error in (_ERROR_ACCESS_DENIED, _ERROR_ALREADY_EXISTS):
            raise Win32Error("pipe name already in use (first-instance collision)")
        raise Win32Error("named pipe could not be created")
    return handle


class NamedPipeListener:
    """Server-side listener that accepts one client per :meth:`accept`.

    The first instance is created with ``FILE_FLAG_FIRST_PIPE_INSTANCE`` (so a
    squatted name fails closed); subsequent instances are created on demand, each
    an isolated :class:`PipeConnection`. This is transport only -- it spawns no
    threads and holds no session logic.
    """

    def __init__(self, name: str, *, allowed_sids: Iterable[str], channel,
                 limits: protocol.Limits = protocol.DEFAULT_LIMITS, max_instances: int = _PIPE_UNLIMITED_INSTANCES):
        self._name = name
        self._sddl = build_pipe_sddl(allowed_sids)
        self._channel = protocol.Channel(channel)
        self._limits = limits
        self._max = max_instances
        self._first = True
        self._pending: int | None = None
        # Set once the pipe instance exists and is waiting for a client, so a caller
        # running accept() on another thread can publish readiness only after the
        # name is actually claimed (closes an announce-before-listening race).
        self._listening = _threading.Event()

    def wait_listening(self, timeout: float | None = None) -> bool:
        """Block until accept() has created the pipe instance (it is now listening)."""
        return self._listening.wait(timeout)

    def accept(self) -> PipeConnection:
        """Create the next instance, block until a client connects, return it."""
        handle = _create_pipe_instance(self._name, self._sddl, first=self._first, max_instances=self._max)
        self._first = False
        self._pending = handle
        self._listening.set()
        try:
            connected = _K32.ConnectNamedPipe(wintypes.HANDLE(handle), None)
            if not connected and _last_error() != _ERROR_PIPE_CONNECTED:
                raise Win32Error("client connection failed")
        except BaseException:
            _close(handle)
            self._pending = None
            raise
        self._pending = None
        return PipeConnection(handle, is_server=True, channel=self._channel, limits=self._limits)

    def close(self) -> None:
        if self._pending is not None:
            _close(self._pending)
            self._pending = None


def connect_pipe_client(name: str, *, channel, impersonation_level: int = _SECURITY_IDENTIFICATION,
                        limits: protocol.Limits = protocol.DEFAULT_LIMITS) -> PipeConnection:
    """Connect to a named pipe as a client.

    ``impersonation_level`` controls the Quality of Service the server may use if
    it impersonates (default: identification -- enough to read the client SID,
    not enough to act as the client).
    """
    flags = _SECURITY_SQOS_PRESENT | impersonation_level
    handle = _K32.CreateFileW(name, _GENERIC_READ | _GENERIC_WRITE, 0, None, _OPEN_EXISTING, flags, None)
    if not _valid(handle):
        error = _last_error()
        if error == _ERROR_FILE_NOT_FOUND:
            raise Win32Error("pipe server is not listening")
        if error == _ERROR_PIPE_BUSY:
            raise Win32Error("pipe server is busy")
        raise Win32Error("pipe client connection failed")
    return PipeConnection(handle, is_server=False, channel=channel, limits=limits)


# --- impersonation ----------------------------------------------------------
@contextmanager
def impersonate_client(connection: "PipeConnection | int") -> Iterator[str | None]:
    """Impersonate the connected client for the block, always reverting after.

    Yields the impersonated client's string SID, or ``None`` if the client granted
    only an anonymous-level token. ``RevertToSelf`` runs in ``finally`` even if the
    block raises, so impersonation never leaks out of the block. This is secondary
    to :meth:`PipeConnection.verify_peer_sid`, which does not need impersonation.
    """
    handle = connection.handle if isinstance(connection, PipeConnection) else connection
    if not _ADV.ImpersonateNamedPipeClient(wintypes.HANDLE(handle)):
        raise Win32Error("client impersonation failed")
    try:
        token = wintypes.HANDLE()
        if _ADV.OpenThreadToken(_K32.GetCurrentThread(), _TOKEN_QUERY, True, ctypes.byref(token)):
            try:
                yield _token_sid(token.value)
            finally:
                _close(token.value)
        else:
            if _last_error() not in (_ERROR_NO_TOKEN, 1347):  # 1347 = anonymous-level token
                raise Win32Error("client token could not be opened")
            yield None
    finally:
        if not _ADV.RevertToSelf():
            raise Win32Error("impersonation could not be reverted")


def is_impersonating() -> bool:
    """True if the current thread still carries an impersonation token."""
    token = wintypes.HANDLE()
    if _ADV.OpenThreadToken(_K32.GetCurrentThread(), _TOKEN_QUERY, True, ctypes.byref(token)):
        _close(token.value)
        return True
    return False


# --- anonymous pipes (channel 2 preparation) --------------------------------
class AnonymousPipe:
    """A broker-created anonymous pipe pair (read end, write end).

    Ownership: the creator owns both ends. After deciding which end a future child
    inherits, call :meth:`set_inheritable` per end and :meth:`close_read` /
    :meth:`close_write` to drop the end this process does not keep. Process spawning
    and handle inheritance into a child are a later milestone (M-E); M-C only
    prepares the handles and their inheritance flags.
    """

    def __init__(self, read_handle: int, write_handle: int):
        self.read_handle = read_handle
        self.write_handle = write_handle

    def set_inheritable(self, *, read: bool, write: bool) -> None:
        for handle, flag in ((self.read_handle, read), (self.write_handle, write)):
            if _valid(handle) and not _K32.SetHandleInformation(
                    wintypes.HANDLE(handle), _HANDLE_FLAG_INHERIT, _HANDLE_FLAG_INHERIT if flag else 0):
                raise Win32Error("handle inheritance flag could not be set")

    def is_inheritable(self, handle: int) -> bool:
        flags = wintypes.DWORD()
        if not _K32.GetHandleInformation(wintypes.HANDLE(handle), ctypes.byref(flags)):
            raise Win32Error("handle information could not be read")
        return bool(flags.value & _HANDLE_FLAG_INHERIT)

    def close_read(self) -> None:
        _close(self.read_handle)
        self.read_handle = 0

    def close_write(self) -> None:
        _close(self.write_handle)
        self.write_handle = 0

    def close(self) -> None:
        self.close_read()
        self.close_write()


def create_anonymous_pipe() -> AnonymousPipe:
    """Create an anonymous pipe. Both ends start inheritable; the caller then sets
    exactly the intended inheritance and closes the end it does not keep.

    Anonymous pipes carry no name and no restrictive DACL: their confinement comes
    from controlled handle inheritance into exactly one intended child (set via
    :meth:`AnonymousPipe.set_inheritable`), not from an ACL. The security
    descriptor is therefore the default (NULL); only ``bInheritHandle`` is set so
    the handles can be made inheritable.
    """
    read_handle = wintypes.HANDLE()
    write_handle = wintypes.HANDLE()
    attributes = _SECURITY_ATTRIBUTES(ctypes.sizeof(_SECURITY_ATTRIBUTES), None, True)
    if not _K32.CreatePipe(ctypes.byref(read_handle), ctypes.byref(write_handle),
                           ctypes.byref(attributes), 0):
        raise Win32Error("anonymous pipe could not be created")
    return AnonymousPipe(read_handle.value, write_handle.value)


# --- data pipe name ---------------------------------------------------------
def generate_data_pipe_name() -> str:
    """A fresh channel-3 data pipe name (cryptographically random, M-B-compatible)."""
    name = _DATA_PIPE_PREFIX + secrets.token_hex(16)
    if not protocol._PIPE_NAME_RE.match(name):  # keep in step with the M-B contract
        raise Win32Error("generated pipe name is invalid")
    return name
