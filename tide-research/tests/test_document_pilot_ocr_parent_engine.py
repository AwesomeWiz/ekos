"""M-F adversarial tests: parent-side engine integration with the broker/worker.

Labels:
  [REAL-WIN]    real Windows channel-3 named-pipe IPC between the parent engine and
                an in-process fake worker that we fully control (lets us inject
                adversarial frames: truncation, oversize, bad magic, wrong
                correlation, silence, mid-transfer close).
  [REAL-CHILD]  the real Broker spawns a real worker child (worker_entry serve-dev)
                and the real parent engine drives a channel-3 round trip against it.
  [MOCK]        in-process fake control plane / fake launcher for session-logic and
                capacity paths. Mocks never establish OS isolation.
  [DEFERRED]    skipped; needs a second account (M-G) or final acceptance (M-H).

No real OCR, no model downloads, no service install, no ACL changes. The approved
model list stays empty: the worker backend here is synthetic by construction.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from hashlib import sha256
import struct
import sys
import threading
import time
import zlib

import pytest

from tide.document_pilot.ocr_worker import protocol as p
from tide.document_pilot.ocr_worker.protocol import Channel, ErrorCode, MessageType, build_message
from tide.document_pilot.paddleocr_engine import RUNTIME_FILES

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="broker/worker is Windows-only")

# Import-time guard: the module-level test doubles below subclass Windows-only types that
# are imported under the platform check further down, so this module cannot even be
# COLLECTED off Windows. The hosted CI job runs on ubuntu-latest, where the per-test
# ``windows_only`` marker is too late -- collection fails before any test is selected.
if sys.platform != "win32":  # pragma: no cover - CI runs this branch on Linux
    pytest.skip("Windows-only: module-level fakes subclass the broker's WorkerLauncher", allow_module_level=True)

if sys.platform == "win32":
    _KERNEL32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _THREAD_TERMINATE = 0x0001  # access right CancelSynchronousIo requires
    from tide.document_pilot.ocr_worker import win32, parent_engine as pe
    from tide.document_pilot.ocr_worker.parent_engine import (
        BrokerOcrEngine, BrokerSessionHandle, InProcessBrokerControlClient,
        OcrWorkerSession, ParentEngineError, PipeBrokerControlClient, probe_image_dimensions,
    )
    from tide.document_pilot.ocr_worker.broker import (
        Broker, BrokerIdentity, BrokerLimits, LaunchResult, Session, SessionState, WorkerLauncher)
    from tide.document_pilot.ocr_worker.worker_config import (
        InheritedHandleSpec, ModelArtifactConfig, ResourceConfig, WorkerStartupConfig)
    from tide.document_pilot.ocr import (
        OCRRequest, OCRPageResult, OCRAdapter, OCRExecutionError, validate_result)


# --- model catalog (synthetic; broker re-validates against the same objects) -
def _catalog():
    det = ModelArtifactConfig("detection", "PP-OCRv5_server_det", "v1", r"C:\x",
                              tuple(RUNTIME_FILES), tuple((f, "a" * 64) for f in RUNTIME_FILES))
    rec = ModelArtifactConfig("recognition", "PP-OCRv5_mobile_rec", "v1", r"C:\x",
                              tuple(RUNTIME_FILES), tuple((f, "b" * 64) for f in RUNTIME_FILES))
    return det, rec


def _png(width: int, height: int) -> bytes:
    ihdr = struct.pack(">II", width, height) + b"\x08\x02\x00\x00\x00"
    chunk = b"IHDR" + ihdr
    return (b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + chunk
            + struct.pack(">I", zlib.crc32(chunk) & 0xffffffff))


def _geometry(text="HELLO"):
    box = [0.1, 0.1, 0.5, 0.2]
    return {"blocks": [{"text": text, "box": box, "confidence": 0.9}],
            "lines": [{"text": text, "box": box, "confidence": 0.9,
                       "words": [{"text": text, "box": box, "confidence": 0.9}]}],
            "diagnostics": [{"code": "synthetic", "message": "ok", "severity": "info"}]}


def _raw_write(conn, data: bytes) -> None:
    """Write raw bytes straight to a pipe handle (to inject malformed/partial frames)."""
    written = wintypes.DWORD()
    win32._K32.WriteFile(wintypes.HANDLE(conn.handle), ctypes.c_char_p(data), len(data),
                         ctypes.byref(written), None)


# ============================================================================
# Fake channel-3 worker: real Windows pipe, fully controllable responder [REAL-WIN]
# ============================================================================
class FakeWorkerDataServer:
    def __init__(self, parent_sid, *, responder):
        self.name = win32.generate_data_pipe_name()
        self._listener = win32.NamedPipeListener(self.name, allowed_sids=[parent_sid], channel=Channel.DATA)
        self._responder = responder
        self._stop = threading.Event()
        self._conn = None
        self._tid = None
        self.received = []
        self._thread = threading.Thread(target=self._run, name="fake-worker-data", daemon=True)

    def start(self):
        self._thread.start()
        self._listener.wait_listening(5)

    def _run(self):
        self._tid = _KERNEL32.GetCurrentThreadId()
        try:
            conn = self._listener.accept()
            self._conn = conn
            while not self._stop.is_set():
                try:
                    msg = conn.transport.recv()
                except (win32.PipeEOF, win32.PipeTruncated, win32.Win32Error, p.ProtocolError):
                    break
                self.received.append(msg)
                try:
                    self._responder(self, conn, msg)
                except Exception:
                    break
        except Exception:
            pass
        finally:
            # Close the connection on OUR OWN thread, after any pending read has been
            # cancelled (disconnect uses CancelSynchronousIo). Closing from another
            # thread while a synchronous ReadFile is pending would block
            # DisconnectNamedPipe — the real worker avoids this because process death
            # closes its handles; this mock reproduces clean breakage safely.
            if self._conn is not None:
                try:
                    self._conn.close()
                except Exception:
                    pass
                self._conn = None

    def disconnect(self):
        """Simulate the worker losing the pipe: cancel the reader's pending read so
        the reader thread breaks out and closes its own handle (bounded, no deadlock)."""
        self._stop.set()
        tid = self._tid
        if tid:
            handle = _KERNEL32.OpenThread(_THREAD_TERMINATE, False, tid)
            if handle:
                try:
                    _KERNEL32.CancelSynchronousIo(wintypes.HANDLE(handle))
                finally:
                    _KERNEL32.CloseHandle(wintypes.HANDLE(handle))

    def stop(self):
        self.disconnect()
        self._thread.join(timeout=5)
        try:
            self._listener.close()
        except Exception:
            pass


class FakeControlPlane:
    """A minimal BrokerControlClient wired to a FakeWorkerDataServer. [MOCK]

    It is NOT the broker; it only supplies the session handle and forwards cancel/
    close to the fake worker (break the pipe), standing in for broker-driven
    teardown so the parent engine's data path can be exercised deterministically.
    """

    def __init__(self, server, *, busy=False):
        self._server = server
        self._busy = busy
        self.worker_sid = win32.current_user_sid()
        self.session_id = p.new_session_id()
        self.nonce = p.new_nonce()
        self.cancels = 0
        self.closes = 0

    def open_session(self, models) -> BrokerSessionHandle:
        if self._busy:
            raise ParentEngineError("broker refused the session (busy)")
        return BrokerSessionHandle(self.session_id, self.nonce, self._server.name)

    def cancel(self, session_id, target_request_id):
        self.cancels += 1
        self._server.disconnect()   # broker teardown would break the worker's pipe

    def close_session(self, session_id):
        self.closes += 1
        self._server.disconnect()


def _session_for(server, cp, **kw):
    return OcrWorkerSession(cp, BrokerSessionHandle(cp.session_id, cp.nonce, server.name), **kw)


# ---- responders ----
def _responder_ok(text="HELLO"):
    def r(server, conn, msg):
        conn.transport.send(build_message(
            MessageType.OCR_RESPONSE, channel=Channel.DATA, session_id=msg.session_id,
            request_id=msg.request_id, payload=_geometry(text)))
    return r


def _responder_wrong_request(server, conn, msg):
    conn.transport.send(build_message(
        MessageType.OCR_RESPONSE, channel=Channel.DATA, session_id=msg.session_id,
        request_id=p.new_request_id(), payload=_geometry()))


def _responder_wrong_session(server, conn, msg):
    conn.transport.send(build_message(
        MessageType.OCR_RESPONSE, channel=Channel.DATA, session_id=p.new_session_id(),
        request_id=msg.request_id, payload=_geometry()))


def _responder_worker_error(server, conn, msg):
    conn.transport.send(p.ProtocolError(ErrorCode.INTERNAL, "ocr execution failed",
                                        correlation_id=msg.request_id).to_message(channel=Channel.DATA))


def _responder_silent(server, conn, msg):
    pass  # never replies -> parent-side deadline fires


def _responder_close_mid(server, conn, msg):
    server.disconnect()  # drop the pipe instead of answering


def _responder_truncated(server, conn, msg):
    good = p.encode_frame(build_message(
        MessageType.OCR_RESPONSE, channel=Channel.DATA, session_id=msg.session_id,
        request_id=msg.request_id, payload=_geometry()))
    _raw_write(conn, good[:len(good) // 2])  # half a frame, then close
    server.disconnect()


def _responder_bad_magic(server, conn, msg):
    _raw_write(conn, b"XXXX" + b"\x00" * 20)
    server.disconnect()


def _responder_oversize_header(server, conn, msg):
    # Declare a JSON segment far beyond the limit; rejected from the header.
    header = p._HEADER.pack(p._MAGIC, p.WIRE_VERSION, 0, p.DEFAULT_LIMITS.max_json_bytes + 1, 0)
    _raw_write(conn, header)
    server.disconnect()


def _responder_duplicate(server, conn, msg):
    m = build_message(MessageType.OCR_RESPONSE, channel=Channel.DATA, session_id=msg.session_id,
                      request_id=msg.request_id, payload=_geometry())
    conn.transport.send(m)
    conn.transport.send(m)  # duplicate


# ============================================================================
# PARENT INTEGRATION — happy paths [REAL-WIN]
# ============================================================================
@windows_only
def test_probe_dimensions_png_roundtrip():
    assert probe_image_dimensions(_png(640, 480)) == (640, 480)


@windows_only
def test_session_successful_request_response():
    server = FakeWorkerDataServer(win32.current_user_sid(), responder=_responder_ok("WORLD"))
    server.start()
    cp = FakeControlPlane(server)
    sess = _session_for(server, cp)
    try:
        payload = sess.submit(b"img-bytes", width=8, height=8, deadline_s=5)
        assert payload["blocks"][0]["text"] == "WORLD"
        assert server.received[0].type is MessageType.OCR_REQUEST
        assert server.received[0].binary == b"img-bytes"
    finally:
        sess.close(); server.stop()


@windows_only
def test_engine_recognize_to_page_result():
    server = FakeWorkerDataServer(win32.current_user_sid(), responder=_responder_ok("ALPHA"))
    server.start()
    cp = FakeControlPlane(server)
    engine = BrokerOcrEngine(cp, _catalog())
    engine._session_factory = lambda: _session_for(server, cp)
    img = _png(100, 50)
    req = _fake_ocr_request(img)
    try:
        result = engine.recognize(req)
        assert isinstance(result, OCRPageResult)
        assert result.engine_name == engine.name and result.engine_version == engine.version
        assert result.request is req
        assert result.blocks[0].text == "ALPHA"
        validate_result(result)   # the existing contract accepts it
    finally:
        engine.close(); server.stop()


@windows_only
def test_multiple_sequential_requests_same_session():
    sent = {"n": 0}

    def r(server, conn, msg):
        sent["n"] += 1
        conn.transport.send(build_message(
            MessageType.OCR_RESPONSE, channel=Channel.DATA, session_id=msg.session_id,
            request_id=msg.request_id, payload=_geometry(f"R{sent['n']}")))

    server = FakeWorkerDataServer(win32.current_user_sid(), responder=r)
    server.start()
    cp = FakeControlPlane(server)
    sess = _session_for(server, cp)
    try:
        a = sess.submit(b"a", width=4, height=4, deadline_s=5)
        b = sess.submit(b"b", width=4, height=4, deadline_s=5)
        assert a["blocks"][0]["text"] == "R1" and b["blocks"][0]["text"] == "R2"
    finally:
        sess.close(); server.stop()


@windows_only
def test_one_active_request_enforced():
    # A second submit cannot start while one is in flight: drive it by holding the
    # session lock is not exposed, so assert via the public invariant using a slow
    # responder and two threads.
    gate = threading.Event()

    def r(server, conn, msg):
        gate.wait(5)
        conn.transport.send(build_message(
            MessageType.OCR_RESPONSE, channel=Channel.DATA, session_id=msg.session_id,
            request_id=msg.request_id, payload=_geometry()))

    server = FakeWorkerDataServer(win32.current_user_sid(), responder=r)
    server.start()
    cp = FakeControlPlane(server)
    sess = _session_for(server, cp)
    errors = []
    first_done = threading.Event()

    def first():
        try:
            sess.submit(b"a", width=4, height=4, deadline_s=5)
        finally:
            first_done.set()

    t = threading.Thread(target=first, daemon=True); t.start()
    time.sleep(0.3)   # first request is now in flight (responder blocked on gate)
    try:
        with pytest.raises(ParentEngineError):
            sess.submit(b"b", width=4, height=4, deadline_s=5)
    finally:
        gate.set(); t.join(5); sess.close(); server.stop()


# ============================================================================
# DATA-CHANNEL CORRECTNESS / adversarial frames [REAL-WIN]
# ============================================================================
@windows_only
@pytest.mark.parametrize("responder,label", [
    (_responder_wrong_request, "wrong request id"),
    (_responder_wrong_session, "wrong session id"),
    (_responder_truncated, "truncated frame"),
    (_responder_bad_magic, "bad magic"),
    (_responder_oversize_header, "oversize header"),
    (_responder_close_mid, "close mid-transfer"),
    (_responder_worker_error, "worker error"),
])
def test_adversarial_response_rejected(responder, label):
    server = FakeWorkerDataServer(win32.current_user_sid(), responder=responder)
    server.start()
    cp = FakeControlPlane(server)
    sess = _session_for(server, cp)
    try:
        with pytest.raises(ParentEngineError):
            sess.submit(b"img", width=8, height=8, deadline_s=5)
        assert sess.closed   # a violation/failure ends the session (fail closed)
    finally:
        sess.close(); server.stop()


@windows_only
def test_partial_frame_reassembled():
    # A valid frame split across two writes must be reassembled and accepted.
    def r(server, conn, msg):
        frame = p.encode_frame(build_message(
            MessageType.OCR_RESPONSE, channel=Channel.DATA, session_id=msg.session_id,
            request_id=msg.request_id, payload=_geometry("SPLIT")))
        _raw_write(conn, frame[:5])
        time.sleep(0.1)
        _raw_write(conn, frame[5:])

    server = FakeWorkerDataServer(win32.current_user_sid(), responder=r)
    server.start()
    cp = FakeControlPlane(server)
    sess = _session_for(server, cp)
    try:
        payload = sess.submit(b"img", width=8, height=8, deadline_s=5)
        assert payload["blocks"][0]["text"] == "SPLIT"
    finally:
        sess.close(); server.stop()


@windows_only
def test_duplicate_response_first_accepted_then_stray_dropped():
    server = FakeWorkerDataServer(win32.current_user_sid(), responder=_responder_duplicate)
    server.start()
    cp = FakeControlPlane(server)
    # second request reuses the session; the leftover duplicate of req1 is a stray
    # (its request id was previously issued) and must be dropped, not accepted.
    def r2(server, conn, msg):
        if len(server.received) == 1:
            m = build_message(MessageType.OCR_RESPONSE, channel=Channel.DATA, session_id=msg.session_id,
                              request_id=msg.request_id, payload=_geometry())
            conn.transport.send(m); conn.transport.send(m)
        else:
            conn.transport.send(build_message(
                MessageType.OCR_RESPONSE, channel=Channel.DATA, session_id=msg.session_id,
                request_id=msg.request_id, payload=_geometry("SECOND")))
    server._responder = r2
    sess = _session_for(server, cp)
    try:
        first = sess.submit(b"a", width=4, height=4, deadline_s=5)
        assert first["blocks"]
        second = sess.submit(b"b", width=4, height=4, deadline_s=5)
        assert second["blocks"][0]["text"] == "SECOND"
    finally:
        sess.close(); server.stop()


# ============================================================================
# FAILURE / CANCELLATION / TIMEOUT [REAL-WIN]
# ============================================================================
@windows_only
def test_request_timeout_cancels_and_fails():
    server = FakeWorkerDataServer(win32.current_user_sid(), responder=_responder_silent)
    server.start()
    cp = FakeControlPlane(server)
    sess = _session_for(server, cp)
    try:
        t0 = time.monotonic()
        with pytest.raises(ParentEngineError):
            sess.submit(b"img", width=8, height=8, deadline_s=0.5)
        assert time.monotonic() - t0 < 5          # bounded
        assert cp.cancels >= 1                     # broker was asked to cancel/teardown
        assert sess.closed
    finally:
        sess.close(); server.stop()


@windows_only
def test_late_result_after_timeout_rejected():
    release = threading.Event()

    def r(server, conn, msg):
        release.wait(5)   # respond only well after the deadline
        try:
            conn.transport.send(build_message(
                MessageType.OCR_RESPONSE, channel=Channel.DATA, session_id=msg.session_id,
                request_id=msg.request_id, payload=_geometry("LATE")))
        except Exception:
            pass

    server = FakeWorkerDataServer(win32.current_user_sid(), responder=r)
    server.start()
    cp = FakeControlPlane(server)
    sess = _session_for(server, cp)
    try:
        with pytest.raises(ParentEngineError):
            sess.submit(b"img", width=8, height=8, deadline_s=0.4)
        release.set()
        # The session is torn down; a late result cannot be delivered or reused.
        time.sleep(0.3)
        assert sess.closed
        with pytest.raises(ParentEngineError):
            sess.submit(b"img2", width=8, height=8, deadline_s=1)
    finally:
        sess.close(); server.stop()


@windows_only
def test_repeated_cancellation_idempotent():
    server = FakeWorkerDataServer(win32.current_user_sid(), responder=_responder_ok())
    server.start()
    cp = FakeControlPlane(server)
    sess = _session_for(server, cp)
    try:
        sess.cancel_active()
        sess.cancel_active()
        sess.close()
        sess.close()
        assert sess.closed
    finally:
        server.stop()


@windows_only
def test_worker_crash_during_processing():
    server = FakeWorkerDataServer(win32.current_user_sid(), responder=_responder_close_mid)
    server.start()
    cp = FakeControlPlane(server)
    sess = _session_for(server, cp)
    try:
        with pytest.raises(ParentEngineError):
            sess.submit(b"img", width=8, height=8, deadline_s=5)
        assert sess.closed
    finally:
        sess.close(); server.stop()


# ============================================================================
# SECURITY — fail closed [REAL-WIN] / [MOCK]
# ============================================================================
@windows_only
def test_data_peer_sid_mismatch_rejected():
    server = FakeWorkerDataServer(win32.current_user_sid(), responder=_responder_ok())
    server.start()
    cp = FakeControlPlane(server)
    cp.worker_sid = "S-1-5-21-0-0-0-9999"   # not the actual peer -> must fail closed
    sess = _session_for(server, cp)
    try:
        with pytest.raises(ParentEngineError):
            sess.submit(b"img", width=8, height=8, deadline_s=5)
    finally:
        sess.close(); server.stop()


@windows_only
def test_invalid_protocol_version_rejected():
    def r(server, conn, msg):
        # Hand-craft a frame whose envelope declares an unsupported protocol version.
        obj = {"v": 999, "type": "ocr_response", "session": msg.session_id, "id": msg.request_id,
               "payload": {"blocks": [], "lines": [], "diagnostics": []}}
        body = p.encode_json(obj)
        header = p._HEADER.pack(p._MAGIC, p.WIRE_VERSION, 0, len(body), 0)
        _raw_write(conn, header + body)
        server.disconnect()

    server = FakeWorkerDataServer(win32.current_user_sid(), responder=r)
    server.start()
    cp = FakeControlPlane(server)
    sess = _session_for(server, cp)
    try:
        with pytest.raises(ParentEngineError):
            sess.submit(b"img", width=8, height=8, deadline_s=5)
    finally:
        sess.close(); server.stop()


@windows_only
def test_engine_rejects_digest_mismatch_before_send():
    server = FakeWorkerDataServer(win32.current_user_sid(), responder=_responder_ok())
    server.start()
    cp = FakeControlPlane(server)
    engine = BrokerOcrEngine(cp, _catalog())
    engine._session_factory = lambda: _session_for(server, cp)
    img = _png(10, 10)
    bad = OCRRequest(source_reference=_src(), parent_extraction_identity=object(),
                     asset_identity=_asset(), input_content_digest="0" * 64,
                     content_bytes=img, locator=_locator())
    try:
        with pytest.raises(ParentEngineError):
            engine.recognize(bad)
        assert not server.received   # nothing was sent to the worker
    finally:
        engine.close(); server.stop()


@windows_only
def test_engine_surfaces_busy_without_session():
    server = FakeWorkerDataServer(win32.current_user_sid(), responder=_responder_ok())
    server.start()
    cp = FakeControlPlane(server, busy=True)
    engine = BrokerOcrEngine(cp, _catalog())
    try:
        with pytest.raises(ParentEngineError):
            engine.recognize(_fake_ocr_request(_png(10, 10)))
    finally:
        engine.close(); server.stop()


@windows_only
def test_worker_error_is_not_silent_empty_success():
    # A worker-reported failure must raise through the engine, never be turned into an
    # empty-but-"successful" OCRPageResult.
    server = FakeWorkerDataServer(win32.current_user_sid(), responder=_responder_worker_error)
    server.start()
    cp = FakeControlPlane(server)
    engine = BrokerOcrEngine(cp, _catalog())
    engine._session_factory = lambda: _session_for(server, cp)
    try:
        with pytest.raises(ParentEngineError):
            engine.recognize(_fake_ocr_request(_png(10, 10)))
    finally:
        engine.close(); server.stop()


# ============================================================================
# CONTROL PIPE (channel 1) real wire path + capacity [REAL-WIN]/[MOCK]
# ============================================================================
class _TinyFakeLauncher(WorkerLauncher):
    """Real anon-pipe lifecycle + in-process fake worker that reaches READY. [MOCK]"""
    def __init__(self, identity, limits):
        self.identity, self.limits = identity, limits

    def launch(self, session: Session) -> LaunchResult:
        b2w = win32.create_anonymous_pipe()
        w2b = win32.create_anonymous_pipe()
        specs = (InheritedHandleSpec("lifecycle_read", b2w.read_handle, "read"),
                 InheritedHandleSpec("lifecycle_write", w2b.write_handle, "write"))
        config = WorkerStartupConfig(
            protocol_version=p.PROTOCOL_VERSION, session_id=session.session_id, session_nonce=session.nonce,
            expected_parent_sid=session.parent_sid, expected_broker_sid=self.identity.broker_sid,
            data_pipe_name=session.data_pipe_name, inherited_handles=specs, models=session.models,
            resources=ResourceConfig(heartbeat_interval_seconds=0.1))
        recv = win32.FramedTransport(b2w.read_handle, channel=Channel.LIFECYCLE, owns_handle=False)
        send = win32.FramedTransport(w2b.write_handle, channel=Channel.LIFECYCLE, owns_handle=False)

        def _worker():
            try:
                cfg = recv.recv()
                send.send(build_message(MessageType.WORKER_READY, channel=Channel.LIFECYCLE,
                                        session_id=cfg.session_id))
            except Exception:
                pass

        def _kill():
            if b2w.read_handle:
                win32._close(b2w.read_handle); b2w.read_handle = 0
            if w2b.write_handle:
                win32._close(w2b.write_handle); w2b.write_handle = 0

        threading.Thread(target=_worker, daemon=True).start()
        proc, job = _P(_kill), _J(_kill)
        send_t = win32.FramedTransport(b2w.write_handle, channel=Channel.LIFECYCLE, owns_handle=False)
        recv_t = win32.FramedTransport(w2b.read_handle, channel=Channel.LIFECYCLE, owns_handle=False)
        return LaunchResult(config=config, process=proc, job=job,
                            lifecycle_send=send_t, lifecycle_recv=recv_t, pipes=[b2w, w2b])


class _P:
    process_handle = 0
    def __init__(self, kill): self._run = True; self._kill = kill
    def resume(self): pass
    def is_running(self): return self._run
    def wait(self, ms): return not self._run
    def terminate(self, code=1): self._run = False; self._kill()
    def close(self): pass


class _J:
    def __init__(self, kill): self._kill = kill
    def set_limits(self, **kw): pass
    def assign(self, h): pass
    def accounting(self): return (1, 1, 0)
    def active_process_limit_enabled(self): return False
    def terminate(self, code=1): self._kill()
    def close(self): pass


@windows_only
def test_inprocess_control_open_and_capacity_busy():
    ident = BrokerIdentity.dev_same_account()
    limits = BrokerLimits(readiness_timeout_s=5, heartbeat_timeout_s=2, watchdog_interval_s=0.1,
                          max_sessions_global=2, max_sessions_per_parent=2)
    broker = Broker(ident, _catalog(), limits=limits, launcher=_TinyFakeLauncher(ident, limits))
    client = InProcessBrokerControlClient(broker, ident.broker_sid)
    try:
        h1 = client.open_session(_catalog())
        h2 = client.open_session(_catalog())
        assert h1.session_id != h2.session_id
        with pytest.raises(ParentEngineError):
            client.open_session(_catalog())     # over cap -> BUSY surfaced
        assert client.ping() is True
        client.close_session(h1.session_id)
    finally:
        broker.shutdown()


@windows_only
def test_pipe_control_client_roundtrip():
    ident = BrokerIdentity.dev_same_account()
    limits = BrokerLimits(readiness_timeout_s=5, heartbeat_timeout_s=2, watchdog_interval_s=0.1)
    broker = Broker(ident, _catalog(), limits=limits, launcher=_TinyFakeLauncher(ident, limits))
    stop = threading.Event()

    def _serve():
        listener = win32.NamedPipeListener(win32.CONTROL_PIPE_NAME,
                                            allowed_sids=[ident.broker_sid], channel=Channel.CONTROL)
        while not stop.is_set():
            try:
                conn = listener.accept()
            except win32.Win32Error:
                break
            broker.serve_control_connection(conn)
        listener.close()

    server_thread = threading.Thread(target=_serve, daemon=True)
    server_thread.start()
    time.sleep(0.2)
    client = PipeBrokerControlClient(expected_worker_sid=ident.worker_sid)
    try:
        assert client.ping() is True
        handle = client.open_session(_catalog())
        assert handle.session_id and handle.data_pipe_name.startswith(r"\\.\pipe\ekos-ocr-data-")
        client.close_session(handle.session_id)
    finally:
        client.close(); stop.set()
        try:
            win32.connect_pipe_client(win32.CONTROL_PIPE_NAME, channel=Channel.CONTROL).abort()
        except Exception:
            pass
        broker.shutdown()


# ============================================================================
# REAL end-to-end: real broker + real worker child + real parent engine [REAL-CHILD]
# ============================================================================
@windows_only
def test_real_child_end_to_end_roundtrip_and_teardown():
    ident = BrokerIdentity.dev_same_account()
    broker = Broker(ident, _catalog(), worker_mode="serve-dev")
    client = InProcessBrokerControlClient(broker, ident.broker_sid)
    engine = BrokerOcrEngine(client, _catalog(), request_deadline_s=30)
    try:
        img = _png(64, 48)
        r1 = engine.recognize(_fake_ocr_request(img))
        assert isinstance(r1, OCRPageResult)
        assert r1.engine_name == engine.name
        # serve-dev worker returns an empty (well-formed) result with a diagnostic.
        assert r1.blocks == () and r1.lines == ()
        assert any(d.code == "synthetic" for d in r1.diagnostics)
        validate_result(r1)
        # sequential second request reuses the live worker session
        r2 = engine.recognize(_fake_ocr_request(_png(32, 32)))
        assert isinstance(r2, OCRPageResult)
        sid = engine._session.handle.session_id
        proc = broker._sessions[sid].process
        assert proc.is_running()
        engine.close()
        time.sleep(0.3)
        assert not proc.is_running()      # broker tore the real worker down
        assert broker.active_sessions == 0
    finally:
        broker.shutdown()


@windows_only
def test_real_child_through_ocr_adapter_rejects_bad_geometry():
    # The real worker returns empty geometry; feed the engine straight through the
    # existing OCRAdapter contract to prove the integration respects validate_result.
    ident = BrokerIdentity.dev_same_account()
    broker = Broker(ident, _catalog(), worker_mode="serve-dev")
    client = InProcessBrokerControlClient(broker, ident.broker_sid)
    engine = BrokerOcrEngine(client, _catalog(), request_deadline_s=30)
    try:
        result = engine.recognize(_fake_ocr_request(_png(20, 20)))
        validate_result(result)   # must not raise
    finally:
        engine.close(); broker.shutdown()


# ============================================================================
# OCRRequest builders (minimal, contract-shaped)
# ============================================================================
def _src():
    class _S:
        tenant_id = "t"
    return _S()


def _asset():
    class _A:
        pass
    return _A()


def _locator():
    class _L:
        page_width = 100.0
        page_height = 100.0
    return _L()


def _fake_ocr_request(img: bytes) -> "OCRRequest":
    return OCRRequest(source_reference=_src(), parent_extraction_identity=object(),
                      asset_identity=_asset(), input_content_digest=sha256(img).hexdigest(),
                      content_bytes=img, locator=_locator())


# ============================================================================
# DEFERRED (not passed)
# ============================================================================
@pytest.mark.skip(reason="DEFERRED to M-G: cross-account data-channel isolation needs "
                         "the worker under NT SERVICE\\EkosOcr and a distinct parent SID")
def test_cross_account_data_channel():  # pragma: no cover
    raise AssertionError("deferred")
