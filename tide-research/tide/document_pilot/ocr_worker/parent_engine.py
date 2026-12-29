"""M-F: parent-side engine integration for the isolated OCR worker.

This is the smallest clean layer that lets the existing Document Pilot OCR seam
(:class:`tide.document_pilot.ocr.OCREngine` / :class:`OCRAdapter`) run against a
broker-managed, isolated worker instead of an in-process OCR library. It invents no
second worker-management architecture and never bypasses the broker:

* **Control (channel 1, parent↔broker)** opens/cancels/closes a worker session via
  the M-B control contract. Two clients implement the same interface: an in-process
  client that calls the real :class:`Broker.handle_control` directly (dev/test, same
  account), and a named-pipe client that speaks the control pipe. The broker remains
  the sole authority for worker lifecycle and termination.
* **Data (channel 3, parent↔worker)** carries image bytes directly to the worker and
  OCR results directly back, framed per M-B over the worker-created named pipe. The
  broker never sees image bytes or OCR payloads. Image bytes travel as the frame's
  binary segment — never base64 inside JSON.

The engine fails closed: it verifies the worker's SID on the data pipe, binds every
request to a parent-chosen ``request_id`` and the session id, rejects any response
whose correlation, session, type or protocol version does not match, and rejects any
result that arrives after a request is cancelled, times out, or the worker is torn
down. A malformed or missing result raises a text-free failure — it is never turned
into a silent empty-OCR success. Error text carries no paths, nonces or SIDs.

What this layer does NOT do (scope / other milestones): it does not provision the
``NT SERVICE\\EkosOcr`` account or prove cross-account isolation (M-G), run real OCR
or download models (the approved-model list is empty by design), own Job Objects or
terminate workers (that is the broker, M-E), or perform final acceptance (M-H).
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import struct
import threading
from typing import Protocol

from . import protocol
from . import win32
from .protocol import Channel, MessageType, ProtocolError, build_message
from ..ocr import (
    OCRDiagnostic, OCRLimits, OCRLine, OCRPageResult, OCRRequest, OCRTextBlock, OCRWord,
)

ENGINE_NAME = "ocr-worker-broker"
ENGINE_VERSION = "mf-1"


class ParentEngineError(ValueError):
    """Text-free failure boundary for the parent integration.

    Never carries upstream exception text, filesystem paths, nonces or SIDs. The
    existing :class:`OCRAdapter` maps any engine failure to its own
    ``OCRExecutionError`` so the document-processing fallback (OCR is a separate,
    optional derivative) is preserved and observable.
    """


# --- model-set payload ------------------------------------------------------
def models_payload(models) -> dict:
    """Build the M-B ``open_session`` model-set from model artifact configs.

    Each model exposes ``role``, ``model_id``, ``model_version`` and
    ``fingerprint()`` (the M-D :class:`ModelArtifactConfig` shape). The broker
    re-validates every entry against its own approved catalog; a name alone selects
    nothing.
    """
    payload = {m.role: {"name": m.model_id, "fingerprint": m.fingerprint(),
                        "version": m.model_version} for m in models}
    if not protocol._check_model_set(payload):
        raise ParentEngineError("invalid model set")
    return payload


@dataclass(frozen=True)
class BrokerSessionHandle:
    """What the parent learns from ``open_session_ack``: everything it needs to reach
    the worker on channel 3, and nothing the broker should not have disclosed."""
    session_id: str
    nonce: str
    data_pipe_name: str


# --- control clients (channel 1) -------------------------------------------
class BrokerControlClient(Protocol):
    """Parent→broker control interface. Implementations never manage workers
    themselves; they only drive the broker's own control contract."""

    worker_sid: str | None

    def open_session(self, models) -> BrokerSessionHandle: ...
    def cancel(self, session_id: str, target_request_id: str) -> None: ...
    def close_session(self, session_id: str) -> None: ...
    def ping(self) -> bool: ...


class InProcessBrokerControlClient:
    """Drives a :class:`Broker` in this process via its real control dispatch.

    This is a legitimate dev/test configuration (parent and broker share a process
    and account). It still goes through ``Broker.handle_control`` — parent-SID
    authorization, model re-validation and lifecycle are all the real broker's — so
    it does not weaken any M-E guarantee. Because it is in-process, it can also wire
    the broker's own request-deadline watchdog (``begin_request``/``end_request``),
    which has no control-channel message in M-B (see the doc's deferred note).
    """

    def __init__(self, broker, parent_sid: str):
        self._broker = broker
        self._parent_sid = parent_sid
        self.worker_sid = broker.identity.worker_sid

    def open_session(self, models) -> BrokerSessionHandle:
        msg = build_message(MessageType.OPEN_SESSION, channel=Channel.CONTROL,
                            request_id=protocol.new_request_id(),
                            payload={"models": models_payload(models)})
        reply = self._broker.handle_control(self._parent_sid, msg)
        return _handle_open_reply(reply)

    def cancel(self, session_id: str, target_request_id: str) -> None:
        msg = build_message(MessageType.CANCEL, channel=Channel.CONTROL, session_id=session_id,
                            request_id=protocol.new_request_id(),
                            payload={"target_request_id": target_request_id})
        self._broker.handle_control(self._parent_sid, msg)

    def close_session(self, session_id: str) -> None:
        msg = build_message(MessageType.CLOSE, channel=Channel.CONTROL, session_id=session_id)
        self._broker.handle_control(self._parent_sid, msg)

    def ping(self) -> bool:
        reply = self._broker.handle_control(
            self._parent_sid,
            build_message(MessageType.PING, channel=Channel.CONTROL, request_id=protocol.new_request_id()))
        return reply is not None and reply.type is MessageType.PONG

    # In-process defense-in-depth: arm/disarm the broker's wall-clock request
    # watchdog so a stuck worker is torn down even if the parent-side wait fails.
    def begin_request(self, session_id: str, request_id: str, deadline_s: float) -> None:
        self._broker.begin_request(session_id, request_id, deadline_s)

    def end_request(self, session_id: str, request_id: str) -> None:
        self._broker.end_request(session_id, request_id)


class PipeBrokerControlClient:
    """Speaks the broker control pipe (channel 1) as a real client.

    Request/reply is correlated by ``request_id``. ``expected_worker_sid`` must be
    supplied so the session can verify the data-pipe peer; it is not disclosed over
    the wire. This client cannot wire the broker's in-process request watchdog
    (no M-B control message exists for it); the parent-side deadline still applies.
    """

    def __init__(self, *, expected_worker_sid: str, pipe_name: str = win32.CONTROL_PIPE_NAME,
                 expected_broker_sid: str | None = None):
        self.worker_sid = expected_worker_sid
        self._pipe_name = pipe_name
        self._expected_broker_sid = expected_broker_sid
        self._conn = None
        self._lock = threading.Lock()

    def _connect(self):
        if self._conn is None:
            conn = win32.connect_pipe_client(self._pipe_name, channel=Channel.CONTROL)
            if self._expected_broker_sid is not None:
                try:
                    conn.verify_peer_sid([self._expected_broker_sid])
                except win32.Win32Error:
                    conn.abort()
                    raise ParentEngineError("broker identity is not authorized") from None
            self._conn = conn
        return self._conn

    def _roundtrip(self, message: protocol.Message) -> protocol.Message:
        with self._lock:
            conn = self._connect()
            try:
                conn.transport.send(message)
                reply = conn.transport.recv()
            except (win32.Win32Error, ProtocolError) as exc:
                raise ParentEngineError("broker control exchange failed") from exc
            if message.request_id is not None and reply.request_id not in (None, message.request_id):
                raise ParentEngineError("broker reply correlation mismatch")
            return reply

    def open_session(self, models) -> BrokerSessionHandle:
        reply = self._roundtrip(build_message(
            MessageType.OPEN_SESSION, channel=Channel.CONTROL, request_id=protocol.new_request_id(),
            payload={"models": models_payload(models)}))
        return _handle_open_reply(reply)

    def cancel(self, session_id: str, target_request_id: str) -> None:
        self._roundtrip(build_message(
            MessageType.CANCEL, channel=Channel.CONTROL, session_id=session_id,
            request_id=protocol.new_request_id(), payload={"target_request_id": target_request_id}))

    def close_session(self, session_id: str) -> None:
        with self._lock:
            if self._conn is None:
                return
            try:
                self._conn.transport.send(build_message(
                    MessageType.CLOSE, channel=Channel.CONTROL, session_id=session_id))
            except (win32.Win32Error, ProtocolError):
                pass

    def ping(self) -> bool:
        reply = self._roundtrip(build_message(
            MessageType.PING, channel=Channel.CONTROL, request_id=protocol.new_request_id()))
        return reply.type is MessageType.PONG

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.abort()
                finally:
                    self._conn = None


def _handle_open_reply(reply) -> BrokerSessionHandle:
    if reply is None:
        raise ParentEngineError("broker returned no reply to open_session")
    if reply.type is MessageType.ERROR:
        # Surface a bounded, non-sensitive signal. "busy" is retryable at the caller's
        # discretion; everything else is a plain denial.
        retryable = bool(reply.payload.get("retryable"))
        raise ParentEngineError("broker refused the session"
                                + (" (busy)" if retryable else ""))
    if reply.type is not MessageType.OPEN_SESSION_ACK:
        raise ParentEngineError("unexpected broker control reply")
    return BrokerSessionHandle(reply.session_id, reply.nonce, reply.payload["data_pipe"])


# --- image dimensions (header-only; never decodes pixels, never OCR) --------
def probe_image_dimensions(data: bytes) -> tuple[int, int]:
    """Return ``(width, height)`` from an encoded image's header.

    Supports PNG, GIF, BMP and JPEG by reading only header bytes — it decodes no
    pixels and performs no OCR. Fails closed (raises) on anything it cannot parse,
    so a request is never sent with fabricated dimensions.
    """
    try:
        if data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
            w, h = struct.unpack(">II", data[16:24])
            return _checked(w, h)
        if data[:6] in (b"GIF87a", b"GIF89a"):
            w, h = struct.unpack("<HH", data[6:10])
            return _checked(w, h)
        if data[:2] == b"BM":
            w, h = struct.unpack("<ii", data[18:26])
            return _checked(w, abs(h))
        if data[:2] == b"\xff\xd8":  # JPEG: walk the marker segments to a SOF frame
            i, n = 2, len(data)
            while i + 9 < n:
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    return _checked(w, h)
                if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                    i += 2
                    continue
                seg = struct.unpack(">H", data[i + 2:i + 4])[0]
                i += 2 + seg
    except (struct.error, IndexError):
        raise ParentEngineError("image header could not be read") from None
    raise ParentEngineError("unsupported or malformed image header")


def _checked(width: int, height: int) -> tuple[int, int]:
    if not (isinstance(width, int) and isinstance(height, int) and width > 0 and height > 0):
        raise ParentEngineError("image dimensions are invalid")
    return width, height


# --- one worker session, its data channel, and request correlation ----------
class OcrWorkerSession:
    """Owns one broker-backed worker session and its channel-3 data connection.

    Enforces exactly one in-flight request, binds every request to a parent-chosen
    ``request_id`` and the session id, and rejects stale/late/mismatched results.
    A successful request leaves the session live for the next request; a timeout,
    cancellation, worker crash or protocol violation ends the session (the broker
    tears the worker down), after which the session is closed and unusable.
    """

    def __init__(self, control: BrokerControlClient, handle: BrokerSessionHandle, *,
                 request_deadline_s: float = 120.0, connect_deadline_s: float = 10.0,
                 limits: protocol.Limits = protocol.DEFAULT_LIMITS,
                 ocr_limits: OCRLimits | None = None, clock=None):
        self._control = control
        self.handle = handle
        self._request_deadline_s = request_deadline_s
        self._connect_deadline_s = connect_deadline_s
        self._limits = limits
        self._ocr_limits = ocr_limits or OCRLimits()
        self._clock = clock or __import__("time").monotonic
        self._conn = None
        self._lock = threading.Lock()
        self._active_request_id: str | None = None
        self._issued: set[str] = set()
        self._closed = False
        self._failed = False

    # --- connection --------------------------------------------------------
    def _ensure_connected(self) -> None:
        if self._conn is not None:
            return
        try:
            conn = win32.connect_pipe_client(self.handle.data_pipe_name, channel=Channel.DATA,
                                             limits=self._limits)
        except win32.Win32Error:
            raise ParentEngineError("worker data channel is unavailable") from None
        expected = getattr(self._control, "worker_sid", None)
        if expected is not None:
            try:
                conn.verify_peer_sid([expected])
            except win32.Win32Error:
                conn.abort()
                raise ParentEngineError("data-channel peer is not the authorized worker") from None
        self._conn = conn

    # --- submit ------------------------------------------------------------
    def submit(self, image_bytes: bytes, *, width: int, height: int,
               request_id: str | None = None, deadline_s: float | None = None) -> dict:
        """Send one OCR request over channel 3 and return the validated response
        payload (``blocks``/``lines``/``diagnostics``). Raises :class:`ParentEngineError`
        on any failure, timeout, cancellation or protocol violation."""
        with self._lock:
            if self._closed or self._failed:
                raise ParentEngineError("session is no longer usable")
            if self._active_request_id is not None:
                raise ParentEngineError("a request is already in flight on this session")
            if not isinstance(image_bytes, (bytes, bytearray)) or not image_bytes:
                raise ParentEngineError("image payload is empty")
            if len(image_bytes) > self._limits.max_binary_bytes:
                raise ParentEngineError("image payload exceeds the transport limit")
            rid = request_id or protocol.new_request_id()
            if not (isinstance(rid, str) and protocol._REQUEST_RE.match(rid)) or rid in self._issued:
                raise ParentEngineError("invalid or reused request identifier")
            deadline_s = deadline_s or self._request_deadline_s
            self._ensure_connected()
            try:
                request = build_message(
                    MessageType.OCR_REQUEST, channel=Channel.DATA, session_id=self.handle.session_id,
                    request_id=rid, nonce=self.handle.nonce, binary=bytes(image_bytes),
                    payload={"image_sha256": sha256(bytes(image_bytes)).hexdigest(),
                             "image_len": len(image_bytes), "width": int(width), "height": int(height)},
                    limits=self._limits)
            except ProtocolError:
                raise ParentEngineError("request could not be framed") from None
            self._active_request_id = rid
            self._issued.add(rid)

        # Arm the broker's own request watchdog where the control client supports it.
        begin = getattr(self._control, "begin_request", None)
        if begin is not None:
            try:
                begin(self.handle.session_id, rid, deadline_s)
            except Exception:
                pass
        try:
            return self._exchange(request, rid, deadline_s)
        finally:
            end = getattr(self._control, "end_request", None)
            if end is not None:
                try:
                    end(self.handle.session_id, rid)
                except Exception:
                    pass

    def _exchange(self, request: protocol.Message, rid: str, deadline_s: float) -> dict:
        result: dict = {}
        done = threading.Event()

        def _reader():
            try:
                self._conn.transport.send(request)
                while True:
                    message = self._conn.transport.recv()
                    verdict = self._classify(message, rid)
                    if verdict is _STRAY:
                        continue
                    result["message"] = message
                    result["verdict"] = verdict
                    break
            except _ProtocolViolation as exc:
                result["error"] = str(exc)
                result["violation"] = True
            except (win32.PipeEOF, win32.PipeTruncated, win32.BrokenPipe):
                result["error"] = "worker data channel closed"
            except win32.Win32Error:
                result["error"] = "worker data channel failed"
            except ProtocolError:
                result["error"] = "worker sent a malformed frame"
            finally:
                done.set()

        reader = threading.Thread(target=_reader, name="ocr-parent-reader", daemon=True)
        reader.start()

        timed_out = not done.wait(deadline_s)
        if timed_out:
            # Deadline exceeded: the broker is the authority — cancel (which tears the
            # worker down) and abandon the request so a late result is rejected. The
            # torn-down worker breaks the pipe, which unblocks the reader. We join the
            # reader BEFORE closing our handle so there is never a CloseHandle racing a
            # pending ReadFile (the M-E teardown lesson, parent side).
            self._mark_failed_and_cancel(rid)
        reader.join(timeout=5)
        with self._lock:
            if not self._failed:
                self._active_request_id = None
        if timed_out:
            self._close_conn()
            raise ParentEngineError("request timed out")
        if "error" in result:
            # A protocol violation or a channel failure during an active request ends
            # the session (fail closed); never a silent empty-OCR success.
            self._mark_failed_and_cancel(rid)
            self._close_conn()
            raise ParentEngineError(result["error"])
        if result["verdict"] is _WORKER_ERROR:
            self._mark_failed_and_cancel(rid)
            self._close_conn()
            raise ParentEngineError("worker rejected the request")
        return {"blocks": result["message"].payload["blocks"],
                "lines": result["message"].payload["lines"],
                "diagnostics": result["message"].payload["diagnostics"]}

    def _classify(self, message: protocol.Message, rid: str):
        """Fail-closed correlation check for a frame on the data channel."""
        if message.session_id != self.handle.session_id:
            raise _ProtocolViolation("response session mismatch")
        if message.type is MessageType.OCR_RESPONSE:
            if message.request_id == rid:
                return _MATCH
            if message.request_id in self._issued:
                return _STRAY   # a late/duplicate result for an older request: drop it
            raise _ProtocolViolation("response request mismatch")
        if message.type is MessageType.ERROR:
            if message.request_id == rid:
                return _WORKER_ERROR
            return _STRAY       # an error for an older/unknown request: ignore
        raise _ProtocolViolation("unexpected message on data channel")

    def _mark_failed_and_cancel(self, rid: str) -> None:
        """Mark the session failed and ask the broker to cancel/tear down the worker.
        Does NOT close the data connection — callers close it only after the reader
        thread has been joined, so CloseHandle never races a pending ReadFile."""
        with self._lock:
            if self._failed:
                return
            self._failed = True
            self._active_request_id = None
        try:
            self._control.cancel(self.handle.session_id, rid)
        except Exception:
            pass

    # --- cancellation / close ---------------------------------------------
    def cancel_active(self) -> None:
        """Cancel the in-flight request (if any) through the broker and end the
        session. Safe to call repeatedly."""
        with self._lock:
            rid = self._active_request_id
        self._mark_failed_and_cancel(rid or protocol.new_request_id())
        self._close_conn()

    def close(self) -> None:
        """Idempotent, bounded close: ask the broker to retire the worker and drop the
        data connection. Never raises."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
        try:
            self._control.close_session(self.handle.session_id)
        except Exception:
            pass
        self._close_conn()

    def _close_conn(self) -> None:
        conn, self._conn = self._conn, None
        if conn is not None:
            try:
                conn.abort()   # bounded teardown: no FlushFileBuffers against a dead worker
            except Exception:
                pass

    @property
    def closed(self) -> bool:
        return self._closed or self._failed


# Correlation verdicts / internal signal.
_MATCH = "match"
_STRAY = "stray"
_WORKER_ERROR = "worker_error"


class _ProtocolViolation(Exception):
    """Internal: a data-channel frame violated correlation/type expectations."""


# --- the OCREngine the existing OCRAdapter drives ---------------------------
class BrokerOcrEngine:
    """An :class:`tide.document_pilot.ocr.OCREngine` backed by a broker-managed worker.

    Plugs straight into the existing :class:`OCRAdapter`: it validates the request,
    routes the image over channel 3, validates and correlates the response, and
    adapts it to :class:`OCRPageResult`. It never downloads models, never runs OCR
    in-process, and never relays image bytes through the broker.

    A session is opened lazily and reused for sequential requests; if a session ends
    (timeout/crash/violation) the next request opens a fresh one. There is no
    unbounded retry: a single failed request raises, it is not re-sent.
    """

    name = ENGINE_NAME

    def __init__(self, control: BrokerControlClient, models, *, version: str = ENGINE_VERSION,
                 request_deadline_s: float = 120.0, limits: protocol.Limits = protocol.DEFAULT_LIMITS,
                 ocr_limits: OCRLimits | None = None, dimension_prober=probe_image_dimensions,
                 session_factory=None):
        self._control = control
        self._models = tuple(models)
        self.version = version
        self.model_name = ";".join(f"{m.role}={m.model_id}" for m in self._models)
        self.model_version = ";".join(f"{m.role}={m.model_version}" for m in self._models)
        self._request_deadline_s = request_deadline_s
        self._limits = limits
        self._ocr_limits = ocr_limits or OCRLimits()
        self._probe = dimension_prober
        self._session_factory = session_factory or self._default_session
        self._session: OcrWorkerSession | None = None
        self._lock = threading.Lock()

    def _default_session(self) -> OcrWorkerSession:
        handle = self._control.open_session(self._models)
        return OcrWorkerSession(self._control, handle, request_deadline_s=self._request_deadline_s,
                                limits=self._limits, ocr_limits=self._ocr_limits)

    def _acquire_session(self) -> OcrWorkerSession:
        with self._lock:
            if self._session is None or self._session.closed:
                self._session = self._session_factory()
            return self._session

    def recognize(self, request: OCRRequest) -> OCRPageResult:
        content = request.content_bytes
        if not isinstance(content, (bytes, bytearray)) or not content:
            raise ParentEngineError("OCR request has no image bytes")
        if len(content) > self._ocr_limits.max_input_bytes:
            raise ParentEngineError("image exceeds the OCR input limit")
        if sha256(bytes(content)).hexdigest() != request.input_content_digest:
            raise ParentEngineError("image digest does not match the request")
        width, height = self._probe(bytes(content))
        if width > self._ocr_limits.max_dimension or height > self._ocr_limits.max_dimension:
            raise ParentEngineError("image dimensions exceed the OCR limit")

        session = self._acquire_session()
        try:
            payload = session.submit(bytes(content), width=width, height=height,
                                     deadline_s=self._request_deadline_s)
        except ParentEngineError:
            with self._lock:
                if self._session is session:
                    self._session = None
            session.close()   # retire the failed session cleanly (idempotent, bounded)
            raise
        return self._to_page_result(request, payload)

    def _to_page_result(self, request: OCRRequest, payload: dict) -> OCRPageResult:
        try:
            blocks = tuple(OCRTextBlock(b["text"], tuple(b["box"]), b["confidence"])
                           for b in payload["blocks"])
            lines = tuple(OCRLine(l["text"], tuple(l["box"]), l["confidence"],
                                  tuple(OCRWord(w["text"], tuple(w["box"]), w["confidence"])
                                        for w in l["words"]))
                          for l in payload["lines"])
            diagnostics = tuple(OCRDiagnostic(d["code"], d["message"], d["severity"])
                                for d in payload["diagnostics"])
        except (KeyError, TypeError, ValueError):
            raise ParentEngineError("worker response could not be adapted") from None
        return OCRPageResult(request=request, engine_name=self.name, engine_version=self.version,
                             model_name=self.model_name, model_version=self.model_version,
                             preprocessing_version=request.preprocessing_version,
                             blocks=blocks, lines=lines, diagnostics=diagnostics)

    def close(self) -> None:
        with self._lock:
            session, self._session = self._session, None
        if session is not None:
            session.close()
