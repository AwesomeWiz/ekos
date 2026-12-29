"""M-E: the OCR broker — owns, supervises and can terminate isolated workers.

The broker is the sole authority that terminates its workers. For each session it:
creates the lifecycle + bootstrap pipes with restricted inheritance (``winspawn``),
spawns the worker suspended, creates and owns a Job Object (``winjob``), assigns the
worker, resumes it, delivers the startup config over the bootstrap pipe, drives the
M-B lifecycle (``protocol`` over ``win32``), waits for readiness, supervises
heartbeats and wall-clock deadlines, and tears the session down — bounded — on
cancel, timeout, crash, parent disconnect or shutdown. Closing a session's Job
handle (or the broker process dying) kills the worker via kill-on-job-close.

What the broker does NOT do (by design / other milestones): it does not see OCR
requests (those go parent↔worker on the data channel), run OCR, download models,
install a service, provision the ``NT SERVICE\\EkosOcr`` account, change ACLs, or
prove cross-account isolation. ``JOB_OBJECT_LIMIT_ACTIVE_PROCESS`` stays disabled
(PaddleX process count is UNQUALIFIED, M-D; a worker subtree is already >1 process
because Windows attaches a conhost, so the limit would be actively wrong).

The real worker bring-up lives behind :class:`WorkerLauncher` so session/lifecycle
logic can be exercised with a fake in-process worker as well as a real child.

Identity boundary: the production worker/parent identities are configured through
``BrokerIdentity`` and must be supplied for production; same-account ``dev_mode``
testing is explicitly separate and proves no cross-account property.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import sys
import threading
import time
from pathlib import Path

from . import protocol
from . import win32
from . import winjob
from . import winspawn
from . import worker_bootstrap as boot
from .protocol import Channel, ErrorCode, MessageType, ProtocolError, build_message
from .worker_config import InheritedHandleSpec, ResourceConfig, WorkerStartupConfig

CONTROL_PIPE_NAME = win32.CONTROL_PIPE_NAME
_WORKER_ENTRY = str(Path(__file__).resolve().parent / "worker_entry.py")
_WORKER_ENTRY_ROOT = str(Path(__file__).resolve().parents[3])


class BrokerError(RuntimeError):
    """A broker operation failed. Messages carry no secrets/paths."""


class BrokerBusy(BrokerError):
    """A session cap was reached."""


# --- identity boundary ------------------------------------------------------
@dataclass(frozen=True)
class BrokerIdentity:
    """Who the broker is and who it will talk to.

    ``broker_sid`` identifies this broker. ``expected_parent_sid`` is the authorized
    parent (TIDE) identity; ``worker_sid`` is the identity workers run as in
    production (e.g. resolved from ``NT SERVICE\\EkosOcr``). In ``dev_mode`` the
    current account stands in for all three — this proves plumbing, NOT cross-account
    isolation. Outside dev_mode, absent identity fails closed.
    """
    broker_sid: str
    expected_parent_sid: str
    worker_sid: str
    dev_mode: bool = False

    def __post_init__(self):
        for sid in (self.broker_sid, self.expected_parent_sid, self.worker_sid):
            if not (isinstance(sid, str) and sid.startswith("S-")):
                raise BrokerError("broker identity requires valid SIDs (fail closed)")

    @classmethod
    def dev_same_account(cls) -> "BrokerIdentity":
        me = win32.current_user_sid()
        return cls(broker_sid=me, expected_parent_sid=me, worker_sid=me, dev_mode=True)

    def authorize_parent(self, parent_sid: str) -> None:
        if not win32.sids_equal(parent_sid, self.expected_parent_sid):
            raise BrokerError("parent identity is not authorized")


@dataclass(frozen=True)
class BrokerLimits:
    readiness_timeout_s: float = 30.0
    heartbeat_timeout_s: float = 10.0
    request_deadline_s: float = 120.0
    cancel_grace_s: float = 2.0
    watchdog_interval_s: float = 0.25
    shutdown_timeout_s: float = 10.0
    max_sessions_global: int = 8
    max_sessions_per_parent: int = 2
    process_memory_bytes: int = 2 * 1024 * 1024 * 1024
    job_memory_bytes: int = 3 * 1024 * 1024 * 1024
    cpu_rate_percent: float | None = 80.0


# --- session ----------------------------------------------------------------
class SessionState(str, Enum):
    CREATE = "create"
    START = "start"
    ASSIGN_JOB = "assign_job"
    CONNECT = "connect"
    LOAD = "load"
    READY = "ready"
    SERVE = "serve"
    RETIRING = "retiring"
    RETIRED = "retired"
    FAILED = "failed"


@dataclass
class Session:
    session_id: str
    nonce: str
    parent_sid: str
    data_pipe_name: str
    models: tuple
    state: SessionState = SessionState.CREATE
    process: object = None
    job: object = None
    lifecycle_send: object = None
    lifecycle_recv: object = None
    config: object = None
    _pipes: list = field(default_factory=list)
    created_at: float = 0.0
    ready_deadline: float = 0.0
    last_heartbeat: float = 0.0
    request_id: str | None = None
    request_deadline: float | None = None
    fatal: str | None = None
    ready_event: object = None
    reader: object = None
    lock: object = None
    _torn: bool = False


@dataclass
class LaunchResult:
    config: WorkerStartupConfig
    process: object
    job: object
    lifecycle_send: object
    lifecycle_recv: object
    pipes: list


# --- real worker launcher ---------------------------------------------------
class WorkerLauncher:
    """Interface: build the OS resources for one worker and return a LaunchResult."""

    def launch(self, session: Session) -> LaunchResult:  # pragma: no cover - interface
        raise NotImplementedError


class RealWorkerLauncher(WorkerLauncher):
    """Spawns a real child with restricted handle inheritance and a owned Job Object."""

    def __init__(self, identity: BrokerIdentity, limits: BrokerLimits, *, worker_mode: str,
                 spawn_fn=None, job_factory=None, make_anon_pipe=None, worker_command=None,
                 token_launcher=None):
        self.identity = identity
        self.limits = limits
        self.worker_mode = worker_mode
        self._spawn = spawn_fn or winspawn.spawn_with_handles
        self._job_factory = job_factory or winjob.JobObject
        self._make_pipe = make_anon_pipe or win32.create_anonymous_pipe
        self._worker_command = worker_command
        # M-G.2: when set, the worker is created under a DISTINCT worker identity via
        # CreateProcessAsUserW (token minted + validated by the token launcher) instead
        # of the broker's own account. The token launcher also validates the child's
        # process-token SID before this launcher assigns the Job and resumes the worker.
        # Absent (dev / same-account plumbing), the existing CreateProcessW path is used
        # unchanged. There is no silent fallback: a configured token launcher that fails
        # raises, and the worker is never created under the broker account.
        self._token_launcher = token_launcher

    def launch(self, session: Session) -> LaunchResult:
        b2w = self._make_pipe()      # broker -> worker (lifecycle in)
        w2b = self._make_pipe()      # worker -> broker (lifecycle out)
        bootp = self._make_pipe()    # broker -> worker (bootstrap config)
        pipes = [b2w, w2b, bootp]
        b2w.set_inheritable(read=True, write=False)
        w2b.set_inheritable(read=False, write=True)
        bootp.set_inheritable(read=True, write=False)

        child_lc_read, child_lc_write, child_boot_read = b2w.read_handle, w2b.write_handle, bootp.read_handle
        specs = (InheritedHandleSpec("lifecycle_read", child_lc_read, "read"),
                 InheritedHandleSpec("lifecycle_write", child_lc_write, "write"))
        config = WorkerStartupConfig(
            protocol_version=protocol.PROTOCOL_VERSION, session_id=session.session_id,
            session_nonce=session.nonce, expected_parent_sid=session.parent_sid,
            expected_broker_sid=self.identity.broker_sid, data_pipe_name=session.data_pipe_name,
            inherited_handles=specs, models=session.models,
            resources=ResourceConfig(heartbeat_interval_seconds=max(0.1, self.limits.heartbeat_timeout_s / 4)))

        cmd = (self._worker_command(child_boot_read) if self._worker_command
               else f'"{sys.executable}" "{_WORKER_ENTRY}" --bootstrap {child_boot_read}')
        process = None
        job = None
        try:
            launch_fn = (self._token_launcher.launch if self._token_launcher is not None
                         else self._spawn)
            # The token launcher mints/validates the worker token, creates the child
            # SUSPENDED under the distinct worker identity, and validates the child's
            # process-token SID — all before returning, i.e. before the Job assign +
            # resume below. Same signature as spawn_with_handles.
            process = launch_fn(cmd, [child_lc_read, child_lc_write, child_boot_read],
                                suspended=True, env=None, cwd=_WORKER_ENTRY_ROOT)
            job = self._job_factory()
            job.set_limits(kill_on_close=True, process_memory_bytes=self.limits.process_memory_bytes,
                           job_memory_bytes=self.limits.job_memory_bytes,
                           cpu_rate_percent=self.limits.cpu_rate_percent)
            job.assign(process.process_handle)
            process.resume()

            bootstrap_write = bootp.write_handle
            b2w.close_read()
            w2b.close_write()
            boot.write_bootstrap(bootstrap_write, boot.encode_config(config, mode=self.worker_mode))
            bootp.close_write()

            send_t = win32.FramedTransport(b2w.write_handle, channel=Channel.LIFECYCLE, owns_handle=False)
            recv_t = win32.FramedTransport(w2b.read_handle, channel=Channel.LIFECYCLE, owns_handle=False)
        except BaseException:
            for p in pipes:
                try:
                    p.close()
                except Exception:
                    pass
            if job is not None:
                try:
                    job.terminate(1); job.close()
                except Exception:
                    pass
            if process is not None:
                try:
                    process.terminate(1); process.close()
                except Exception:
                    pass
            raise
        return LaunchResult(config=config, process=process, job=job,
                            lifecycle_send=send_t, lifecycle_recv=recv_t, pipes=pipes)


# --- broker -----------------------------------------------------------------
class Broker:
    def __init__(self, identity: BrokerIdentity, worker_models, *, limits: BrokerLimits | None = None,
                 worker_mode: str = "serve-dev", launcher: WorkerLauncher | None = None,
                 spawn_fn=None, job_factory=None, make_anon_pipe=None, worker_command=None,
                 token_launcher=None, clock=time.monotonic):
        self.identity = identity
        self.limits = limits or BrokerLimits()
        self._catalog = {m.role: m for m in worker_models}
        if not {"detection", "recognition"}.issubset(self._catalog):
            raise BrokerError("worker model catalog must include detection and recognition")
        self._launcher = launcher or RealWorkerLauncher(
            identity, self.limits, worker_mode=worker_mode, spawn_fn=spawn_fn, job_factory=job_factory,
            make_anon_pipe=make_anon_pipe, worker_command=worker_command, token_launcher=token_launcher)
        self._clock = clock

        self._sessions: dict[str, Session] = {}
        self._by_parent: dict[str, set] = {}
        self._lock = threading.RLock()
        self._shutting_down = False
        self._wd_stop = threading.Event()
        self._watchdog = threading.Thread(target=self._watchdog_loop, name="broker-watchdog", daemon=True)
        self._watchdog.start()

    # --- control message handling -----------------------------------------
    def handle_control(self, parent_sid: str, message: protocol.Message) -> protocol.Message | None:
        try:
            self.identity.authorize_parent(parent_sid)
        except BrokerError:
            return ProtocolError(ErrorCode.INVALID_STATE, "parent not authorized",
                                 correlation_id=message.request_id).to_message(channel=Channel.CONTROL)
        if message.type is MessageType.PING:
            return build_message(MessageType.PONG, channel=Channel.CONTROL, request_id=message.request_id)
        if message.type is MessageType.OPEN_SESSION:
            return self._on_open_session(parent_sid, message)
        if message.type is MessageType.CANCEL:
            return self._on_cancel(parent_sid, message)
        if message.type is MessageType.CLOSE:
            return self._on_close(parent_sid, message)
        return ProtocolError(ErrorCode.INVALID_STATE, "unexpected control message",
                             correlation_id=message.request_id).to_message(channel=Channel.CONTROL)

    def _on_open_session(self, parent_sid, message):
        try:
            models = self._resolve_models(message.payload.get("models"))
        except BrokerError:
            return ProtocolError(ErrorCode.PAYLOAD_MISMATCH, "requested model set is not available",
                                 correlation_id=message.request_id).to_message(channel=Channel.CONTROL)
        try:
            session = self.start_session(parent_sid, models)
        except BrokerBusy:
            return ProtocolError(ErrorCode.INVALID_STATE, "broker is at capacity (BUSY)",
                                 correlation_id=message.request_id, retryable=True).to_message(channel=Channel.CONTROL)
        except BrokerError:
            return ProtocolError(ErrorCode.INTERNAL, "worker session could not be started",
                                 correlation_id=message.request_id).to_message(channel=Channel.CONTROL)
        return build_message(MessageType.OPEN_SESSION_ACK, channel=Channel.CONTROL,
                             session_id=session.session_id, request_id=message.request_id,
                             nonce=session.nonce, payload={"data_pipe": session.data_pipe_name})

    def _on_cancel(self, parent_sid, message):
        session = self._sessions.get(message.session_id)
        if session is None or not win32.sids_equal(session.parent_sid, parent_sid):
            return ProtocolError(ErrorCode.INVALID_STATE, "unknown session",
                                 correlation_id=message.request_id).to_message(channel=Channel.CONTROL)
        self.cancel_request(session.session_id, message.payload.get("target_request_id"))
        return build_message(MessageType.PONG, channel=Channel.CONTROL, request_id=message.request_id)

    def _on_close(self, parent_sid, message):
        session = self._sessions.get(message.session_id)
        if session is not None and win32.sids_equal(session.parent_sid, parent_sid):
            self.teardown(session, reason="parent close")
        return None

    def _resolve_models(self, requested) -> tuple:
        if not protocol._check_model_set(requested):
            raise BrokerError("invalid model set")
        resolved = []
        for role, spec in requested.items():
            catalog = self._catalog.get(role)
            if catalog is None or catalog.model_id != spec["name"] or catalog.model_version != spec["version"]:
                raise BrokerError("model not in catalog")
            if catalog.fingerprint() != spec["fingerprint"]:
                raise BrokerError("model fingerprint mismatch")
            resolved.append(catalog)
        if not {"detection", "recognition"}.issubset({m.role for m in resolved}):
            raise BrokerError("detection and recognition are required")
        return tuple(resolved)

    # --- session bring-up --------------------------------------------------
    def start_session(self, parent_sid: str, models: tuple) -> Session:
        self.identity.authorize_parent(parent_sid)
        with self._lock:
            if self._shutting_down:
                raise BrokerError("broker is shutting down")
            if len(self._sessions) >= self.limits.max_sessions_global:
                raise BrokerBusy("global session cap reached")
            if len(self._by_parent.get(parent_sid, ())) >= self.limits.max_sessions_per_parent:
                raise BrokerBusy("per-parent session cap reached")

        session = Session(session_id=protocol.new_session_id(), nonce=protocol.new_nonce(),
                          parent_sid=parent_sid, data_pipe_name=win32.generate_data_pipe_name(),
                          models=tuple(models))
        session.ready_event = threading.Event()
        session.lock = threading.Lock()
        session.created_at = self._clock()
        session.ready_deadline = session.created_at + self.limits.readiness_timeout_s
        session.last_heartbeat = session.created_at

        try:
            self._bring_up(session)
        except BaseException:
            self.teardown(session, reason="startup failure")
            raise

        if not session.ready_event.wait(self.limits.readiness_timeout_s):
            self.teardown(session, reason="readiness timeout")
            raise BrokerError("worker did not become ready in time")
        if session.fatal is not None:
            self.teardown(session, reason="worker fatal during startup")
            raise BrokerError("worker reported fatal during startup")

        with self._lock:
            session.state = SessionState.SERVE
            self._sessions[session.session_id] = session
            self._by_parent.setdefault(parent_sid, set()).add(session.session_id)
        return session

    def _bring_up(self, session: Session) -> None:
        session.state = SessionState.START
        result = self._launcher.launch(session)
        session.config = result.config
        session.process = result.process
        session.job = result.job
        session.lifecycle_send = result.lifecycle_send
        session.lifecycle_recv = result.lifecycle_recv
        session._pipes = result.pipes
        session.state = SessionState.CONNECT
        session.lifecycle_send.send(build_message(
            MessageType.WORKER_CONFIG, channel=Channel.LIFECYCLE, session_id=session.session_id,
            nonce=session.nonce, payload={"models": result.config.model_set_payload(),
                                          "data_pipe": session.data_pipe_name}))
        session.state = SessionState.LOAD
        self._start_reader(session)

    def _start_reader(self, session: Session) -> None:
        def _read():
            try:
                while True:
                    self._on_lifecycle(session, session.lifecycle_recv.recv())
            except (win32.PipeEOF, win32.PipeTruncated, win32.Win32Error):
                return
            except protocol.ProtocolError:
                return

        session.reader = threading.Thread(target=_read, name="broker-lifecycle-reader", daemon=True)
        session.reader.start()

    def _on_lifecycle(self, session: Session, message: protocol.Message) -> None:
        if message.session_id != session.session_id:
            return
        now = self._clock()
        if message.type is MessageType.WORKER_READY:
            with session.lock:
                session.state = SessionState.READY
                session.last_heartbeat = now
            session.ready_event.set()
        elif message.type is MessageType.WORKER_HEARTBEAT:
            with session.lock:
                session.last_heartbeat = now
        elif message.type is MessageType.WORKER_FATAL:
            with session.lock:
                session.fatal = str(message.payload.get("code"))
            session.ready_event.set()
            self.teardown(session, reason="worker fatal")

    # --- request deadline hooks (M-F wires these to its dispatch) ----------
    def begin_request(self, session_id: str, request_id: str, deadline_s: float | None = None) -> None:
        session = self._sessions.get(session_id)
        if session is None:
            raise BrokerError("unknown session")
        with session.lock:
            if session.request_id is not None:
                raise BrokerError("a request is already active on this worker")
            session.request_id = request_id
            session.request_deadline = self._clock() + (deadline_s or self.limits.request_deadline_s)

    def end_request(self, session_id: str, request_id: str) -> None:
        session = self._sessions.get(session_id)
        if session is None:
            return
        with session.lock:
            if session.request_id == request_id:
                session.request_id = None
                session.request_deadline = None

    # --- cancellation ------------------------------------------------------
    def cancel_request(self, session_id: str, target_request_id: str | None) -> None:
        session = self._sessions.get(session_id)
        if session is None:
            return
        deadline = self._clock() + self.limits.cancel_grace_s
        while self._clock() < deadline:
            if session.process is not None and not session.process.is_running():
                break
            time.sleep(min(0.02, self.limits.cancel_grace_s))
        self.teardown(session, reason="cancellation")

    # --- watchdog ----------------------------------------------------------
    def _watchdog_loop(self) -> None:
        while not self._wd_stop.wait(self.limits.watchdog_interval_s):
            now = self._clock()
            for session in list(self._sessions.values()):
                try:
                    self._watchdog_check(session, now)
                except Exception:
                    pass

    def _watchdog_check(self, session: Session, now: float) -> None:
        if session._torn:
            return
        if session.process is not None and not session.process.is_running():
            self.teardown(session, reason="unexpected worker exit")
            return
        with session.lock:
            hb = session.last_heartbeat
            rd = session.request_deadline
            ready = session.state in (SessionState.READY, SessionState.SERVE)
        if ready and now - hb > self.limits.heartbeat_timeout_s:
            self.teardown(session, reason="heartbeat timeout")
            return
        if rd is not None and now > rd:
            self.teardown(session, reason="request deadline exceeded")

    # --- teardown (idempotent, bounded) ------------------------------------
    def teardown(self, session: Session, *, reason: str = "") -> None:
        guard = session.lock or threading.Lock()
        with guard:
            if session._torn:
                return
            session._torn = True
            session.state = SessionState.RETIRING

        # Terminating the Job is the authoritative, bounded kill: it does not depend
        # on any pipe draining, so a stalled worker/parent cannot block teardown.
        if session.job is not None:
            try:
                session.job.terminate(1)
            except Exception:
                pass
        if session.process is not None:
            try:
                session.process.wait(int(self.limits.cancel_grace_s * 1000))
            except Exception:
                pass
        if session.reader is not None and session.reader is not threading.current_thread():
            # When teardown is driven by the reader thread itself (e.g. WORKER_FATAL),
            # joining would raise "cannot join current thread"; the thread unwinds on
            # return, and the Job terminate above has already closed the worker's write
            # end, so any pending ReadFile on this thread has unblocked.
            session.reader.join(timeout=2)
        for transport in (session.lifecycle_send, session.lifecycle_recv):
            if transport is not None:
                try:
                    transport.close()
                except Exception:
                    pass
        for pipe in session._pipes:
            try:
                pipe.close()
            except Exception:
                pass
        if session.job is not None:
            try:
                session.job.close()   # kill-on-close backstop
            except Exception:
                pass
        if session.process is not None:
            try:
                session.process.close()
            except Exception:
                pass
        with self._lock:
            self._sessions.pop(session.session_id, None)
            peers = self._by_parent.get(session.parent_sid)
            if peers:
                peers.discard(session.session_id)
                if not peers:
                    self._by_parent.pop(session.parent_sid, None)
        session.state = SessionState.FAILED if session.fatal is not None else SessionState.RETIRED

    def teardown_parent(self, parent_sid: str, *, reason: str = "control eof") -> None:
        for sid in list(self._by_parent.get(parent_sid, ())):
            session = self._sessions.get(sid)
            if session is not None:
                self.teardown(session, reason=reason)

    # --- control-pipe server ----------------------------------------------
    def serve_control_connection(self, conn) -> None:
        try:
            parent_sid = conn.verify_peer_sid([self.identity.expected_parent_sid])
        except win32.Win32Error:
            conn.abort()
            return
        try:
            while True:
                try:
                    message = conn.transport.recv()
                except (win32.PipeEOF, win32.PipeTruncated, win32.Win32Error):
                    break
                except protocol.ProtocolError as pe:
                    try:
                        conn.transport.send(pe.to_message(channel=Channel.CONTROL))
                        continue
                    except Exception:
                        break
                reply = self.handle_control(parent_sid, message)
                if reply is not None:
                    try:
                        conn.transport.send(reply)
                    except Exception:
                        break
        finally:
            self.teardown_parent(parent_sid, reason="control disconnect")
            conn.abort()   # bounded: never FlushFileBuffers against a stalled parent

    # --- shutdown ----------------------------------------------------------
    def shutdown(self) -> None:
        with self._lock:
            self._shutting_down = True
        self._wd_stop.set()
        self._watchdog.join(timeout=self.limits.shutdown_timeout_s)
        for session in list(self._sessions.values()):
            self.teardown(session, reason="broker shutdown")

    @property
    def active_sessions(self) -> int:
        return len(self._sessions)
