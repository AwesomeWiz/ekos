"""M-D: the isolated OCR worker runtime.

A single worker serves one session: it validates its startup contract and the
handles it inherited, receives the broker's in-band ``worker_config`` over the
lifecycle channel (channel 2), loads approved models through M-A staging, creates
its own channel-3 data pipe, announces ``worker_ready``, then serves bounded
``ocr_request`` messages one at a time and returns ``ocr_response``. It emits
bounded heartbeats and a safe structured ``worker_fatal``/``error`` on failure.

Boundaries this worker does NOT claim:
- It is **not** a broker or parent engine. It spawns nothing, owns no Job Object,
  and performs no process creation or handle inheritance itself.
- Its resource limits are **advisory**: CPU/memory/wall-clock enforcement is the
  broker's Job Object + supervision (M-E). The only hard cancellation of an active
  inference is broker-side Job termination; the worker cannot interrupt a running
  PaddleOCR call and never pretends to.
- It cannot prove a handle was inherited exactly from the broker (see
  ``worker_handles``); that proof is an M-E obligation.

Error text is deliberately free of nonces, SIDs, model paths and tracebacks.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from hashlib import sha256
import threading
from typing import Callable, Protocol

from . import protocol
from . import win32
from . import worker_handles
from ..ocr import OCRLimits
from .protocol import Channel, ErrorCode, MessageType, ProtocolError, build_message
from .worker_config import WorkerStartupConfig, validate_worker_config_message


# --- backend interface (model loading lives behind this seam) ---------------
@dataclass(frozen=True)
class OcrGeometry:
    """Protocol-shaped OCR output: already in ``ocr_response`` payload form."""
    blocks: list
    lines: list
    diagnostics: list = field(default_factory=list)


class OcrBackend(Protocol):
    def run(self, image_bytes: bytes, *, width: int, height: int) -> OcrGeometry: ...
    def close(self) -> None: ...


# ``loader(config) -> OcrBackend``. Production supplies a loader that drives M-A
# ``staged_models`` and constructs a PaddleOCR-backed implementation; see
# ``staged_model_loader`` for the staging-integration shape. The worker never loads
# a model by any other route and never accepts a model path from an ocr_request.
Loader = Callable[[WorkerStartupConfig], OcrBackend]


# --- cancellation -----------------------------------------------------------
class CancellationToken:
    """Cooperative cancellation. Observed at safe boundaries only.

    Setting it cannot interrupt a PaddleOCR call already running; that remains the
    broker's hard-termination responsibility. The worker records that a cancel was
    requested during inference (``pending``) and reports it, without claiming it
    stopped the inference.
    """

    def __init__(self):
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()


# --- state machine ----------------------------------------------------------
class WorkerState(str, Enum):
    STARTING = "starting"
    CONNECTING = "connecting"
    LOADING = "loading"
    READY = "ready"
    PROCESSING = "processing"
    STOPPING = "stopping"
    STOPPED = "stopped"
    FAILED = "failed"


_TRANSITIONS: dict[WorkerState, frozenset] = {
    WorkerState.STARTING: frozenset({WorkerState.CONNECTING, WorkerState.FAILED, WorkerState.STOPPING}),
    WorkerState.CONNECTING: frozenset({WorkerState.LOADING, WorkerState.FAILED, WorkerState.STOPPING}),
    WorkerState.LOADING: frozenset({WorkerState.READY, WorkerState.FAILED, WorkerState.STOPPING}),
    WorkerState.READY: frozenset({WorkerState.PROCESSING, WorkerState.STOPPING, WorkerState.FAILED}),
    WorkerState.PROCESSING: frozenset({WorkerState.READY, WorkerState.STOPPING, WorkerState.FAILED}),
    WorkerState.STOPPING: frozenset({WorkerState.STOPPED, WorkerState.FAILED}),
    WorkerState.STOPPED: frozenset(),
    WorkerState.FAILED: frozenset(),
}


class WorkerStateError(RuntimeError):
    """An illegal worker state transition was attempted."""


class _FatalWorkerError(Exception):
    """Internal: an unrecoverable startup/integrity failure. Carries a safe code+text."""

    def __init__(self, code: ErrorCode, public_message: str):
        super().__init__(public_message)
        self.code = code
        self.public_message = public_message


# --- lifecycle channel (two half-duplex anonymous pipes) --------------------
class LifecycleChannel:
    """Worker end of the broker↔worker lifecycle channel.

    Reads on the inherited broker→worker end and writes on the inherited
    worker→broker end. Writes are serialized so the heartbeat thread and the main
    thread never interleave frames.
    """

    def __init__(self, recv_transport, send_transport):
        self._recv = recv_transport
        self._send = send_transport
        self._send_lock = threading.Lock()

    def recv(self) -> protocol.Message:
        return self._recv.recv()

    def send(self, message: protocol.Message) -> None:
        with self._send_lock:
            self._send.send(message)

    def close(self) -> None:
        try:
            self._recv.close()
        finally:
            self._send.close()


# --- transport / listener factories (injectable for tests) ------------------
def _default_transport(handle: int, channel: Channel, limits: protocol.Limits):
    return win32.FramedTransport(handle, channel=channel, limits=limits, owns_handle=False)


def _default_data_listener(name: str, allowed_sids, limits: protocol.Limits):
    return win32.NamedPipeListener(name, allowed_sids=allowed_sids, channel=Channel.DATA, limits=limits)


# --- the worker -------------------------------------------------------------
class OcrWorker:
    """One worker, one session. Drive it with :meth:`run`."""

    def __init__(self, config: WorkerStartupConfig, provided_handles: dict, *, loader: Loader,
                 approved_models: dict | None = None,
                 transport_factory=_default_transport, data_listener_factory=_default_data_listener,
                 limits: protocol.Limits = protocol.DEFAULT_LIMITS, ocr_limits: OCRLimits | None = None,
                 cancellation: CancellationToken | None = None):
        if type(config) is not WorkerStartupConfig:
            raise _FatalWorkerError(ErrorCode.INVALID_STATE, "invalid worker configuration")
        self.config = config
        self._provided_handles = dict(provided_handles)
        self._loader = loader
        self._approved_models = approved_models
        self._transport_factory = transport_factory
        self._data_listener_factory = data_listener_factory
        self._limits = limits
        self._ocr_limits = ocr_limits or OCRLimits()
        self._cancellation = cancellation or CancellationToken()

        self.state = WorkerState.STARTING
        self.cancellation_pending = False
        self.requests_processed = 0
        self._shut = False

        self._handles: worker_handles.HandleRegistry | None = None
        self._lifecycle: LifecycleChannel | None = None
        self._backend: OcrBackend | None = None
        self._listener = None
        self._data = None
        self._stop = threading.Event()
        self._hb_stop = threading.Event()
        self._hb_thread: threading.Thread | None = None
        self._acceptor: threading.Thread | None = None
        self._acceptor_result: dict = {}

    # --- state helpers -----------------------------------------------------
    def _to(self, target: WorkerState) -> None:
        if target not in _TRANSITIONS[self.state]:
            raise WorkerStateError(f"illegal transition {self.state.value} -> {target.value}")
        self.state = target

    # --- public entry point ------------------------------------------------
    def run(self) -> WorkerState:
        try:
            self._validate_and_bind_handles()        # STARTING
            self._to(WorkerState.CONNECTING)
            self._await_worker_config()
            self._to(WorkerState.LOADING)
            self._load_models()
            self._open_data_pipe()                    # reserves the name + starts accepting
            self._wait_data_listening()               # pipe exists before we announce
            self._to(WorkerState.READY)
            self._announce_ready()
            self._start_heartbeat()
            self._accept_parent()
            self._serve()
        except _FatalWorkerError as fatal:
            self._fail(fatal.code, fatal.public_message)
        except protocol.ProtocolError as pe:
            self._fail(pe.code, "protocol failure during worker startup")
        except (win32.Win32Error, worker_handles.HandleError):
            self._fail(ErrorCode.INVALID_STATE, "transport or handle failure during worker startup")
        finally:
            self._shutdown()
        return self.state

    # --- startup steps -----------------------------------------------------
    def _validate_and_bind_handles(self) -> None:
        try:
            self._handles = worker_handles.validate_inherited_handles(
                self.config.handle_specs(), self._provided_handles)
        except worker_handles.HandleError:
            raise _FatalWorkerError(ErrorCode.INVALID_STATE, "inherited handle validation failed")
        recv_t = self._transport_factory(self._handles.get("lifecycle_read"), Channel.LIFECYCLE, self._limits)
        send_t = self._transport_factory(self._handles.get("lifecycle_write"), Channel.LIFECYCLE, self._limits)
        self._lifecycle = LifecycleChannel(recv_t, send_t)

    def _await_worker_config(self) -> None:
        try:
            message = self._lifecycle.recv()
        except (win32.PipeEOF, win32.PipeTruncated, win32.Win32Error):
            raise _FatalWorkerError(ErrorCode.INVALID_STATE, "lifecycle channel closed before configuration")
        try:
            validate_worker_config_message(message, self.config)
        except ValueError:
            raise _FatalWorkerError(ErrorCode.INVALID_STATE, "worker configuration rejected")

    def _load_models(self) -> None:
        try:
            self.config.assert_models_approved(self._approved_models)
        except ValueError:
            raise _FatalWorkerError(ErrorCode.INVALID_STATE, "model set is not approved")
        if self._loader is None:
            raise _FatalWorkerError(ErrorCode.INVALID_STATE, "no model loader was provided")
        try:
            backend = self._loader(self.config)
        except Exception:
            raise _FatalWorkerError(ErrorCode.INTERNAL, "model loading failed")
        if backend is None:
            raise _FatalWorkerError(ErrorCode.INTERNAL, "model loader returned no backend")
        self._backend = backend

    def _open_data_pipe(self) -> None:
        try:
            self._listener = self._data_listener_factory(
                self.config.data_pipe_name, [self.config.expected_parent_sid], self._limits)
        except win32.Win32Error:
            raise _FatalWorkerError(ErrorCode.INVALID_STATE, "data pipe could not be created")

        def _accept():
            try:
                self._acceptor_result["conn"] = self._listener.accept()
            except BaseException as exc:  # recorded, surfaced after join
                self._acceptor_result["error"] = exc

        # Start accepting (reserving the FIRST_PIPE_INSTANCE name) BEFORE announcing
        # readiness, so there is no window where the name is unclaimed after the
        # broker tells the parent to connect.
        self._acceptor = threading.Thread(target=_accept, name="ocr-data-accept")
        self._acceptor.start()

    def _wait_data_listening(self) -> None:
        # Ensure the data pipe instance has actually been created before we tell the
        # broker we are ready (which lets the parent connect). A listener that does
        # not expose wait_listening (e.g. a test double that accepts instantly) needs
        # no wait. If the acceptor already failed, surface it.
        listener = self._listener
        waiter = getattr(listener, "wait_listening", None)
        if waiter is not None and not waiter(self.config.resources.heartbeat_interval_seconds + 5.0):
            if "error" in self._acceptor_result:
                raise _FatalWorkerError(ErrorCode.INVALID_STATE, "data pipe failed to start listening")

    def _announce_ready(self) -> None:
        self._lifecycle.send(build_message(
            MessageType.WORKER_READY, channel=Channel.LIFECYCLE, session_id=self.config.session_id))

    def _accept_parent(self) -> None:
        self._acceptor.join()
        if "error" in self._acceptor_result or "conn" not in self._acceptor_result:
            raise _FatalWorkerError(ErrorCode.INVALID_STATE, "parent did not connect to the data pipe")
        conn = self._acceptor_result["conn"]
        try:
            conn.verify_peer_sid([self.config.expected_parent_sid])
        except win32.Win32Error:
            conn.close()
            raise _FatalWorkerError(ErrorCode.INVALID_STATE, "data-pipe peer is not the authorized parent")
        self._data = conn

    # --- heartbeat ---------------------------------------------------------
    def _start_heartbeat(self) -> None:
        interval = self.config.resources.heartbeat_interval_seconds

        def _beat():
            seq = 0
            while not self._hb_stop.wait(interval):
                try:
                    self._lifecycle.send(build_message(
                        MessageType.WORKER_HEARTBEAT, channel=Channel.LIFECYCLE,
                        session_id=self.config.session_id, payload={"seq": seq}))
                except Exception:
                    return  # lifecycle gone: stop beating silently
                seq += 1

        self._hb_thread = threading.Thread(target=_beat, name="ocr-heartbeat", daemon=True)
        self._hb_thread.start()

    # --- serving -----------------------------------------------------------
    def _serve(self) -> None:
        while not self._stop.is_set():
            if self._cancellation.cancelled:
                break  # idle cancellation: stop accepting new work
            try:
                message = self._data.transport.recv()
            except (win32.PipeEOF, win32.PipeTruncated, win32.Win32Error):
                break
            except protocol.ProtocolError as pe:
                if not self._safe_send_error(pe):
                    break
                continue
            if message.type is MessageType.OCR_REQUEST:
                self._handle_ocr_request(message)
            elif message.type is MessageType.ERROR:
                continue  # parent-reported error; nothing to act on
            else:
                self._reject(message, ErrorCode.INVALID_STATE, "unexpected message on data channel")

    def _handle_ocr_request(self, message: protocol.Message) -> None:
        if message.session_id != self.config.session_id:
            return self._reject(message, ErrorCode.INVALID_STATE, "session mismatch")
        if not protocol.nonce_matches(self.config.session_nonce, message.nonce or ""):
            return self._reject(message, ErrorCode.NONCE_MISMATCH, "nonce mismatch")
        payload = message.payload
        binary = message.binary
        res = self.config.resources
        if len(binary) > res.max_input_bytes or payload["image_len"] != len(binary):
            return self._reject(message, ErrorCode.PAYLOAD_MISMATCH, "image length invalid or too large")
        if sha256(binary).hexdigest() != payload["image_sha256"]:
            return self._reject(message, ErrorCode.PAYLOAD_MISMATCH, "image digest mismatch")
        if payload["width"] > res.max_dimension or payload["height"] > res.max_dimension:
            return self._reject(message, ErrorCode.INVALID_TYPE, "image dimensions exceed limit")
        if self._cancellation.cancelled:
            self.cancellation_pending = True
            return self._reject(message, ErrorCode.INVALID_STATE, "request cancelled before processing")

        self._to(WorkerState.PROCESSING)
        try:
            geometry = self._backend.run(binary, width=payload["width"], height=payload["height"])
        except Exception:
            self._to(WorkerState.READY)
            return self._reject(message, ErrorCode.INTERNAL, "ocr execution failed")
        # A cancel that arrived while the (non-interruptible) backend ran is recorded,
        # not acted on: broker Job termination is the hard-cancel mechanism.
        if self._cancellation.cancelled:
            self.cancellation_pending = True
        try:
            response_payload = self._bounded_response(geometry)
        except ValueError:
            self._to(WorkerState.READY)
            return self._reject(message, ErrorCode.INTERNAL, "ocr output exceeded limits")
        self._to(WorkerState.READY)
        try:
            response = build_message(
                MessageType.OCR_RESPONSE, channel=Channel.DATA, session_id=message.session_id,
                request_id=message.request_id, payload=response_payload, limits=self._limits)
        except ProtocolError:
            return self._reject(message, ErrorCode.INTERNAL, "response construction failed")
        try:
            self._data.transport.send(response)
            self.requests_processed += 1
        except (win32.Win32Error,):
            self._stop.set()

    def _bounded_response(self, geometry: OcrGeometry) -> dict:
        if type(geometry) is not OcrGeometry:
            raise ValueError("invalid geometry")
        blocks, lines, diagnostics = geometry.blocks, geometry.lines, geometry.diagnostics
        if (type(blocks) is not list or type(lines) is not list or type(diagnostics) is not list):
            raise ValueError("invalid geometry structure")
        if len(blocks) > self._ocr_limits.max_blocks or len(lines) > self._ocr_limits.max_blocks:
            raise ValueError("too many output blocks")
        max_chars = self.config.resources.max_output_chars
        for item in (*blocks, *lines):
            text = item.get("text") if isinstance(item, dict) else None
            if not isinstance(text, str) or len(text) > max_chars:
                raise ValueError("output text exceeds limit")
        return {"blocks": blocks, "lines": lines, "diagnostics": diagnostics}

    # --- error emission ----------------------------------------------------
    def _reject(self, message: protocol.Message, code: ErrorCode, public: str) -> None:
        error = ProtocolError(code, public, correlation_id=message.request_id)
        self._safe_send_error(error)

    def _safe_send_error(self, error: ProtocolError) -> bool:
        if self._data is None:
            return False
        try:
            self._data.transport.send(error.to_message(channel=Channel.DATA))
            return True
        except Exception:
            return False

    # --- failure / shutdown ------------------------------------------------
    def _fail(self, code: ErrorCode, public_message: str) -> None:
        if self.state not in (WorkerState.STOPPED, WorkerState.FAILED):
            try:
                self._to(WorkerState.FAILED)
            except WorkerStateError:
                self.state = WorkerState.FAILED
        if self._lifecycle is not None:
            try:
                self._lifecycle.send(build_message(
                    MessageType.WORKER_FATAL, channel=Channel.LIFECYCLE, session_id=self.config.session_id,
                    payload={"code": code.value, "message": public_message}))
            except Exception:
                pass

    def _shutdown(self) -> None:
        if self._shut:
            return
        self._shut = True
        self._stop.set()
        # stop accepting new work; move to a terminal state
        if self.state not in (WorkerState.STOPPED, WorkerState.FAILED):
            try:
                self._to(WorkerState.STOPPING)
            except WorkerStateError:
                pass
        # stop heartbeat
        self._hb_stop.set()
        if self._hb_thread is not None:
            self._hb_thread.join(timeout=5)
        # join acceptor if the parent never arrived
        if self._acceptor is not None and self._acceptor.is_alive():
            if self._listener is not None:
                try:
                    self._listener.close()
                except Exception:
                    pass
            self._acceptor.join(timeout=5)
        # close data connection and listener
        for closer in (self._data, self._listener):
            if closer is not None:
                try:
                    closer.close()
                except Exception:
                    pass
        # release the backend's model/runtime resources
        if self._backend is not None:
            try:
                self._backend.close()
            except Exception:
                pass
        # close lifecycle transports (handles themselves owned by the registry)
        if self._lifecycle is not None:
            try:
                self._lifecycle.close()
            except Exception:
                pass
        if self._handles is not None:
            try:
                self._handles.close_all()
            except Exception:
                pass
        if self.state not in (WorkerState.FAILED,):
            self.state = WorkerState.STOPPED


# --- reference loader that exercises M-A staging ----------------------------
def staged_model_loader(config: WorkerStartupConfig, *, construct: Callable[[dict], OcrBackend],
                        approved: dict | None = None) -> OcrBackend:
    """Load models through M-A ``staged_models`` and build a backend inside the lock.

    ``construct`` receives ``{role: staged_path}`` while the staged copies are
    verified and write-locked, and must fully load the model before returning (the
    private copies are deleted when this returns). This is the single approved
    model-loading route; it never accepts a path from an ocr_request. The production
    ``construct`` builds a PaddleOCR-backed :class:`OcrBackend` (wiring the existing
    ``paddleocr_engine`` adapter); that wiring and its real approved artifacts are an
    M-E/parent obligation, so it is not exercised here.
    """
    from pathlib import Path
    from ..model_staging import staged_models
    from ..paddleocr_engine import RUNTIME_FILES

    config.assert_models_approved(approved)
    sources = {}
    for role, model in config.model_by_role().items():
        checksums = dict(model.sha256_checksums)
        sources[role] = (Path(model.model_dir), {name: checksums[name] for name in RUNTIME_FILES})
    with staged_models(sources) as staged:
        return construct(staged)
