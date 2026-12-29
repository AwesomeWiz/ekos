"""M-D adversarial tests: the isolated OCR worker runtime.

Real Windows IPC is used for the worker's lifecycle channel (two real anonymous
pipes via the M-C primitives) and, in the end-to-end test, for the channel-3 data
pipe (a real named pipe with a real client). Request-handling edge cases are driven
through recording test doubles for determinism; model loading always goes through a
synthetic backend (no real models, no real OCR). The one M-A staging-integration
test drives the real ``staged_models`` lock/verify path over synthetic files.

Clearly labelled below:
  [REAL-WIN]  exercises real Windows pipes/handles/SIDs.
  [MOCK]      uses recording doubles for determinism.
  [SYNTH-OCR] uses a synthetic OCR backend (never real PaddleOCR).
  [DEFERRED]  marked skipped; needs M-E spawning or a distinct identity.

No processes are spawned, no Job Objects are created, no models are downloaded and
no OCR runs.
"""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import sys
import threading
import time

import pytest

from tide.document_pilot.ocr_worker import protocol as p
from tide.document_pilot.ocr_worker.protocol import Channel, ErrorCode, MessageType, ProtocolError, build_message
from tide.document_pilot.paddleocr_engine import RUNTIME_FILES

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="OCR worker transport is Windows-only")

if sys.platform == "win32":
    from tide.document_pilot.ocr_worker import win32, worker_config as wc, worker_handles as wh, worker_main as wm
    from tide.document_pilot.ocr_worker.worker_main import OcrWorker, WorkerState, OcrGeometry, CancellationToken
else:  # pragma: no cover
    win32 = wc = wh = wm = None


# --- builders ---------------------------------------------------------------
_DIGEST = "a" * 64


def _model(role, model_id, version="v1", model_dir=r"C:\ekos\models\x"):
    checksums = tuple((name, _DIGEST) for name in RUNTIME_FILES)
    return wc.ModelArtifactConfig(role=role, model_id=model_id, model_version=version,
                                  model_dir=model_dir, required_files=tuple(RUNTIME_FILES),
                                  sha256_checksums=checksums)


def _approved_for(*models):
    table: dict = {}
    for m in models:
        table.setdefault(m.role, {}).setdefault(m.model_id, {})[m.fingerprint()] = m.model_version
    return table


def _handles():
    """Two real anonymous pipes forming the worker's lifecycle channel.

    Returns (broker_send, broker_recv, provided_handles, b2w, w2b) where
    provided_handles are the worker-side inherited ends.
    """
    b2w = win32.create_anonymous_pipe()   # broker -> worker
    w2b = win32.create_anonymous_pipe()   # worker -> broker
    provided = {"lifecycle_read": b2w.read_handle, "lifecycle_write": w2b.write_handle}
    broker_send = win32.FramedTransport(b2w.write_handle, channel=Channel.LIFECYCLE, owns_handle=False)
    broker_recv = win32.FramedTransport(w2b.read_handle, channel=Channel.LIFECYCLE, owns_handle=False)
    return broker_send, broker_recv, provided, b2w, w2b


def _config(provided, *, nonce=None, models=None, data_pipe=None, resources=None, parent_sid=None):
    me = win32.current_user_sid()
    det = _model("detection", "PP-OCRv5_server_det")
    rec = _model("recognition", "PP-OCRv5_mobile_rec")
    specs = tuple(wc.InheritedHandleSpec(role=r, handle=provided[r],
                                         direction=("read" if r == "lifecycle_read" else "write"))
                  for r in ("lifecycle_read", "lifecycle_write"))
    return wc.WorkerStartupConfig(
        protocol_version=p.PROTOCOL_VERSION,
        session_id=p.new_session_id(),
        session_nonce=nonce or p.new_nonce(),
        expected_parent_sid=parent_sid or me,
        expected_broker_sid=me,
        data_pipe_name=data_pipe or win32.generate_data_pipe_name(),
        inherited_handles=specs,
        models=models or (det, rec),
        resources=resources or wc.ResourceConfig(heartbeat_interval_seconds=60.0),
    )


def _worker_config_msg(config):
    return build_message(MessageType.WORKER_CONFIG, channel=Channel.LIFECYCLE,
                         session_id=config.session_id, nonce=config.session_nonce,
                         payload={"models": config.model_set_payload(), "data_pipe": config.data_pipe_name})


def _ocr_request(config, binary=b"IMG-BYTES", width=8, height=8, nonce=None, request_id=None):
    return build_message(
        MessageType.OCR_REQUEST, channel=Channel.DATA, session_id=config.session_id,
        request_id=request_id or p.new_request_id(), nonce=nonce or config.session_nonce, binary=binary,
        payload={"image_sha256": sha256(binary).hexdigest(), "image_len": len(binary),
                 "width": width, "height": height})


_GEO = OcrGeometry(blocks=[{"text": "hi", "box": [0.0, 0.0, 1.0, 1.0], "confidence": 0.9}],
                   lines=[{"text": "hi", "box": [0.0, 0.0, 1.0, 1.0], "confidence": 0.9, "words": []}],
                   diagnostics=[]) if sys.platform == "win32" else None


class FakeBackend:
    def __init__(self, geometry=None, on_run=None, fail=False):
        self.geometry = geometry or _GEO
        self.on_run = on_run
        self.fail = fail
        self.closed = False
        self.calls = 0

    def run(self, image_bytes, *, width, height):
        self.calls += 1
        if self.on_run:
            self.on_run()
        if self.fail:
            raise RuntimeError("synthetic backend failure")
        return self.geometry

    def close(self):
        self.closed = True


class RecordingTransport:
    def __init__(self, incoming=None):
        self.sent = []
        self._incoming = list(incoming or [])
        self.closed = False

    def send(self, message):
        self.sent.append(message)

    def recv(self):
        if not self._incoming:
            raise win32.PipeEOF("eof")
        item = self._incoming.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    def close(self):
        self.closed = True


class FakeConn:
    def __init__(self, transport, peer_ok=True):
        self.transport = transport
        self._peer_ok = peer_ok
        self.closed = False

    def verify_peer_sid(self, allowed):
        if not self._peer_ok:
            raise win32.Win32Error("peer not authorized")
        return allowed[0]

    def close(self):
        self.closed = True


class FakeListener:
    def __init__(self, conn):
        self._conn = conn
        self.closed = False

    def accept(self):
        return self._conn

    def close(self):
        self.closed = True


def _ready_worker(config, provided, *, backend=None, approved=None, data_conn=None):
    """A worker wound forward to READY without running the state machine, for unit
    testing request handling. Lifecycle transports are left unbuilt (not needed)."""
    backend = backend or FakeBackend()
    worker = OcrWorker(config, provided, loader=lambda c: backend,
                       approved_models=approved or _approved_for(*config.models))
    worker.state = WorkerState.READY
    worker._backend = backend
    worker._data = data_conn or FakeConn(RecordingTransport())
    return worker, backend


# ============================================================================
# 1-2. Startup configuration validation
# ============================================================================
@windows_only
def test_valid_startup_config_builds():  # [REAL-WIN handles]
    _, _, provided, b2w, w2b = _handles()
    try:
        cfg = _config(provided)
        assert cfg.protocol_version == p.PROTOCOL_VERSION
        assert set(cfg.handle_specs()) == {"lifecycle_read", "lifecycle_write"}
        assert set(cfg.model_by_role()) == {"detection", "recognition"}
    finally:
        b2w.close(); w2b.close()


@windows_only
def test_invalid_startup_configs_rejected():  # [MOCK]
    _, _, provided, b2w, w2b = _handles()
    try:
        base = _config(provided)
        common = dict(protocol_version=p.PROTOCOL_VERSION, session_id=base.session_id,
                      session_nonce=base.session_nonce, data_pipe_name=base.data_pipe_name,
                      inherited_handles=base.inherited_handles, models=base.models)
        with pytest.raises(wc.WorkerConfigError):   # bad SID
            wc.WorkerStartupConfig(expected_parent_sid="nope", expected_broker_sid=base.expected_broker_sid,
                                   resources=base.resources, **common)
        with pytest.raises(wc.WorkerConfigError):   # bad data pipe name
            wc.WorkerStartupConfig(expected_parent_sid=base.expected_parent_sid,
                                   expected_broker_sid=base.expected_broker_sid, resources=base.resources,
                                   **{**common, "data_pipe_name": r"\\.\pipe\wrong"})
        with pytest.raises(wc.WorkerConfigError):   # heartbeat out of range
            wc.WorkerStartupConfig(expected_parent_sid=base.expected_parent_sid,
                                   expected_broker_sid=base.expected_broker_sid,
                                   resources=wc.ResourceConfig(heartbeat_interval_seconds=9999.0), **common)
    finally:
        b2w.close(); w2b.close()


@windows_only
def test_wrong_protocol_version_rejected():  # [MOCK]
    _, _, provided, b2w, w2b = _handles()
    try:
        base = _config(provided)
        with pytest.raises(wc.WorkerConfigError):
            wc.WorkerStartupConfig(
                protocol_version=99, session_id=base.session_id, session_nonce=base.session_nonce,
                expected_parent_sid=base.expected_parent_sid, expected_broker_sid=base.expected_broker_sid,
                data_pipe_name=base.data_pipe_name, inherited_handles=base.inherited_handles,
                models=base.models, resources=base.resources)
    finally:
        b2w.close(); w2b.close()


@windows_only
def test_invalid_nonce_and_session_rejected():  # [MOCK]
    _, _, provided, b2w, w2b = _handles()
    try:
        base = _config(provided)
        kw = dict(protocol_version=p.PROTOCOL_VERSION, expected_parent_sid=base.expected_parent_sid,
                  expected_broker_sid=base.expected_broker_sid, data_pipe_name=base.data_pipe_name,
                  inherited_handles=base.inherited_handles, models=base.models, resources=base.resources)
        with pytest.raises(wc.WorkerConfigError):
            wc.WorkerStartupConfig(session_id="not-hex", session_nonce=base.session_nonce, **kw)
        with pytest.raises(wc.WorkerConfigError):
            wc.WorkerStartupConfig(session_id=base.session_id, session_nonce="short", **kw)
    finally:
        b2w.close(); w2b.close()


# ============================================================================
# 3. nonce/session binding on the in-band worker_config
# ============================================================================
@windows_only
def test_worker_config_message_binding():  # [MOCK]
    _, _, provided, b2w, w2b = _handles()
    try:
        cfg = _config(provided)
        wc.validate_worker_config_message(_worker_config_msg(cfg), cfg)  # ok
        bad_nonce = build_message(MessageType.WORKER_CONFIG, channel=Channel.LIFECYCLE,
                                  session_id=cfg.session_id, nonce=p.new_nonce(),
                                  payload={"models": cfg.model_set_payload(), "data_pipe": cfg.data_pipe_name})
        with pytest.raises(wc.WorkerConfigError):
            wc.validate_worker_config_message(bad_nonce, cfg)
    finally:
        b2w.close(); w2b.close()


# ============================================================================
# 4. Inherited handle discipline
# ============================================================================
@windows_only
def test_inherited_handles_valid():  # [REAL-WIN]
    _, _, provided, b2w, w2b = _handles()
    try:
        cfg = _config(provided)
        reg = wh.validate_inherited_handles(cfg.handle_specs(), provided)
        assert set(reg.roles) == {"lifecycle_read", "lifecycle_write"}
    finally:
        b2w.close(); w2b.close()


@windows_only
def test_inherited_handles_missing_duplicate_and_unexpected():  # [REAL-WIN]
    _, _, provided, b2w, w2b = _handles()
    try:
        cfg = _config(provided)
        specs = cfg.handle_specs()
        with pytest.raises(wh.HandleError):   # missing a role
            wh.validate_inherited_handles(specs, {"lifecycle_read": provided["lifecycle_read"]})
        with pytest.raises(wh.HandleError):   # unexpected extra role
            wh.validate_inherited_handles(specs, {**provided, "ghost": provided["lifecycle_read"]})
        with pytest.raises(wh.HandleError):   # wrong handle value for role
            wh.validate_inherited_handles(specs, {"lifecycle_read": provided["lifecycle_write"],
                                                  "lifecycle_write": provided["lifecycle_read"]})
    finally:
        b2w.close(); w2b.close()


@windows_only
def test_duplicate_handle_value_in_config_rejected():  # [MOCK]
    _, _, provided, b2w, w2b = _handles()
    try:
        dup = provided["lifecycle_read"]
        specs = (wc.InheritedHandleSpec("lifecycle_read", dup, "read"),
                 wc.InheritedHandleSpec("lifecycle_write", dup, "write"))
        base = _config(provided)
        with pytest.raises(wc.WorkerConfigError):
            wc.WorkerStartupConfig(
                protocol_version=p.PROTOCOL_VERSION, session_id=base.session_id,
                session_nonce=base.session_nonce, expected_parent_sid=base.expected_parent_sid,
                expected_broker_sid=base.expected_broker_sid, data_pipe_name=base.data_pipe_name,
                inherited_handles=specs, models=base.models, resources=base.resources)
    finally:
        b2w.close(); w2b.close()


# ============================================================================
# 5-6. Handle cleanup on success and on failure
# ============================================================================
def _run_worker_with_fake_data(config, provided, *, backend, approved, peer_ok=True,
                               incoming=None, send_config=True):
    """Drive a full run() with a REAL lifecycle (anon pipes) and a FAKE data conn."""
    broker_send = win32.FramedTransport(provided["_broker_send"], channel=Channel.LIFECYCLE, owns_handle=False)
    broker_recv = win32.FramedTransport(provided["_broker_recv"], channel=Channel.LIFECYCLE, owns_handle=False)
    conn = FakeConn(RecordingTransport(incoming if incoming is not None else []), peer_ok=peer_ok)
    worker = OcrWorker(config, {"lifecycle_read": provided["lifecycle_read"],
                                "lifecycle_write": provided["lifecycle_write"]},
                       loader=lambda c: backend, approved_models=approved,
                       data_listener_factory=lambda name, sids, limits: FakeListener(conn))
    result = {}

    def go():
        result["state"] = worker.run()

    thread = threading.Thread(target=go)
    thread.start()
    if send_config:
        broker_send.send(_worker_config_msg(config))
    thread.join(timeout=15)
    return worker, conn, broker_recv, result


def _provided_with_broker(b2w, w2b, provided):
    provided = dict(provided)
    provided["_broker_send"] = b2w.write_handle
    provided["_broker_recv"] = w2b.read_handle
    return provided


@windows_only
def test_handle_cleanup_on_success():  # [REAL-WIN][MOCK data][SYNTH-OCR]
    _, _, provided, b2w, w2b = _handles()
    provided = _provided_with_broker(b2w, w2b, provided)
    cfg = _config(provided)
    backend = FakeBackend()
    worker, conn, broker_recv, result = _run_worker_with_fake_data(
        cfg, provided, backend=backend, approved=_approved_for(*cfg.models), incoming=[])
    try:
        assert result["state"] == WorkerState.STOPPED
        # Worker-owned lifecycle handles are closed; broker-side ends stay valid.
        assert not wh.handle_is_valid(provided["lifecycle_read"])
        assert not wh.handle_is_valid(provided["lifecycle_write"])
        assert wh.handle_is_valid(b2w.write_handle) and wh.handle_is_valid(w2b.read_handle)
        assert backend.closed and conn.closed
    finally:
        b2w.close(); w2b.close()


@windows_only
def test_handle_cleanup_on_failure_path():  # [REAL-WIN][MOCK]
    _, _, provided, b2w, w2b = _handles()
    provided = _provided_with_broker(b2w, w2b, provided)
    cfg = _config(provided)
    # Loader raises -> LOADING fails -> FAILED, but handles must still be released.
    backend = FakeBackend()
    worker, conn, broker_recv, result = _run_worker_with_fake_data(
        cfg, provided, backend=backend, approved=_approved_for(*cfg.models), incoming=[])
    # (success path above) -- now a dedicated failure:
    _, _, provided2, b2w2, w2b2 = _handles()
    provided2 = _provided_with_broker(b2w2, w2b2, provided2)
    cfg2 = _config(provided2)

    def bad_loader(_c):
        raise RuntimeError("loader blew up")

    conn2 = FakeConn(RecordingTransport([]))
    worker2 = OcrWorker(cfg2, {"lifecycle_read": provided2["lifecycle_read"],
                               "lifecycle_write": provided2["lifecycle_write"]},
                        loader=bad_loader, approved_models=_approved_for(*cfg2.models),
                        data_listener_factory=lambda n, s, l: FakeListener(conn2))
    broker_send = win32.FramedTransport(provided2["_broker_send"], channel=Channel.LIFECYCLE, owns_handle=False)
    broker_recv = win32.FramedTransport(provided2["_broker_recv"], channel=Channel.LIFECYCLE, owns_handle=False)
    res = {}
    t = threading.Thread(target=lambda: res.setdefault("s", worker2.run()))
    t.start(); broker_send.send(_worker_config_msg(cfg2)); t.join(timeout=15)
    try:
        assert res["s"] == WorkerState.FAILED
        assert not wh.handle_is_valid(provided2["lifecycle_read"])
        assert not wh.handle_is_valid(provided2["lifecycle_write"])
        # A worker_fatal was emitted on the lifecycle channel.
        fatal = broker_recv.recv()
        assert fatal.type is MessageType.WORKER_FATAL
    finally:
        b2w.close(); w2b.close(); b2w2.close(); w2b2.close()


# ============================================================================
# 7. State transitions
# ============================================================================
@windows_only
def test_state_machine_rejects_illegal_transitions():  # [MOCK]
    _, _, provided, b2w, w2b = _handles()
    try:
        worker, _ = _ready_worker(_config(provided), provided)
        worker.state = WorkerState.STOPPED
        with pytest.raises(wm.WorkerStateError):
            worker._to(WorkerState.READY)   # terminal -> nothing
        worker.state = WorkerState.READY
        worker._to(WorkerState.PROCESSING)  # legal
        worker._to(WorkerState.READY)       # legal
        with pytest.raises(wm.WorkerStateError):
            worker._to(WorkerState.STARTING)
    finally:
        b2w.close(); w2b.close()


# ============================================================================
# 8. Model-loading failure
# ============================================================================
@windows_only
def test_model_loading_failure_is_fatal():  # [REAL-WIN][MOCK]
    _, _, provided, b2w, w2b = _handles()
    provided = _provided_with_broker(b2w, w2b, provided)
    cfg = _config(provided)
    conn = FakeConn(RecordingTransport([]))
    worker = OcrWorker(cfg, {"lifecycle_read": provided["lifecycle_read"],
                             "lifecycle_write": provided["lifecycle_write"]},
                       loader=lambda c: (_ for _ in ()).throw(RuntimeError("no model")),
                       approved_models=_approved_for(*cfg.models),
                       data_listener_factory=lambda n, s, l: FakeListener(conn))
    broker_send = win32.FramedTransport(provided["_broker_send"], channel=Channel.LIFECYCLE, owns_handle=False)
    res = {}
    t = threading.Thread(target=lambda: res.setdefault("s", worker.run()))
    t.start(); broker_send.send(_worker_config_msg(cfg)); t.join(timeout=15)
    try:
        assert res["s"] == WorkerState.FAILED
    finally:
        b2w.close(); w2b.close()


@windows_only
def test_unapproved_fingerprint_rejected():  # [MOCK]
    _, _, provided, b2w, w2b = _handles()
    try:
        cfg = _config(provided)
        with pytest.raises(wc.WorkerConfigError):
            cfg.assert_models_approved()   # shipped APPROVED_MODELS is empty -> refuse
        cfg.assert_models_approved(_approved_for(*cfg.models))  # injected table -> ok
    finally:
        b2w.close(); w2b.close()


# ============================================================================
# 9. M-A staging integration through the real staged_models path
# ============================================================================
@windows_only
def test_staged_model_loader_uses_real_staging(tmp_path):  # [REAL-WIN][SYNTH files]
    # Build two synthetic model dirs with files whose digests match the config.
    models = []
    for role, name in (("detection", "PP-OCRv5_server_det"), ("recognition", "PP-OCRv5_mobile_rec")):
        d = tmp_path / role
        d.mkdir()
        checksums = []
        for fname in RUNTIME_FILES:
            data = f"{role}:{fname}".encode()
            (d / fname).write_bytes(data)
            checksums.append((fname, sha256(data).hexdigest()))
        models.append(wc.ModelArtifactConfig(role=role, model_id=name, model_version="v1",
                                             model_dir=str(d), required_files=tuple(RUNTIME_FILES),
                                             sha256_checksums=tuple(checksums)))
    _, _, provided, b2w, w2b = _handles()
    try:
        cfg = _config(provided, models=tuple(models))
        seen = {}

        def construct(staged):
            # staged copies exist and are locked right now.
            for role, path in staged.items():
                assert (Path(path) / "inference.json").exists()
            seen["roles"] = set(staged)
            return FakeBackend()

        backend = wm.staged_model_loader(cfg, construct=construct, approved=_approved_for(*cfg.models))
        assert isinstance(backend, FakeBackend)
        assert seen["roles"] == {"detection", "recognition"}
    finally:
        b2w.close(); w2b.close()


# ============================================================================
# 10. Readiness only after successful initialization
# ============================================================================
@windows_only
def test_worker_ready_only_after_init():  # [REAL-WIN][MOCK data]
    _, _, provided, b2w, w2b = _handles()
    provided = _provided_with_broker(b2w, w2b, provided)
    cfg = _config(provided)
    worker, conn, broker_recv, result = _run_worker_with_fake_data(
        cfg, provided, backend=FakeBackend(), approved=_approved_for(*cfg.models), incoming=[])
    try:
        assert result["state"] == WorkerState.STOPPED
        ready = broker_recv.recv()      # first lifecycle message after config must be WORKER_READY
        assert ready.type is MessageType.WORKER_READY and ready.session_id == cfg.session_id
    finally:
        b2w.close(); w2b.close()


@windows_only
def test_no_ready_when_init_fails():  # [REAL-WIN][MOCK]
    _, _, provided, b2w, w2b = _handles()
    provided = _provided_with_broker(b2w, w2b, provided)
    cfg = _config(provided)
    conn = FakeConn(RecordingTransport([]))
    worker = OcrWorker(cfg, {"lifecycle_read": provided["lifecycle_read"],
                             "lifecycle_write": provided["lifecycle_write"]},
                       loader=lambda c: (_ for _ in ()).throw(RuntimeError("fail")),
                       approved_models=_approved_for(*cfg.models),
                       data_listener_factory=lambda n, s, l: FakeListener(conn))
    broker_send = win32.FramedTransport(provided["_broker_send"], channel=Channel.LIFECYCLE, owns_handle=False)
    broker_recv = win32.FramedTransport(provided["_broker_recv"], channel=Channel.LIFECYCLE, owns_handle=False)
    res = {}
    t = threading.Thread(target=lambda: res.setdefault("s", worker.run()))
    t.start(); broker_send.send(_worker_config_msg(cfg)); t.join(timeout=15)
    try:
        assert res["s"] == WorkerState.FAILED
        first = broker_recv.recv()
        assert first.type is MessageType.WORKER_FATAL  # never WORKER_READY
    finally:
        b2w.close(); w2b.close()


# ============================================================================
# 11,15,24. Request/response round trip, correlation, sequential handling
# ============================================================================
@windows_only
def test_request_response_and_correlation():  # [MOCK][SYNTH-OCR]
    _, _, provided, b2w, w2b = _handles()
    try:
        cfg = _config(provided)
        worker, backend = _ready_worker(cfg, provided)
        req = _ocr_request(cfg)
        worker._handle_ocr_request(req)
        sent = worker._data.transport.sent[-1]
        assert sent.type is MessageType.OCR_RESPONSE
        assert sent.request_id == req.request_id and sent.session_id == cfg.session_id
        assert worker.requests_processed == 1 and worker.state == WorkerState.READY
    finally:
        b2w.close(); w2b.close()


@windows_only
def test_sequential_requests():  # [MOCK][SYNTH-OCR]
    _, _, provided, b2w, w2b = _handles()
    try:
        cfg = _config(provided)
        worker, backend = _ready_worker(cfg, provided)
        r1, r2 = _ocr_request(cfg), _ocr_request(cfg)
        worker._handle_ocr_request(r1)
        worker._handle_ocr_request(r2)
        sent = [m for m in worker._data.transport.sent if m.type is MessageType.OCR_RESPONSE]
        assert [m.request_id for m in sent] == [r1.request_id, r2.request_id]
        assert worker.requests_processed == 2 and backend.calls == 2
    finally:
        b2w.close(); w2b.close()


# ============================================================================
# 12. Wrong-channel rejection
# ============================================================================
@windows_only
def test_wrong_channel_message_rejected_by_decode():  # [REAL-WIN]
    ap = win32.create_anonymous_pipe()
    try:
        _, _, provided, b2w, w2b = _handles()
        cfg = _config(provided)
        writer = win32.FramedTransport(ap.write_handle, channel=Channel.LIFECYCLE, owns_handle=False)
        reader = win32.FramedTransport(ap.read_handle, channel=Channel.DATA, owns_handle=False)
        writer.send(_worker_config_msg(cfg))    # a LIFECYCLE-only type, read on DATA
        with pytest.raises(ProtocolError) as ei:
            reader.recv()
        assert ei.value.code is ErrorCode.WRONG_CHANNEL
        b2w.close(); w2b.close()
    finally:
        ap.close()


@windows_only
def test_serve_loop_answers_protocol_error_with_error_message():  # [MOCK]
    _, _, provided, b2w, w2b = _handles()
    try:
        cfg = _config(provided)
        pe = ProtocolError(ErrorCode.WRONG_CHANNEL, "bad channel", correlation_id=p.new_request_id())
        transport = RecordingTransport([pe, win32.PipeEOF("eof")])
        worker, _ = _ready_worker(cfg, provided, data_conn=FakeConn(transport))
        worker._serve()
        assert transport.sent and transport.sent[0].type is MessageType.ERROR
    finally:
        b2w.close(); w2b.close()


# ============================================================================
# 13,14,16. Malformed / oversized / nonce-mismatch requests
# ============================================================================
@windows_only
def test_malformed_request_rejected():  # [MOCK][SYNTH-OCR]
    _, _, provided, b2w, w2b = _handles()
    try:
        cfg = _config(provided)
        worker, backend = _ready_worker(cfg, provided)
        # digest does not match the bytes
        bad = build_message(MessageType.OCR_REQUEST, channel=Channel.DATA, session_id=cfg.session_id,
                            request_id=p.new_request_id(), nonce=cfg.session_nonce, binary=b"XYZ",
                            payload={"image_sha256": "b" * 64, "image_len": 3, "width": 8, "height": 8})
        worker._handle_ocr_request(bad)
        assert worker._data.transport.sent[-1].type is MessageType.ERROR
        assert backend.calls == 0
    finally:
        b2w.close(); w2b.close()


@windows_only
def test_oversized_binary_rejected():  # [MOCK][SYNTH-OCR]
    _, _, provided, b2w, w2b = _handles()
    try:
        cfg = _config(provided, resources=wc.ResourceConfig(heartbeat_interval_seconds=60.0, max_input_bytes=16))
        worker, backend = _ready_worker(cfg, provided)
        big = b"Z" * 32
        req = _ocr_request(cfg, binary=big)
        worker._handle_ocr_request(req)
        sent = worker._data.transport.sent[-1]
        assert sent.type is MessageType.ERROR and sent.payload["code"] == ErrorCode.PAYLOAD_MISMATCH.value
        assert backend.calls == 0
    finally:
        b2w.close(); w2b.close()


@windows_only
def test_nonce_mismatch_rejected_without_processing():  # [MOCK][SYNTH-OCR]
    _, _, provided, b2w, w2b = _handles()
    try:
        cfg = _config(provided)
        worker, backend = _ready_worker(cfg, provided)
        req = _ocr_request(cfg, nonce=p.new_nonce())  # valid shape, wrong value
        worker._handle_ocr_request(req)
        sent = worker._data.transport.sent[-1]
        assert sent.type is MessageType.ERROR and sent.payload["code"] == ErrorCode.NONCE_MISMATCH.value
        assert backend.calls == 0
    finally:
        b2w.close(); w2b.close()


# ============================================================================
# 17,18. Cancellation (idle and during non-interruptible inference)
# ============================================================================
@windows_only
def test_cancellation_while_idle_stops_serving():  # [MOCK]
    _, _, provided, b2w, w2b = _handles()
    try:
        cfg = _config(provided)
        token = CancellationToken()
        transport = RecordingTransport([_ocr_request(cfg)])   # a request is waiting
        worker, backend = _ready_worker(cfg, provided, data_conn=FakeConn(transport))
        worker._cancellation = token
        token.cancel()
        worker._serve()                 # must break before touching the request
        assert backend.calls == 0 and transport.sent == []
    finally:
        b2w.close(); w2b.close()


@windows_only
def test_cancellation_during_inference_is_pending_not_interrupting():  # [MOCK][SYNTH-OCR]
    _, _, provided, b2w, w2b = _handles()
    try:
        cfg = _config(provided)
        token = CancellationToken()
        backend = FakeBackend(on_run=token.cancel)   # cancel arrives mid-inference
        worker, _ = _ready_worker(cfg, provided, backend=backend)
        worker._cancellation = token
        worker._handle_ocr_request(_ocr_request(cfg))
        # inference ran to completion (not interrupted); response still produced.
        assert backend.calls == 1
        assert worker.cancellation_pending is True
        assert worker._data.transport.sent[-1].type is MessageType.OCR_RESPONSE
    finally:
        b2w.close(); w2b.close()


# ============================================================================
# 19,22. Fatal behaviour and no secret/path/traceback leakage
# ============================================================================
@windows_only
def test_fatal_message_is_safe_and_leaks_nothing():  # [REAL-WIN][MOCK]
    _, _, provided, b2w, w2b = _handles()
    provided = _provided_with_broker(b2w, w2b, provided)
    secret_pipe = win32.generate_data_pipe_name()
    cfg = _config(provided, data_pipe=secret_pipe)
    conn = FakeConn(RecordingTransport([]))
    worker = OcrWorker(cfg, {"lifecycle_read": provided["lifecycle_read"],
                             "lifecycle_write": provided["lifecycle_write"]},
                       loader=lambda c: (_ for _ in ()).throw(RuntimeError(r"secret C:\models\weights path")),
                       approved_models=_approved_for(*cfg.models),
                       data_listener_factory=lambda n, s, l: FakeListener(conn))
    broker_send = win32.FramedTransport(provided["_broker_send"], channel=Channel.LIFECYCLE, owns_handle=False)
    broker_recv = win32.FramedTransport(provided["_broker_recv"], channel=Channel.LIFECYCLE, owns_handle=False)
    res = {}
    t = threading.Thread(target=lambda: res.setdefault("s", worker.run()))
    t.start(); broker_send.send(_worker_config_msg(cfg)); t.join(timeout=15)
    try:
        fatal = broker_recv.recv()
        blob = repr(fatal.payload)
        assert cfg.session_nonce not in blob
        assert "C:\\models" not in blob and "weights" not in blob
        assert cfg.expected_parent_sid not in blob
        assert fatal.payload["message"] == "model loading failed"
    finally:
        b2w.close(); w2b.close()


# ============================================================================
# 20,21,25. Shutdown (graceful, on exception, no new work after)
# ============================================================================
@windows_only
def test_graceful_shutdown_is_idempotent_and_releases():  # [MOCK][SYNTH-OCR]
    _, _, provided, b2w, w2b = _handles()
    try:
        cfg = _config(provided)
        backend = FakeBackend()
        conn = FakeConn(RecordingTransport())
        worker, _ = _ready_worker(cfg, provided, backend=backend, data_conn=conn)
        worker._shutdown()
        worker._shutdown()   # idempotent
        assert worker.state == WorkerState.STOPPED
        assert backend.closed and conn.closed
    finally:
        b2w.close(); w2b.close()


@windows_only
def test_no_new_work_after_stop_requested():  # [MOCK][SYNTH-OCR]
    _, _, provided, b2w, w2b = _handles()
    try:
        cfg = _config(provided)
        transport = RecordingTransport([_ocr_request(cfg)])
        worker, backend = _ready_worker(cfg, provided, data_conn=FakeConn(transport))
        worker._stop.set()
        worker._serve()
        assert backend.calls == 0 and transport.sent == []
    finally:
        b2w.close(); w2b.close()


# ============================================================================
# 23. Heartbeat behaviour (real lifecycle pipe, fast interval)
# ============================================================================
@windows_only
def test_heartbeats_emitted_at_bounded_interval():  # [REAL-WIN]
    _, _, provided, b2w, w2b = _handles()
    provided = _provided_with_broker(b2w, w2b, provided)
    cfg = _config(provided, resources=wc.ResourceConfig(heartbeat_interval_seconds=0.1))
    # Hold the worker in serving by feeding a request then blocking on EOF after a beat.
    hold = threading.Event()

    class HoldingTransport(RecordingTransport):
        def recv(self):
            hold.wait(1.0)   # keep the serve loop alive long enough for heartbeats
            raise win32.PipeEOF("eof")

    conn = FakeConn(HoldingTransport())
    worker = OcrWorker(cfg, {"lifecycle_read": provided["lifecycle_read"],
                             "lifecycle_write": provided["lifecycle_write"]},
                       loader=lambda c: FakeBackend(), approved_models=_approved_for(*cfg.models),
                       data_listener_factory=lambda n, s, l: FakeListener(conn))
    broker_send = win32.FramedTransport(provided["_broker_send"], channel=Channel.LIFECYCLE, owns_handle=False)
    broker_recv = win32.FramedTransport(provided["_broker_recv"], channel=Channel.LIFECYCLE, owns_handle=False)
    res = {}
    t = threading.Thread(target=lambda: res.setdefault("s", worker.run()))
    t.start()
    broker_send.send(_worker_config_msg(cfg))
    beats = []
    try:
        # drain: READY first, then at least one heartbeat
        got_ready = False
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and len(beats) < 1:
            msg = broker_recv.recv()
            if msg.type is MessageType.WORKER_READY:
                got_ready = True
            elif msg.type is MessageType.WORKER_HEARTBEAT:
                beats.append(msg.payload["seq"])
        hold.set()
        t.join(timeout=10)
        assert got_ready and beats and beats[0] == 0
    finally:
        hold.set()
        b2w.close(); w2b.close()


# ============================================================================
# End-to-end over a REAL named-pipe data channel
# ============================================================================
@windows_only
def test_end_to_end_over_real_named_pipe():  # [REAL-WIN][SYNTH-OCR]
    _, _, provided, b2w, w2b = _handles()
    provided = _provided_with_broker(b2w, w2b, provided)
    cfg = _config(provided)
    worker = OcrWorker(cfg, {"lifecycle_read": provided["lifecycle_read"],
                             "lifecycle_write": provided["lifecycle_write"]},
                       loader=lambda c: FakeBackend(), approved_models=_approved_for(*cfg.models))
    broker_send = win32.FramedTransport(provided["_broker_send"], channel=Channel.LIFECYCLE, owns_handle=False)
    broker_recv = win32.FramedTransport(provided["_broker_recv"], channel=Channel.LIFECYCLE, owns_handle=False)
    res = {}
    t = threading.Thread(target=lambda: res.setdefault("s", worker.run()))
    t.start()
    reply = {}
    try:
        broker_send.send(_worker_config_msg(cfg))
        ready = broker_recv.recv()
        assert ready.type is MessageType.WORKER_READY
        client = win32.connect_pipe_client(cfg.data_pipe_name, channel=Channel.DATA)
        try:
            req = _ocr_request(cfg, binary=b"REALPIPE")
            client.transport.send(req)
            reply["msg"] = client.transport.recv()
        finally:
            client.close()
        t.join(timeout=10)
        assert reply["msg"].type is MessageType.OCR_RESPONSE
        assert reply["msg"].request_id == req.request_id
        assert res["s"] == WorkerState.STOPPED and worker.requests_processed == 1
    finally:
        b2w.close(); w2b.close()


@windows_only
def test_data_peer_rejection_is_fatal():  # [MOCK SID]
    _, _, provided, b2w, w2b = _handles()
    provided = _provided_with_broker(b2w, w2b, provided)
    cfg = _config(provided)
    conn = FakeConn(RecordingTransport([]), peer_ok=False)   # peer SID check fails
    worker = OcrWorker(cfg, {"lifecycle_read": provided["lifecycle_read"],
                             "lifecycle_write": provided["lifecycle_write"]},
                       loader=lambda c: FakeBackend(), approved_models=_approved_for(*cfg.models),
                       data_listener_factory=lambda n, s, l: FakeListener(conn))
    broker_send = win32.FramedTransport(provided["_broker_send"], channel=Channel.LIFECYCLE, owns_handle=False)
    res = {}
    t = threading.Thread(target=lambda: res.setdefault("s", worker.run()))
    t.start(); broker_send.send(_worker_config_msg(cfg)); t.join(timeout=15)
    try:
        assert res["s"] == WorkerState.FAILED and conn.closed
    finally:
        b2w.close(); w2b.close()


@pytest.mark.skip(reason="DEFERRED: proving exact handle inheritance from the broker needs M-E "
                         "STARTUPINFOEX + PROC_THREAD_ATTRIBUTE_HANDLE_LIST process spawning")
def test_exact_inheritance_proof():  # pragma: no cover - deferred
    raise AssertionError("deferred")


@pytest.mark.skip(reason="DEFERRED: real distinct-parent-SID rejection on the data pipe needs a "
                         "second account; self-SID path is covered by M-C peer-SID tests")
def test_real_cross_identity_parent_rejection():  # pragma: no cover - deferred
    raise AssertionError("deferred")
