"""M-G.3 tests: production control-plane service host.

Labels:
  [REAL-WIN]  real Windows named pipe + real control client; a real CancelSynchronousIo
              bounded shutdown. Proves the control plane and lifecycle work, and that
              the control-pipe DACL authenticates by the *configured* parent SID.
  [MOCK]      injected broker / listener / connection for deterministic lifecycle and
              failure-path logic. Mocks never establish OS cross-account isolation.
  [DEFERRED]  distinct-account parent rejection by peer-SID (as opposed to by DACL)
              needs a second real account (M-G.5).

Single-account caveat: these run as one dev user, so the parent SID in the real-pipe
tests is that user. A genuinely different parent identity is exercised only by the
DACL-denial test (a non-granted account is refused by the OS) and, at M-G.5, by the
live distinct-SID peer check. Nothing here demonstrates cross-account isolation.

No real OCR, no model downloads, no service install/registration, no account/ACL change.
"""
from __future__ import annotations

import sys
import threading
import time

import pytest

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="service host is Windows-only")

# Import-time guard: the module-level test doubles below subclass Windows-only types that
# are imported under the platform check further down, so this module cannot even be
# COLLECTED off Windows. The hosted CI job runs on ubuntu-latest, where the per-test
# ``windows_only`` marker is too late -- collection fails before any test is selected.
if sys.platform != "win32":  # pragma: no cover - CI runs this branch on Linux
    pytest.skip("Windows-only: module-level fakes subclass the broker's WorkerLauncher", allow_module_level=True)

if sys.platform == "win32":
    from tide.document_pilot.ocr_worker import protocol as p, service_host as sh, win32
    from tide.document_pilot.ocr_worker.broker import (
        Broker, BrokerIdentity, BrokerLimits, LaunchResult, Session, WorkerLauncher)
    from tide.document_pilot.ocr_worker.protocol import Channel, MessageType, build_message
    from tide.document_pilot.ocr_worker.service_host import BrokerServiceConfig, BrokerServiceHost, ServiceHostError
    from tide.document_pilot.ocr_worker.parent_engine import PipeBrokerControlClient, ParentEngineError
    from tide.document_pilot.ocr_worker.worker_config import (
        InheritedHandleSpec, ResourceConfig, WorkerStartupConfig, ModelArtifactConfig)
    from tide.document_pilot.paddleocr_engine import RUNTIME_FILES
else:  # pragma: no cover
    sh = win32 = None


BROKER_SID = "S-1-5-21-777-888-999-2001"     # synthetic, distinct from the dev user
WORKER_SID = "S-1-5-21-777-888-999-2002"
STRANGER_SID = "S-1-5-21-777-888-999-2003"   # a parent SID the dev user is NOT


def _catalog():
    det = ModelArtifactConfig("detection", "PP-OCRv5_server_det", "v1", r"C:\x",
                              tuple(RUNTIME_FILES), tuple((f, "a" * 64) for f in RUNTIME_FILES))
    rec = ModelArtifactConfig("recognition", "PP-OCRv5_mobile_rec", "v1", r"C:\x",
                              tuple(RUNTIME_FILES), tuple((f, "b" * 64) for f in RUNTIME_FILES))
    return det, rec


# --- no-real-process launcher that reaches READY (reused M-F shape) [MOCK] ---
class _P:
    process_handle = 0

    def __init__(self, kill):
        self._run = True
        self._kill = kill

    def resume(self): pass
    def is_running(self): return self._run
    def wait(self, ms): return not self._run
    def terminate(self, code=1): self._run = False; self._kill()
    def close(self): pass


class _J:
    def __init__(self, kill): self._kill = kill
    def set_limits(self, **kw): pass
    def assign(self, h): pass
    def terminate(self, code=1): self._kill()
    def close(self): pass


class _TinyFakeLauncher(WorkerLauncher):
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


def _host(parent_sid, *, pipe_name=None, broker=None, **kw):
    cfg = BrokerServiceConfig(parent_sid=parent_sid, broker_sid=BROKER_SID, worker_sid=WORKER_SID)
    limits = BrokerLimits(readiness_timeout_s=5, heartbeat_timeout_s=3, watchdog_interval_s=0.1)
    if broker is None and kw.get("use_fake_launcher", True):
        ident = BrokerIdentity(broker_sid=BROKER_SID, expected_parent_sid=parent_sid, worker_sid=WORKER_SID)
        broker = Broker(ident, _catalog(), limits=limits, launcher=_TinyFakeLauncher(ident, limits))
    return BrokerServiceHost(cfg, _catalog(), limits=limits,
                             pipe_name=pipe_name or win32.generate_data_pipe_name(),
                             broker=broker, readiness_timeout_s=kw.get("readiness_timeout_s", 2.0),
                             shutdown_timeout_s=kw.get("shutdown_timeout_s", 5.0),
                             max_connections=kw.get("max_connections", 8))


# ============================================================================
# Config validation (fail closed)
# ============================================================================
@windows_only
def test_config_requires_pairwise_distinct_sids():  # [MOCK]
    good = BrokerServiceConfig(parent_sid="S-1-5-21-1-1-1-1", broker_sid="S-1-5-21-1-1-1-2",
                               worker_sid="S-1-5-21-1-1-1-3")
    assert good.validated() is good
    for a, b, c in [("S-1-5-21-1-1-1-1", "S-1-5-21-1-1-1-1", "S-1-5-21-1-1-1-3"),  # A==B
                    ("S-1-5-21-1-1-1-1", "S-1-5-21-1-1-1-2", "S-1-5-21-1-1-1-2"),  # B==W
                    ("S-1-5-21-1-1-1-1", "S-1-5-21-1-1-1-2", "S-1-5-21-1-1-1-1")]:  # A==W
        with pytest.raises(ServiceHostError):
            BrokerServiceConfig(parent_sid=a, broker_sid=b, worker_sid=c).validated()


@windows_only
@pytest.mark.parametrize("bad", ["", "nope", None])
def test_config_rejects_malformed_sid(bad):  # [MOCK]
    with pytest.raises(ServiceHostError):
        BrokerServiceConfig(parent_sid=bad, broker_sid=BROKER_SID, worker_sid=WORKER_SID).validated()


# ============================================================================
# Real control-pipe lifecycle round trip
# ============================================================================
@windows_only
def test_host_start_serve_roundtrip_and_bounded_stop():  # [REAL-WIN]
    me = win32.current_user_sid()
    host = _host(me)
    host.start()
    assert host.wait_listening(2) is True
    client = PipeBrokerControlClient(expected_worker_sid=WORKER_SID, pipe_name=host._pipe_name)
    try:
        assert client.ping() is True
        handle = client.open_session(_catalog())
        assert handle.session_id and handle.data_pipe_name.startswith(r"\\.\pipe\ekos-ocr-data-")
        assert host.broker.active_sessions == 1
        client.close_session(handle.session_id)
    finally:
        client.close()
    t0 = time.monotonic()
    host.request_stop()
    assert time.monotonic() - t0 < host._shutdown_timeout_s + 2   # bounded
    assert host.broker.active_sessions == 0
    assert not host._accept_thread.is_alive()


@windows_only
def test_request_stop_is_idempotent():  # [REAL-WIN]
    host = _host(win32.current_user_sid())
    host.start()
    host.wait_listening(2)
    host.request_stop()
    host.request_stop()   # second stop must be a no-op, no error


@windows_only
def test_start_twice_is_rejected():  # [REAL-WIN]
    host = _host(win32.current_user_sid())
    host.start()
    try:
        with pytest.raises(ServiceHostError):
            host.start()
    finally:
        host.request_stop()


# ============================================================================
# Control-pipe DACL authenticates by the configured parent SID
# ============================================================================
@windows_only
def test_control_pipe_dacl_refuses_non_parent_account():  # [REAL-WIN]
    # The host grants connect access ONLY to STRANGER_SID (which the dev user is not),
    # so the dev user's own connect attempt is refused by the OS DACL. This proves the
    # control pipe authenticates by the configured parent identity, not by "any local
    # process". (Assumes the test is not running as SYSTEM, which the SYSTEM ACE admits.)
    if win32.sids_equal(win32.current_user_sid(), "S-1-5-18"):
        pytest.skip("running as SYSTEM, which the control-pipe SYSTEM ACE always admits")
    host = _host(STRANGER_SID, use_fake_launcher=False,
                 broker=Broker(BrokerIdentity(broker_sid=BROKER_SID, expected_parent_sid=STRANGER_SID,
                                              worker_sid=WORKER_SID), _catalog()))
    host.start()
    try:
        assert host.wait_listening(2) is True
        with pytest.raises(win32.Win32Error):
            win32.connect_pipe_client(host._pipe_name, channel=Channel.CONTROL).abort()
    finally:
        host.request_stop()


# ============================================================================
# Bounded shutdown unblocks an idle, connected client (CancelSynchronousIo path)
# ============================================================================
@windows_only
def test_stop_unblocks_idle_connected_client():  # [REAL-WIN]
    me = win32.current_user_sid()
    host = _host(me)
    host.start()
    host.wait_listening(2)
    client = PipeBrokerControlClient(expected_worker_sid=WORKER_SID, pipe_name=host._pipe_name)
    try:
        assert client.ping() is True            # connection established, server thread now idle in recv
        time.sleep(0.2)
        assert any(r.thread and r.thread.is_alive() for r in host._conns)
        t0 = time.monotonic()
        host.request_stop()                     # must cancel the idle reader and join, bounded
        elapsed = time.monotonic() - t0
        assert elapsed < host._shutdown_timeout_s + 2
        assert all(not (r.thread and r.thread.is_alive()) for r in host._conns)
    finally:
        client.close()
        host.request_stop()


# ============================================================================
# Reconnect handling: a second parent connection after the first disconnects
# ============================================================================
@windows_only
def test_sequential_client_reconnect():  # [REAL-WIN]
    me = win32.current_user_sid()
    host = _host(me)
    host.start()
    host.wait_listening(2)
    try:
        for _ in range(2):
            client = PipeBrokerControlClient(expected_worker_sid=WORKER_SID, pipe_name=host._pipe_name)
            assert client.ping() is True
            h = client.open_session(_catalog())
            client.close_session(h.session_id)
            client.close()
            time.sleep(0.1)
    finally:
        host.request_stop()
    assert host.broker.active_sessions == 0


# ============================================================================
# Failure paths (deterministic, mocked)
# ============================================================================
class _StubListener:
    """Listener whose accept() always fails — simulates an unclaimable/failing pipe."""

    def __init__(self):
        self.closed = False

    def wait_listening(self, timeout=None):
        return False

    def accept(self):
        raise win32.Win32Error("accept always fails")

    def close(self):
        self.closed = True


@windows_only
def test_start_fails_closed_when_pipe_cannot_be_created():  # [MOCK]
    me = win32.current_user_sid()
    cfg = BrokerServiceConfig(parent_sid=me, broker_sid=BROKER_SID, worker_sid=WORKER_SID)
    ident = BrokerIdentity(broker_sid=BROKER_SID, expected_parent_sid=me, worker_sid=WORKER_SID)
    broker = Broker(ident, _catalog(), launcher=_TinyFakeLauncher(ident, BrokerLimits()))
    stub = _StubListener()
    host = BrokerServiceHost(cfg, _catalog(), broker=broker, pipe_name=win32.generate_data_pipe_name(),
                             listener_factory=lambda: stub, readiness_timeout_s=0.5)
    with pytest.raises(ServiceHostError):
        host.start()
    assert stub.closed is True        # listener cleaned up on fail-closed start
    assert host._stopped is True


@windows_only
def test_start_fails_closed_on_real_first_instance_collision():  # [REAL-WIN]
    me = win32.current_user_sid()
    name = win32.generate_data_pipe_name()
    squatter = win32.NamedPipeListener(name, allowed_sids=[me], channel=Channel.CONTROL)
    squat_thread = threading.Thread(target=lambda: _swallow(squatter.accept), daemon=True)
    squat_thread.start()
    squatter.wait_listening(2)
    try:
        host = _host(me, pipe_name=name, readiness_timeout_s=1.0)
        host._max_accept_errors = 2
        with pytest.raises(ServiceHostError):
            host.start()                 # name already claimed -> fail closed
        host.request_stop()
    finally:
        # unblock and release the squatter
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenThread.restype = wintypes.HANDLE
        k.OpenThread.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        th = k.OpenThread(0x0001, False, _thread_native_id(squat_thread))
        if th:
            ctypes.WinDLL("kernel32").CancelSynchronousIo(wintypes.HANDLE(th))
            k.CloseHandle(wintypes.HANDLE(th))
        squatter.close()


def _swallow(fn):
    try:
        conn = fn()
        conn.abort()
    except Exception:
        pass


def _thread_native_id(t):
    # native_id is available on the thread once started (Py3.8+).
    return t.native_id


# ============================================================================
# Connection cap (deterministic)
# ============================================================================
class _BlockingBroker:
    """Fake broker whose serve_control_connection blocks until released."""

    def __init__(self):
        self.release = threading.Event()
        self.served = 0
        self._lock = threading.Lock()

    def serve_control_connection(self, conn):
        with self._lock:
            self.served += 1
        self.release.wait(5)

    def shutdown(self):
        self.release.set()


class _FakeConn:
    def __init__(self):
        self.aborted = False

    def abort(self):
        self.aborted = True


@windows_only
def test_connection_cap_refuses_excess(monkeypatch):  # [MOCK]
    me = win32.current_user_sid()
    cfg = BrokerServiceConfig(parent_sid=me, broker_sid=BROKER_SID, worker_sid=WORKER_SID)
    fake = _BlockingBroker()
    host = BrokerServiceHost(cfg, _catalog(), broker=fake, pipe_name=win32.generate_data_pipe_name(),
                             max_connections=1, shutdown_timeout_s=3)
    c1, c2 = _FakeConn(), _FakeConn()
    host._dispatch(c1)             # accepted -> served (blocks in thread)
    time.sleep(0.1)
    host._dispatch(c2)             # over cap -> refused
    assert c2.aborted is True
    assert c1.aborted is False
    fake.release.set()             # unblock the served connection
    host.request_stop()


# ============================================================================
# SCM registration command is only produced, never executed
# ============================================================================
@windows_only
def test_scm_create_command_is_built_not_run():  # [MOCK]
    host = _host(win32.current_user_sid())
    try:
        cmd = host.scm_create_command(r"C:\ekos\broker.exe")
        assert "sc.exe create EkosOcrBroker" in cmd
        assert r'obj= "NT SERVICE\EkosOcrBroker"' in cmd
        assert "start= auto" in cmd
    finally:
        host.request_stop()


# ============================================================================
# Deferred: distinct-account peer-SID rejection (needs a 2nd real account)
# ============================================================================
@windows_only
def test_distinct_account_peer_sid_rejection_is_deferred():  # [DEFERRED]
    pytest.skip("rejecting a genuinely different parent account by peer process-token "
                "SID (beyond the DACL) needs a second provisioned account; M-G.5")


# ============================================================================
# M-H / §8.9 (partial) - restart cycles on the same pipe name
# ============================================================================
def _serve_one_session(host) -> None:
    """Drive one real control-pipe session against a running host."""
    client = PipeBrokerControlClient(expected_worker_sid=WORKER_SID, pipe_name=host._pipe_name)
    try:
        assert client.ping() is True
        handle = client.open_session(_catalog())
        client.close_session(handle.session_id)
    finally:
        client.close()


@windows_only
def test_host_stop_then_restart_cycle_serves_again():  # [REAL-WIN]
    """start -> serve -> stop, three times over, on the SAME pipe name.

    The tests above cover a single start/stop, a rejected double-start, a first-instance
    collision and sequential client reconnects *within* one host. The untested gap this
    closes is whether a host that has been stopped can be brought back up and **serve
    again** - the listener and handle half of M-G.1 §8.9's restart requirement.

    This is NOT SCM-driven and must never be cited as evidence for the SCM restart row:
    the broker service is deliberately not registered.
    """
    me = win32.current_user_sid()
    pipe = win32.generate_data_pipe_name()
    for cycle in range(3):
        host = _host(me, pipe_name=pipe)
        host.start()
        assert host.wait_listening(5), f"host never listened on cycle {cycle}"
        try:
            _serve_one_session(host)
        finally:
            host.request_stop()
            host.request_stop()      # idempotent across cycles, not just within one
        assert host.broker.active_sessions == 0, f"session leaked on cycle {cycle}"


@windows_only
def test_host_restart_does_not_leak_the_first_pipe_instance():  # [REAL-WIN]
    """After a stop, the name must be claimable by a DIFFERENT host object.

    The pipe's first instance is created with FILE_FLAG_FIRST_PIPE_INSTANCE, so a leaked
    instance handle would make the second start fail closed. This guards the handle
    bookkeeping of the CancelSynchronousIo shutdown path.
    """
    me = win32.current_user_sid()
    pipe = win32.generate_data_pipe_name()
    first = _host(me, pipe_name=pipe)
    first.start()
    assert first.wait_listening(5)
    first.request_stop()

    second = _host(me, pipe_name=pipe)
    second.start()                                  # must not raise
    try:
        assert second.wait_listening(5), "restarted host could not claim the freed name"
        _serve_one_session(second)                  # behavioural proof, not just a flag
    finally:
        second.request_stop()


@windows_only
def test_rapid_start_stop_cycles_do_not_cancel_io_on_a_recycled_thread_id():  # [REAL-WIN]
    """Regression for defect D10: CancelSynchronousIo on a STALE accept-thread id.

    `request_stop()` used to call `_cancel_thread_io(accept_tid)` unconditionally, with no
    liveness check - unlike the connection loop beside it, which guards with `is_alive()`.
    Windows recycles thread ids, so once the accept thread had exited, `OpenThread(tid)`
    could succeed against an unrelated live thread in this same process and
    `CancelSynchronousIo` would abort *that* thread's synchronous I/O. Under rapid
    start/stop/start cycles this aborted the interpreter with STATUS_STACK_BUFFER_OVERRUN
    (0xC0000409) in roughly one run in six.

    Many short-lived threads are created here deliberately, to make id recycling likely.
    A crash fails this test by killing the process, so the assertion is reaching the end.
    """
    me = win32.current_user_sid()
    for _ in range(12):
        host = _host(me)
        host.start()
        assert host.wait_listening(5)
        host.request_stop()
        host.request_stop()
        # Churn threads so the accept thread's id becomes a candidate for reuse.
        noise = [threading.Thread(target=lambda: time.sleep(0.001), daemon=True)
                 for _ in range(8)]
        for t in noise:
            t.start()
        for t in noise:
            t.join(timeout=1)
    assert True
