"""M-E adversarial tests: broker, Job Objects, restricted handle inheritance, and
worker lifecycle supervision.

Labels:
  [REAL-CHILD]  spawns a real worker process (worker_entry) and/or a real Job Object.
  [REAL-WIN]    real Windows pipes/handles.
  [MOCK]        in-process fake launcher (fake process + fake job, REAL anon-pipe
                lifecycle + a real in-process fake worker thread) for deterministic
                session/lifecycle logic. Mocks never establish OS isolation.
  [DEFERRED]    skipped; needs a second account (M-G) or admin.

No real OCR, no model downloads, no service install, no ACL changes.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from hashlib import sha256
import json
import sys
import threading
import time

import pytest

from tide.document_pilot.ocr_worker import protocol as p
from tide.document_pilot.ocr_worker.protocol import Channel, ErrorCode, MessageType, build_message, new_request_id
from tide.document_pilot.paddleocr_engine import RUNTIME_FILES

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="broker is Windows-only")

# Import-time guard: the module-level test doubles below subclass Windows-only types that
# are imported under the platform check further down, so this module cannot even be
# COLLECTED off Windows. The hosted CI job runs on ubuntu-latest, where the per-test
# ``windows_only`` marker is too late -- collection fails before any test is selected.
if sys.platform != "win32":  # pragma: no cover - CI runs this branch on Linux
    pytest.skip("Windows-only: module-level fakes subclass the broker's WorkerLauncher", allow_module_level=True)

if sys.platform == "win32":
    from tide.document_pilot.ocr_worker import (
        broker as B, win32, winjob, winspawn, worker_bootstrap as boot, worker_handles as wh)
    from tide.document_pilot.ocr_worker.broker import (
        Broker, BrokerIdentity, BrokerLimits, LaunchResult, Session, SessionState, WorkerLauncher)
    from tide.document_pilot.ocr_worker.worker_config import (
        InheritedHandleSpec, ResourceConfig, WorkerStartupConfig, ModelArtifactConfig)
else:  # pragma: no cover
    B = win32 = winjob = winspawn = boot = wh = None


# --- model catalog ----------------------------------------------------------
def _catalog():
    det = ModelArtifactConfig("detection", "PP-OCRv5_server_det", "v1", r"C:\x",
                              tuple(RUNTIME_FILES), tuple((f, "a" * 64) for f in RUNTIME_FILES))
    rec = ModelArtifactConfig("recognition", "PP-OCRv5_mobile_rec", "v1", r"C:\x",
                              tuple(RUNTIME_FILES), tuple((f, "b" * 64) for f in RUNTIME_FILES))
    return det, rec


def _models_payload(models):
    return {m.role: {"name": m.model_id, "fingerprint": m.fingerprint(), "version": m.model_version}
            for m in models}


# ============================================================================
# Fake launcher: real anon-pipe lifecycle + in-process fake worker. [MOCK]
# ============================================================================
class FakeProcess:
    process_handle = 0

    def __init__(self, kill=lambda: None):
        self._running = True
        self.closed = False
        self.terminated = False
        self._kill = kill

    def resume(self): pass
    def is_running(self): return self._running
    def wait(self, ms): return not self._running
    def terminate(self, code=1): self.terminated = True; self._running = False; self._kill()
    def close(self): self.closed = True
    def simulate_exit(self): self._running = False  # watchdog-driven teardown will kill the ends


class FakeJob:
    def __init__(self, kill=lambda: None):
        self.limits = None
        self.assigned = None
        self.terminated = False
        self.closed = False
        self._kill = kill

    def set_limits(self, **kw):
        assert kw.get("active_process") is None, "active-process limit must not be set"
        self.limits = kw

    def assign(self, handle): self.assigned = handle
    def accounting(self): return (1, 1, 0)
    def active_process_limit_enabled(self): return False
    # Terminating a real Job kills the worker, which closes the worker's inherited
    # pipe ends; the fake must do the same so the broker's reader hits EOF and the
    # bounded teardown does not block (this mirrors real worker death).
    def terminate(self, code=1): self.terminated = True; self._running = False; self._kill()
    def close(self): self.closed = True


class _FakeWorker:
    """Runs in-process over the worker-side ends of the lifecycle pipes."""

    def __init__(self, b2w, w2b, *, ready=True, heartbeats=False, fatal=None, delay_ready=0.0):
        self._recv = win32.FramedTransport(b2w.read_handle, channel=Channel.LIFECYCLE, owns_handle=False)
        self._send = win32.FramedTransport(w2b.write_handle, channel=Channel.LIFECYCLE, owns_handle=False)
        self._opts = dict(ready=ready, heartbeats=heartbeats, fatal=fatal, delay_ready=delay_ready)
        self._stop = threading.Event()
        self.session_id = None
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self): self.thread.start()
    def stop(self): self._stop.set()

    def _run(self):
        try:
            cfg = self._recv.recv()            # WORKER_CONFIG
            self.session_id = cfg.session_id
            if self._opts["delay_ready"]:
                if self._stop.wait(self._opts["delay_ready"]):
                    return
            if self._opts["fatal"] is not None:
                self._send.send(build_message(MessageType.WORKER_FATAL, channel=Channel.LIFECYCLE,
                                              session_id=cfg.session_id,
                                              payload={"code": self._opts["fatal"], "message": "fake fatal"}))
                return
            if self._opts["ready"]:
                self._send.send(build_message(MessageType.WORKER_READY, channel=Channel.LIFECYCLE,
                                              session_id=cfg.session_id))
            seq = 0
            while self._opts["heartbeats"] and not self._stop.wait(0.1):
                try:
                    self._send.send(build_message(MessageType.WORKER_HEARTBEAT, channel=Channel.LIFECYCLE,
                                                  session_id=cfg.session_id, payload={"seq": seq}))
                    seq += 1
                except Exception:
                    return
        except Exception:
            return


class FakeLauncher(WorkerLauncher):
    def __init__(self, identity, limits, **worker_opts):
        self.identity = identity
        self.limits = limits
        self.worker_opts = worker_opts
        self.workers = []
        self.jobs = []
        self.processes = []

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
        worker = _FakeWorker(b2w, w2b, **self.worker_opts)
        worker.start()
        self.workers.append(worker)

        def _kill_worker_ends():
            # Simulate the worker process dying: close its inherited pipe ends so the
            # broker's lifecycle reader reaches EOF. Zero them so the later pipe.close()
            # does not double-close (and cannot close a reused handle value).
            if b2w.read_handle:
                win32._close(b2w.read_handle); b2w.read_handle = 0
            if w2b.write_handle:
                win32._close(w2b.write_handle); w2b.write_handle = 0

        process, job = FakeProcess(_kill_worker_ends), FakeJob(_kill_worker_ends)
        job.set_limits(kill_on_close=True, process_memory_bytes=self.limits.process_memory_bytes,
                       job_memory_bytes=self.limits.job_memory_bytes, cpu_rate_percent=self.limits.cpu_rate_percent)
        job.assign(process.process_handle)
        self.processes.append(process)
        self.jobs.append(job)
        send_t = win32.FramedTransport(b2w.write_handle, channel=Channel.LIFECYCLE, owns_handle=False)
        recv_t = win32.FramedTransport(w2b.read_handle, channel=Channel.LIFECYCLE, owns_handle=False)
        return LaunchResult(config=config, process=process, job=job,
                            lifecycle_send=send_t, lifecycle_recv=recv_t, pipes=[b2w, w2b])


def _fake_broker(**worker_opts):
    ident = BrokerIdentity.dev_same_account()
    limits = worker_opts.pop("limits", None) or BrokerLimits(readiness_timeout_s=5, heartbeat_timeout_s=2,
                                                             watchdog_interval_s=0.1, cancel_grace_s=0.3)
    launcher = FakeLauncher(ident, limits, **worker_opts)
    broker = Broker(ident, _catalog(), limits=limits, launcher=launcher)
    return broker, launcher, ident


# ============================================================================
# PROCESS CREATION — restricted handle inheritance (REAL CHILD)
# ============================================================================
def _make_inheritable_pipe_set():
    b2w = win32.create_anonymous_pipe()
    w2b = win32.create_anonymous_pipe()
    bootp = win32.create_anonymous_pipe()
    sentinel = win32.create_anonymous_pipe()
    b2w.set_inheritable(read=True, write=False)
    w2b.set_inheritable(read=False, write=True)
    bootp.set_inheritable(read=True, write=False)
    sentinel.set_inheritable(read=True, write=False)  # inheritable but NOT in the list
    return b2w, w2b, bootp, sentinel


def _probe_config(b2w, w2b, *, sentinel_handle, omit_write=False):
    det, rec = _catalog()
    me = win32.current_user_sid()
    specs = [InheritedHandleSpec("lifecycle_read", b2w.read_handle, "read"),
             InheritedHandleSpec("lifecycle_write", w2b.write_handle, "write")]
    cfg = WorkerStartupConfig(
        protocol_version=p.PROTOCOL_VERSION, session_id=p.new_session_id(), session_nonce=p.new_nonce(),
        expected_parent_sid=me, expected_broker_sid=me, data_pipe_name=win32.generate_data_pipe_name(),
        inherited_handles=tuple(specs), models=(det, rec))
    return boot.encode_config(cfg, mode="probe", sentinel_handle=sentinel_handle)


def _run_probe(handle_list, config_bytes, boot_read, w2b, boot_write):
    cmd = f'"{sys.executable}" "{B._WORKER_ENTRY}" --bootstrap {boot_read}'
    proc = winspawn.spawn_with_handles(cmd, handle_list, suspended=True, env=None, cwd=B._WORKER_ENTRY_ROOT)
    job = winjob.JobObject()
    job.set_limits(kill_on_close=True)
    job.assign(proc.process_handle)
    proc.resume()
    boot.write_bootstrap(boot_write, config_bytes)
    return proc, job


@windows_only
def test_restricted_inheritance_intended_in_sentinel_out():  # [REAL-CHILD]
    b2w, w2b, bootp, sentinel = _make_inheritable_pipe_set()
    cfg = _probe_config(b2w, w2b, sentinel_handle=sentinel.read_handle)
    handle_list = [b2w.read_handle, w2b.write_handle, bootp.read_handle]  # sentinel EXCLUDED
    proc, job = _run_probe(handle_list, cfg, bootp.read_handle, w2b, bootp.write_handle)
    try:
        report = json.loads(boot.read_bootstrap(w2b.read_handle).decode())
        assert report["handles_valid"] is True
        assert report["roles"] == ["lifecycle_read", "lifecycle_write"]
        assert report["sentinel_valid"] is False   # sentinel NOT inherited
    finally:
        job.terminate(); job.close(); proc.close()
        for pp in (b2w, w2b, bootp, sentinel):
            pp.close()


@windows_only
def test_missing_required_handle_fails_closed():  # [REAL-CHILD]
    # Omit the bootstrap handle from the list: the child cannot read its config and
    # must exit non-zero rather than run with an unexpected handle set.
    b2w, w2b, bootp, sentinel = _make_inheritable_pipe_set()
    cfg = _probe_config(b2w, w2b, sentinel_handle=sentinel.read_handle)
    handle_list = [b2w.read_handle, w2b.write_handle]   # bootstrap handle MISSING
    cmd = f'"{sys.executable}" "{B._WORKER_ENTRY}" --bootstrap {bootp.read_handle}'
    proc = winspawn.spawn_with_handles(cmd, handle_list, suspended=False, env=None, cwd=B._WORKER_ENTRY_ROOT)
    try:
        # the broker-side bootstrap write will fail or the child exits; either way the
        # child never reports success and exits with a non-zero bootstrap error code.
        try:
            boot.write_bootstrap(bootp.write_handle, cfg)
        except boot.BootstrapError:
            pass
        assert proc.wait(8000)
        assert proc.exit_code() not in (0, None)
    finally:
        proc.terminate(); proc.close()
        for pp in (b2w, w2b, bootp, sentinel):
            pp.close()


@windows_only
def test_broker_side_child_handles_closed_after_launch():  # [REAL-WIN] temp-duplicate cleanup
    ident = BrokerIdentity.dev_same_account()
    limits = BrokerLimits()
    launcher = B.RealWorkerLauncher(ident, limits, worker_mode="serve-dev")
    session = Session(session_id=p.new_session_id(), nonce=p.new_nonce(), parent_sid=ident.broker_sid,
                      data_pipe_name=win32.generate_data_pipe_name(), models=_catalog())
    session.lock = threading.Lock()
    result = launcher.launch(session)
    try:
        # The broker keeps the lifecycle send/recv ends; the inherited child ends it
        # held temporarily are closed. pipes[0]=b2w (read closed), pipes[1]=w2b (write closed).
        b2w, w2b, bootp = result.pipes
        assert b2w.read_handle == 0 and w2b.write_handle == 0 and bootp.write_handle == 0
        assert wh.handle_is_valid(b2w.write_handle) and wh.handle_is_valid(w2b.read_handle)
    finally:
        if result.job is not None:
            result.job.terminate(); result.job.close()
        if result.process is not None:
            result.process.terminate(); result.process.close()
        for pp in result.pipes:
            pp.close()


# ============================================================================
# JOB OBJECTS (REAL)
# ============================================================================
@windows_only
def test_job_kill_on_close_terminates_real_child():  # [REAL-CHILD]
    job = winjob.JobObject()
    job.set_limits(kill_on_close=True, process_memory_bytes=256 * 1024 * 1024)
    proc = winspawn.spawn_with_handles(
        f'"{sys.executable}" -c "import time;time.sleep(30)"',
        _dummy_handle_list(), suspended=True, env=None, cwd=B._WORKER_ENTRY_ROOT)
    try:
        job.assign(proc.process_handle)
        proc.resume()
        time.sleep(0.3)
        active, total, _ = job.accounting()
        assert active >= 1 and total >= 1
        assert job.active_process_limit_enabled() is False
        job.close()                       # kill-on-close
        assert proc.wait(5000)            # child terminated
        assert proc.exit_code() not in (None,)
    finally:
        try:
            job.terminate(); job.close()
        except Exception:
            pass
        proc.terminate(); proc.close()


@windows_only
def test_job_terminate_kills_real_child():  # [REAL-CHILD]
    job = winjob.JobObject()
    job.set_limits(kill_on_close=False)
    proc = winspawn.spawn_with_handles(
        f'"{sys.executable}" -c "import time;time.sleep(30)"',
        _dummy_handle_list(), suspended=True, env=None, cwd=B._WORKER_ENTRY_ROOT)
    try:
        job.assign(proc.process_handle)
        proc.resume()
        time.sleep(0.2)
        job.terminate(1)
        assert proc.wait(5000)
    finally:
        job.close(); proc.terminate(); proc.close()


@windows_only
def test_active_process_limit_is_refused():  # [REAL-WIN]
    job = winjob.JobObject()
    try:
        with pytest.raises(winjob.JobError):
            job.set_limits(active_process=1)           # must be refused (UNQUALIFIED)
        job.set_limits(kill_on_close=True)
        assert job.active_process_limit_enabled() is False
    finally:
        job.close()


def _dummy_handle_list():
    # winspawn requires a non-empty handle list; use an inheritable throwaway pipe end.
    pipe = win32.create_anonymous_pipe()
    pipe.set_inheritable(read=True, write=False)
    _dummy_handle_list._keep.append(pipe)
    return [pipe.read_handle]


_dummy_handle_list._keep = []


# ============================================================================
# SESSIONS & LIFECYCLE (fake launcher) [MOCK]
# ============================================================================
@windows_only
def test_session_creation_and_uniqueness():
    broker, launcher, ident = _fake_broker(heartbeats=True)
    try:
        s1 = broker.start_session(ident.broker_sid, _catalog())
        s2 = broker.start_session(ident.broker_sid, _catalog())
        assert s1.session_id != s2.session_id and s1.nonce != s2.nonce
        assert s1.data_pipe_name != s2.data_pipe_name
        assert s1.state == SessionState.SERVE and broker.active_sessions == 2
    finally:
        broker.shutdown()


@windows_only
def test_multiple_parent_isolation():
    broker, launcher, ident = _fake_broker(heartbeats=True)
    # dev identity authorizes only its own SID; simulate a second parent by relaxing identity
    other = "S-1-5-21-99-99-99-1234"
    object.__setattr__(broker.identity, "expected_parent_sid", ident.broker_sid)
    try:
        s1 = broker.start_session(ident.broker_sid, _catalog())
        assert s1.parent_sid == ident.broker_sid
        with pytest.raises(B.BrokerError):
            broker.start_session(other, _catalog())    # not the authorized parent
    finally:
        broker.shutdown()


@windows_only
def test_session_cap_busy():
    broker, launcher, ident = _fake_broker(heartbeats=True,
                                           limits=BrokerLimits(max_sessions_per_parent=1, readiness_timeout_s=5,
                                                               heartbeat_timeout_s=5, watchdog_interval_s=0.1))
    try:
        broker.start_session(ident.broker_sid, _catalog())
        open_msg = build_message(MessageType.OPEN_SESSION, channel=Channel.CONTROL, request_id=new_request_id(),
                                 payload={"models": _models_payload(_catalog())})
        reply = broker.handle_control(ident.broker_sid, open_msg)
        assert reply.type is MessageType.ERROR and reply.payload["retryable"] is True
    finally:
        broker.shutdown()


@windows_only
def test_parent_sid_mismatch_rejected():
    broker, launcher, ident = _fake_broker(heartbeats=True)
    try:
        open_msg = build_message(MessageType.OPEN_SESSION, channel=Channel.CONTROL, request_id=new_request_id(),
                                 payload={"models": _models_payload(_catalog())})
        reply = broker.handle_control("S-1-5-21-1-2-3-4567", open_msg)   # wrong parent
        assert reply.type is MessageType.ERROR and reply.payload["code"] == ErrorCode.INVALID_STATE.value
        assert broker.active_sessions == 0
    finally:
        broker.shutdown()


@windows_only
def test_open_session_model_fingerprint_mismatch_rejected():
    broker, launcher, ident = _fake_broker(heartbeats=True)
    try:
        bad = _models_payload(_catalog())
        bad["detection"]["fingerprint"] = "c" * 64
        open_msg = build_message(MessageType.OPEN_SESSION, channel=Channel.CONTROL, request_id=new_request_id(),
                                 payload={"models": bad})
        reply = broker.handle_control(ident.broker_sid, open_msg)
        assert reply.type is MessageType.ERROR and reply.payload["code"] == ErrorCode.PAYLOAD_MISMATCH.value
    finally:
        broker.shutdown()


@windows_only
def test_readiness_timeout():
    broker, launcher, ident = _fake_broker(ready=False, heartbeats=False,
                                           limits=BrokerLimits(readiness_timeout_s=0.5, watchdog_interval_s=0.1,
                                                               heartbeat_timeout_s=5))
    try:
        with pytest.raises(B.BrokerError):
            broker.start_session(ident.broker_sid, _catalog())
        assert broker.active_sessions == 0
        assert launcher.jobs[0].terminated and launcher.jobs[0].closed   # cleaned up
    finally:
        broker.shutdown()


@windows_only
def test_heartbeat_timeout_terminates():
    broker, launcher, ident = _fake_broker(ready=True, heartbeats=False,
                                           limits=BrokerLimits(readiness_timeout_s=5, heartbeat_timeout_s=0.4,
                                                               watchdog_interval_s=0.1, cancel_grace_s=0.2))
    try:
        s = broker.start_session(ident.broker_sid, _catalog())
        time.sleep(1.2)   # no heartbeats -> watchdog kills it
        assert broker.active_sessions == 0
        assert launcher.jobs[0].terminated
    finally:
        broker.shutdown()


@windows_only
def test_unexpected_worker_exit_detected():
    broker, launcher, ident = _fake_broker(ready=True, heartbeats=True,
                                           limits=BrokerLimits(readiness_timeout_s=5, heartbeat_timeout_s=5,
                                                               watchdog_interval_s=0.1))
    try:
        s = broker.start_session(ident.broker_sid, _catalog())
        launcher.processes[0].simulate_exit()
        time.sleep(0.6)
        assert broker.active_sessions == 0
    finally:
        broker.shutdown()


@windows_only
def test_request_deadline_exceeded():
    broker, launcher, ident = _fake_broker(ready=True, heartbeats=True,
                                           limits=BrokerLimits(readiness_timeout_s=5, heartbeat_timeout_s=5,
                                                               watchdog_interval_s=0.1, cancel_grace_s=0.2))
    try:
        s = broker.start_session(ident.broker_sid, _catalog())
        broker.begin_request(s.session_id, p.new_request_id(), deadline_s=0.3)
        time.sleep(1.0)
        assert broker.active_sessions == 0   # watchdog terminated on deadline
        assert launcher.jobs[0].terminated
    finally:
        broker.shutdown()


@windows_only
def test_one_active_request_per_worker():
    broker, launcher, ident = _fake_broker(ready=True, heartbeats=True)
    try:
        s = broker.start_session(ident.broker_sid, _catalog())
        broker.begin_request(s.session_id, p.new_request_id(), deadline_s=30)
        with pytest.raises(B.BrokerError):
            broker.begin_request(s.session_id, p.new_request_id(), deadline_s=30)
    finally:
        broker.shutdown()


@windows_only
def test_cancellation_terminates_and_removes_session():
    broker, launcher, ident = _fake_broker(ready=True, heartbeats=True,
                                           limits=BrokerLimits(readiness_timeout_s=5, heartbeat_timeout_s=5,
                                                               watchdog_interval_s=0.1, cancel_grace_s=0.2))
    try:
        s = broker.start_session(ident.broker_sid, _catalog())
        rid = p.new_request_id()
        broker.begin_request(s.session_id, rid, deadline_s=30)
        cancel = build_message(MessageType.CANCEL, channel=Channel.CONTROL, session_id=s.session_id,
                               request_id=new_request_id(), payload={"target_request_id": rid})
        reply = broker.handle_control(ident.broker_sid, cancel)
        assert reply.type is MessageType.PONG
        assert broker.active_sessions == 0 and launcher.jobs[0].terminated
    finally:
        broker.shutdown()


@windows_only
def test_repeated_cancel_and_close_are_idempotent():
    broker, launcher, ident = _fake_broker(ready=True, heartbeats=True,
                                           limits=BrokerLimits(readiness_timeout_s=5, heartbeat_timeout_s=5,
                                                               watchdog_interval_s=0.1, cancel_grace_s=0.2))
    try:
        s = broker.start_session(ident.broker_sid, _catalog())
        broker.cancel_request(s.session_id, None)
        broker.cancel_request(s.session_id, None)        # no error
        close = build_message(MessageType.CLOSE, channel=Channel.CONTROL, session_id=s.session_id)
        assert broker.handle_control(ident.broker_sid, close) is None
        assert broker.active_sessions == 0
    finally:
        broker.shutdown()


@windows_only
def test_worker_fatal_during_startup():
    broker, launcher, ident = _fake_broker(ready=False, fatal="internal",
                                           limits=BrokerLimits(readiness_timeout_s=5, watchdog_interval_s=0.1,
                                                               heartbeat_timeout_s=5))
    try:
        with pytest.raises(B.BrokerError):
            broker.start_session(ident.broker_sid, _catalog())
        assert broker.active_sessions == 0 and launcher.jobs[0].terminated
    finally:
        broker.shutdown()


@windows_only
def test_broker_shutdown_tears_down_all():
    broker, launcher, ident = _fake_broker(ready=True, heartbeats=True)
    s = broker.start_session(ident.broker_sid, _catalog())
    broker.shutdown()
    assert broker.active_sessions == 0
    assert launcher.jobs[0].terminated and launcher.jobs[0].closed
    # new sessions refused during/after shutdown
    with pytest.raises(B.BrokerError):
        broker.start_session(ident.broker_sid, _catalog())


@windows_only
def test_partial_result_impossible_after_termination():
    # After cancellation the worker is terminated and the session removed, so no late
    # result can be delivered through the broker-owned lifecycle.
    broker, launcher, ident = _fake_broker(ready=True, heartbeats=True,
                                           limits=BrokerLimits(readiness_timeout_s=5, heartbeat_timeout_s=5,
                                                               watchdog_interval_s=0.1, cancel_grace_s=0.2))
    try:
        s = broker.start_session(ident.broker_sid, _catalog())
        broker.cancel_request(s.session_id, None)
        assert broker.active_sessions == 0
        assert s.session_id not in broker._sessions
        assert launcher.jobs[0].terminated
    finally:
        broker.shutdown()


# ============================================================================
# CONTROL-PIPE EOF cleanup (fake control connection) [MOCK]
# ============================================================================
class _FakeControlConn:
    def __init__(self, incoming, peer_sid):
        self.transport = _FakeControlTransport(incoming)
        self._sid = peer_sid
        self.aborted = False

    def verify_peer_sid(self, allowed):
        if not any(win32.sids_equal(self._sid, a) for a in allowed):
            raise win32.Win32Error("not authorized")
        return self._sid

    def abort(self): self.aborted = True


class _FakeControlTransport:
    def __init__(self, incoming):
        self._in = list(incoming)
        self.sent = []

    def recv(self):
        if not self._in:
            raise win32.PipeEOF("eof")
        item = self._in.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    def send(self, message): self.sent.append(message)


@windows_only
def test_control_eof_tears_down_parent_sessions():
    broker, launcher, ident = _fake_broker(ready=True, heartbeats=True)
    try:
        open_msg = build_message(MessageType.OPEN_SESSION, channel=Channel.CONTROL, request_id=new_request_id(),
                                 payload={"models": _models_payload(_catalog())})
        conn = _FakeControlConn([open_msg], ident.broker_sid)   # then EOF
        broker.serve_control_connection(conn)
        assert conn.aborted                     # bounded teardown via abort()
        assert any(m.type is MessageType.OPEN_SESSION_ACK for m in conn.transport.sent)
        assert broker.active_sessions == 0      # parent EOF cleaned up the session
    finally:
        broker.shutdown()


@windows_only
def test_control_unauthorized_peer_aborts():
    broker, launcher, ident = _fake_broker(ready=True, heartbeats=True)
    try:
        conn = _FakeControlConn([], "S-1-5-21-7-7-7-7")
        broker.serve_control_connection(conn)
        assert conn.aborted and broker.active_sessions == 0
    finally:
        broker.shutdown()


# ============================================================================
# TRANSPORT / TEARDOWN — M-C correction regression [REAL-WIN]
# ============================================================================
@windows_only
def test_abort_is_bounded_against_stalled_client():
    # A server abort() must return promptly even though the client never reads the
    # buffered reply (FlushFileBuffers would block; abort() skips it).
    name = win32.generate_data_pipe_name()
    me = win32.current_user_sid()
    listener = win32.NamedPipeListener(name, allowed_sids=[me], channel=Channel.DATA)
    box = {}

    def server():
        conn = listener.accept()
        # buffer a reply the client will never read
        conn.transport.send(build_message(
            MessageType.OCR_RESPONSE, channel=Channel.DATA, session_id=p.new_session_id(),
            request_id=p.new_request_id(), payload={"blocks": [], "lines": [], "diagnostics": []}))
        t0 = time.monotonic()
        conn.abort()                     # must not block on the stalled client
        box["elapsed"] = time.monotonic() - t0

    t = threading.Thread(target=server)
    t.start()
    time.sleep(0.2)
    client = win32.connect_pipe_client(name, channel=Channel.DATA)   # connect, never read
    try:
        t.join(timeout=5)
        assert not t.is_alive(), "abort() blocked on a stalled client"
        assert box["elapsed"] < 2.0
    finally:
        client.close()
        listener.close()


@windows_only
def test_graceful_close_still_flushes_delivery():
    # The default close(flush=True) must still deliver the final buffered reply to a
    # cooperative client (normal guarantee preserved by the M-C correction).
    name = win32.generate_data_pipe_name()
    me = win32.current_user_sid()
    listener = win32.NamedPipeListener(name, allowed_sids=[me], channel=Channel.DATA)
    reply = _ocr_response_message()

    def server():
        conn = listener.accept()
        conn.transport.send(reply)
        conn.close()                     # flush=True default

    t = threading.Thread(target=server)
    t.start()
    time.sleep(0.2)
    client = win32.connect_pipe_client(name, channel=Channel.DATA)
    try:
        got = client.transport.recv()
        assert got.type is MessageType.OCR_RESPONSE
    finally:
        client.close(); t.join(timeout=5); listener.close()


def _ocr_response_message():
    return build_message(MessageType.OCR_RESPONSE, channel=Channel.DATA, session_id=p.new_session_id(),
                         request_id=p.new_request_id(), payload={"blocks": [], "lines": [], "diagnostics": []})


# ============================================================================
# REAL end-to-end: broker spawns a real worker child and serves a round trip
# ============================================================================
@windows_only
def test_real_end_to_end_broker_worker_data_roundtrip():  # [REAL-CHILD]
    ident = BrokerIdentity.dev_same_account()
    broker = Broker(ident, _catalog(), worker_mode="serve-dev")
    try:
        open_msg = build_message(MessageType.OPEN_SESSION, channel=Channel.CONTROL, request_id=new_request_id(),
                                 payload={"models": _models_payload(_catalog())})
        ack = broker.handle_control(ident.broker_sid, open_msg)
        assert ack.type is MessageType.OPEN_SESSION_ACK
        session_id, nonce, data_pipe = ack.session_id, ack.nonce, ack.payload["data_pipe"]
        sess = broker._sessions[session_id]
        assert sess.job.active_process_limit_enabled() is False
        active, total, _ = sess.job.accounting()
        assert active >= 1   # real worker (and its conhost) are in the job
        assert sess.process.is_running()

        client = win32.connect_pipe_client(data_pipe, channel=Channel.DATA)
        img = b"REAL-E2E" * 4
        req = build_message(MessageType.OCR_REQUEST, channel=Channel.DATA, session_id=session_id,
                            request_id=new_request_id(), nonce=nonce, binary=img,
                            payload={"image_sha256": sha256(img).hexdigest(), "image_len": len(img),
                                     "width": 8, "height": 8})
        client.transport.send(req)
        reply = client.transport.recv()
        client.close()
        assert reply.type is MessageType.OCR_RESPONSE and reply.request_id == req.request_id

        broker.teardown(sess, reason="test done")
        time.sleep(0.3)
        assert not sess.process.is_running()   # kill-on-close / terminate killed the real worker
        assert broker.active_sessions == 0
    finally:
        broker.shutdown()


@windows_only
def test_real_broker_crash_kill_on_job_close():  # [REAL-CHILD]
    # Closing the session's Job handle (as on broker teardown/crash) terminates the
    # real worker: the Job ownership model guarantees no orphaned workers.
    ident = BrokerIdentity.dev_same_account()
    broker = Broker(ident, _catalog(), worker_mode="serve-dev")
    try:
        s = broker.start_session(ident.broker_sid, _catalog())
        proc = s.process
        assert proc.is_running()
        s.job.close()                    # simulate broker releasing the job (kill-on-close)
        assert proc.wait(5000)
    finally:
        broker.shutdown()


# ============================================================================
# DEFERRED (not passed)
# ============================================================================
@pytest.mark.skip(reason="DEFERRED to M-G: cross-account isolation (worker under "
                         "NT SERVICE\\EkosOcr, distinct parent SID) needs provisioned accounts")
def test_cross_account_isolation():  # pragma: no cover
    raise AssertionError("deferred")


@pytest.mark.skip(reason="DEFERRED: admin-only enforcement checks (e.g. observing a real "
                         "memory-limit kill) need elevation / a stress workload")
def test_memory_limit_enforcement_kill():  # pragma: no cover
    raise AssertionError("deferred")
