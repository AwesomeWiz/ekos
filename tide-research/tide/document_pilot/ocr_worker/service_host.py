"""M-G.3: production control-plane host for the OCR broker.

This is the service-shaped host that M-G.0/M-G.1 called out as missing (blocker B3):
it owns the **control-pipe accept loop** and the broker lifecycle so the broker can
run as a long-lived Windows service (the approved ``NT SERVICE\\EkosOcrBroker``
identity) instead of only inside an M-F test harness.

Scope (M-G.3): SCM-shaped lifecycle (``start`` / ``run`` / ``request_stop``), a secure
control pipe whose DACL is built from the *configured parent SID* (not the running
account), per-connection serving via the existing :meth:`Broker.serve_control_connection`
(which authenticates the parent by peer **process-token** SID), and correct,
**bounded** startup / shutdown / failure handling.

Explicitly NOT in scope here (and not performed): installing or registering a Windows
service, creating accounts, granting privileges, writing LSA secrets or changing ACLs
or machine policy. Those are elevated provisioning steps; the exact manual SCM
registration is documented, not executed. This host is fully runnable and testable
**in-process** without the SCM, and a thin ``ServiceFramework`` wrapper (documented
below) maps ``SvcDoRun`` -> :meth:`run` and ``SvcStop`` -> :meth:`request_stop`.

Reuse: :class:`Broker`, :class:`BrokerIdentity`, :class:`win32.NamedPipeListener`,
:meth:`Broker.serve_control_connection`, and (optionally, for cross-account worker
launch) a ``token_launcher``. Nothing here weakens a fail-closed path, and nothing
here demonstrates cross-account isolation — that is M-G.5 with live, distinct SIDs.

Bounded shutdown note (verified empirically on this machine, M-G.3 bring-up): a
synchronous ``ConnectNamedPipe`` / ``ReadFile`` is unblocked by ``CancelSynchronousIo``
on the owning thread (it returns ERROR_OPERATION_ABORTED / 995). This is the same
idiom M-F used to cancel a pending pipe read; it lets the host stop promptly WITHOUT
widening the control-pipe DACL (the broker account is not granted connect access, so a
self-connect wakeup is impossible by design) and WITHOUT the cross-thread
CloseHandle-during-pending-IO hazard M-E documented.

``CancelSynchronousIo`` must only ever be issued against a thread that is **still alive**.
Windows recycles thread ids, so cancelling on a stale id can abort an unrelated thread's
synchronous I/O in this same process; that was observed to fastfail the interpreter
(``STATUS_STACK_BUFFER_OVERRUN``) under rapid start/stop/start cycles. Every call site
here is therefore guarded by ``Thread.is_alive()`` and bounded by the shutdown deadline.
A residual race remains by construction (a thread may exit between the check and the
call); pinning an ``OpenThread`` handle at thread start would close it completely and is
recorded as a follow-up for security review rather than done here.
"""
from __future__ import annotations

from dataclasses import dataclass
import ctypes
from ctypes import wintypes
import threading
import time

from . import win32
from .broker import Broker, BrokerIdentity, BrokerLimits
from .protocol import Channel

CONTROL_PIPE_NAME = win32.CONTROL_PIPE_NAME
DEFAULT_SERVICE_NAME = "EkosOcrBroker"
_THREAD_TERMINATE = 0x0001
_ERROR_OPERATION_ABORTED = 995


class ServiceHostError(RuntimeError):
    """A service-host lifecycle operation failed. Messages carry no secrets/paths."""


def _load():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenThread.restype = wintypes.HANDLE
    k.OpenThread.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.CancelSynchronousIo.restype = wintypes.BOOL
    k.CancelSynchronousIo.argtypes = [wintypes.HANDLE]
    k.GetCurrentThreadId.restype = wintypes.DWORD
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    return k


_K32 = _load()


def _open_own_thread_handle() -> int:
    """Open a handle to the CALLING thread, pinning its id against reuse.

    Taken from inside the thread itself, so the thread is certainly alive and the handle
    keeps the kernel thread object - and therefore its id - from being recycled for a
    different thread while the handle is held. This is what makes later cancellation safe
    (defect D10).
    """
    return int(_K32.OpenThread(_THREAD_TERMINATE, False, _K32.GetCurrentThreadId()) or 0)


def _cancel_io_on_handle(handle: int) -> None:
    """Cancel pending synchronous I/O using a handle that pins the thread's identity."""
    if not handle:
        return
    _K32.CancelSynchronousIo(wintypes.HANDLE(handle))


def _close_thread_handle(handle: int) -> None:
    if handle:
        _K32.CloseHandle(wintypes.HANDLE(handle))


def _cancel_thread_io(tid: int) -> None:
    """Cancel by thread id. UNSAFE on a stale id - callers must hold the thread alive.

    Retained only for call sites that still have an id rather than a pinned handle.
    Prefer :func:`_cancel_io_on_handle`: Windows recycles thread ids, so cancelling on a
    stale id can abort an unrelated live thread's synchronous I/O in this process.
    """
    if not tid:
        return
    handle = _K32.OpenThread(_THREAD_TERMINATE, False, tid)
    if not handle:
        return
    try:
        _K32.CancelSynchronousIo(wintypes.HANDLE(handle))
    finally:
        _K32.CloseHandle(wintypes.HANDLE(handle))


@dataclass(frozen=True)
class BrokerServiceConfig:
    """The identities the production host runs with — all recorded at install time.

    ``parent_sid`` (A), ``broker_sid`` (B) and ``worker_sid`` (W) must be genuine,
    pairwise-distinct Windows SIDs. The broker SID in particular comes from
    provisioning: ``NT SERVICE\\EkosOcrBroker`` does **not** resolve via
    ``LookupAccountNameW`` until the service is registered (verified on this machine),
    so the host never auto-resolves it — it is supplied here and the host fails closed
    if it is absent or collapsed onto another principal.
    """

    parent_sid: str
    broker_sid: str
    worker_sid: str
    service_name: str = DEFAULT_SERVICE_NAME

    def validated(self) -> "BrokerServiceConfig":
        # Delegates to the single canonical identity-separation authority (M-G.5) so
        # there is exactly one implementation of the A != B != W rule in the tree.
        from .qualify_cross_account import QualificationError, assert_distinct_identities
        try:
            assert_distinct_identities(self.parent_sid, self.broker_sid, self.worker_sid)
        except QualificationError as exc:
            raise ServiceHostError(str(exc)) from None
        return self


class _ServedConnection:
    __slots__ = ("thread", "tid", "thread_handle")

    def __init__(self):
        self.thread = None
        self.tid = 0
        self.thread_handle = 0


class BrokerServiceHost:
    """Owns the control-pipe accept loop and the broker; SCM-shaped lifecycle.

    The broker remains the sole lifecycle/termination authority for workers; this host
    only governs the control plane (accepting parent connections and clean shutdown).
    """

    def __init__(self, config: BrokerServiceConfig, worker_models, *, limits: BrokerLimits | None = None,
                 worker_mode: str = "serve-dev", token_launcher=None, broker: Broker | None = None,
                 pipe_name: str = CONTROL_PIPE_NAME, listener_factory=None, clock=time.monotonic,
                 readiness_timeout_s: float = 5.0, shutdown_timeout_s: float = 10.0,
                 accept_backoff_s: float = 0.5, max_accept_errors: int = 5, max_connections: int = 8):
        self._config = config.validated()
        self._pipe_name = pipe_name
        self._clock = clock
        self._readiness_timeout_s = readiness_timeout_s
        self._shutdown_timeout_s = shutdown_timeout_s
        self._accept_backoff_s = accept_backoff_s
        self._max_accept_errors = max_accept_errors
        self._max_connections = max_connections

        self._identity = BrokerIdentity(broker_sid=self._config.broker_sid,
                                        expected_parent_sid=self._config.parent_sid,
                                        worker_sid=self._config.worker_sid)
        self._broker = broker or Broker(self._identity, worker_models, limits=limits,
                                        worker_mode=worker_mode, token_launcher=token_launcher)
        # The control pipe DACL grants ONLY the configured parent SID (+SYSTEM via
        # build_pipe_sddl). The broker account is deliberately NOT granted connect
        # access; server-side ops use the creation handle, so it needs no ACE.
        self._listener_factory = listener_factory or (lambda: win32.NamedPipeListener(
            self._pipe_name, allowed_sids=[self._config.parent_sid], channel=Channel.CONTROL))

        self._listener = None
        self._accept_thread = None
        self._accept_tid = 0
        self._accept_thread_handle = 0
        self._conns: list[_ServedConnection] = []
        self._lock = threading.Lock()
        self._stopping = threading.Event()
        self._started = False
        self._stopped = False

    # --- lifecycle ---------------------------------------------------------
    @property
    def broker(self) -> Broker:
        return self._broker

    def start(self) -> None:
        """Begin accepting control connections (non-blocking). Fail closed on bad start."""
        with self._lock:
            if self._started:
                raise ServiceHostError("service host already started")
            self._started = True
            self._listener = self._listener_factory()
        self._accept_thread = threading.Thread(target=self._accept_loop, name="broker-control-accept",
                                               daemon=True)
        self._accept_thread.start()
        if not self._listener.wait_listening(self._readiness_timeout_s):
            # The pipe name could not be claimed (e.g. first-instance collision / squat).
            self.request_stop()
            raise ServiceHostError("control pipe could not be created (name unavailable)")

    def run(self) -> None:
        """Blocking run (SvcDoRun equivalent): start, then serve until stopped."""
        self.start()
        try:
            self._stopping.wait()
        except KeyboardInterrupt:  # pragma: no cover - console convenience
            self.request_stop()

    def wait_listening(self, timeout: float | None = None) -> bool:
        return bool(self._listener) and self._listener.wait_listening(timeout)

    def request_stop(self) -> None:
        """Stop accepting, unblock and drain connections, shut the broker down. Bounded, idempotent."""
        with self._lock:
            if self._stopped:
                return
            self._stopping.set()
            listener = self._listener
            accept_thread = self._accept_thread
            accept_tid = self._accept_tid
            accept_handle = self._accept_thread_handle
            conns = list(self._conns)

        # 1. Unblock a pending accept() and close the listener so no new clients connect.
        #    Cancellation goes through a handle opened by the accept thread itself, which
        #    pins its id so it can never be recycled for a different thread (defect D10).
        if accept_thread is not None and accept_thread is not threading.current_thread():
            deadline = self._clock() + self._shutdown_timeout_s
            while accept_thread.is_alive() and self._clock() < deadline:
                if accept_handle:
                    _cancel_io_on_handle(accept_handle)
                else:  # handle not yet taken: the thread has only just started
                    _cancel_thread_io(accept_tid)
                accept_thread.join(timeout=0.1)
        if listener is not None:
            try:
                listener.close()
            except Exception:
                pass
        if accept_thread is not None and accept_thread is not threading.current_thread():
            accept_thread.join(timeout=self._shutdown_timeout_s)
        _close_thread_handle(accept_handle)
        with self._lock:
            self._accept_thread_handle = 0

        # 2. Authoritatively terminate all worker sessions (bounded).
        try:
            self._broker.shutdown()
        except Exception:
            pass

        # 3. Unblock and join each control-connection server thread (bounded). Their
        #    serve loop catches the aborted read, tears down and aborts the connection.
        deadline = self._clock() + self._shutdown_timeout_s
        for rec in conns:
            t = rec.thread
            if t is None or t is threading.current_thread():
                continue
            while t.is_alive() and self._clock() < deadline:
                if rec.thread_handle:
                    _cancel_io_on_handle(rec.thread_handle)
                else:
                    _cancel_thread_io(rec.tid)
                t.join(timeout=0.1)
            _close_thread_handle(rec.thread_handle)
            rec.thread_handle = 0

        with self._lock:
            self._stopped = True

    # --- accept loop -------------------------------------------------------
    def _accept_loop(self) -> None:
        with self._lock:
            self._accept_tid = _K32.GetCurrentThreadId()
            # Pin this thread's id for the lifetime of the handle (defect D10).
            self._accept_thread_handle = _open_own_thread_handle()
        errors = 0
        while not self._stopping.is_set():
            try:
                conn = self._listener.accept()
            except win32.Win32Error:
                if self._stopping.is_set():
                    break
                errors += 1
                if errors > self._max_accept_errors:
                    # Persistent failure to accept: stop trying rather than spin.
                    break
                if self._stopping.wait(self._accept_backoff_s):
                    break
                continue
            except Exception:
                break
            errors = 0
            if self._stopping.is_set():
                conn.abort()
                break
            self._dispatch(conn)

    def _dispatch(self, conn) -> None:
        with self._lock:
            self._conns = [r for r in self._conns if r.thread is not None and r.thread.is_alive()]
            if len(self._conns) >= self._max_connections:
                # Too many concurrent control connections: refuse this one, bounded.
                conn.abort()
                return
            rec = _ServedConnection()
            rec.thread = threading.Thread(target=self._serve_one, args=(conn, rec),
                                          name="broker-control-conn", daemon=True)
            self._conns.append(rec)
        rec.thread.start()

    def _serve_one(self, conn, rec: _ServedConnection) -> None:
        rec.tid = _K32.GetCurrentThreadId()
        rec.thread_handle = _open_own_thread_handle()
        try:
            # Delegates parent authentication (peer process-token SID == configured A)
            # and the control protocol to the broker; aborts the connection on exit.
            self._broker.serve_control_connection(conn)
        except Exception:
            try:
                conn.abort()
            except Exception:
                pass

    # --- SCM registration (manual, NOT performed here) ---------------------
    def scm_create_command(self, binary_path: str) -> str:
        """The exact, idempotent ``sc.exe`` registration command — for the installer.

        This method only builds the string; it does NOT run it. Registration,
        granting the two launch privileges, and recording the A/B/W SIDs are elevated
        provisioning steps outside this milestone.
        """
        return (f'sc.exe create {self._config.service_name} binPath= "{binary_path}" '
                f'start= auto obj= "NT SERVICE\\{self._config.service_name}"')
