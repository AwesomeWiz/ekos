"""Cross-component integration coverage for the approved M-E…M-G stack.

This file tests integration between the service host, broker, token launcher and worker
bring-up. It deliberately asserts only behaviour that the approved M-E/M-F/M-G
documents already define — no M-H acceptance criteria are invented here, because the
repository contains no authoritative M-H specification (only the label "final
acceptance (M-H): not started" in the M-F report).

Key finding asserted below: because the production service host enforces pairwise
identity separation (A != B != W), a full-stack *same-account* end-to-end run through
the host is impossible **by design**. Final acceptance therefore genuinely requires
provisioned accounts; it is not something this environment can self-certify.

Labels: [REAL-WIN] real pipes/objects; [MOCK] injected launcher/job.
"""
from __future__ import annotations

import sys
import threading

import pytest

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows-only stack")

if sys.platform == "win32":
    from tide.document_pilot.ocr_worker import broker as B, protocol as p, win32
    from tide.document_pilot.ocr_worker.broker import (
        Broker, BrokerIdentity, BrokerLimits, Session)
    from tide.document_pilot.ocr_worker.service_host import (
        BrokerServiceConfig, BrokerServiceHost, ServiceHostError)
    from tide.document_pilot.ocr_worker.worker_config import ModelArtifactConfig
    from tide.document_pilot.paddleocr_engine import RUNTIME_FILES
else:  # pragma: no cover
    B = None

PARENT_SID = "S-1-5-21-444-555-666-4001"
BROKER_SID = "S-1-5-21-444-555-666-4002"
WORKER_SID = "S-1-5-21-444-555-666-4003"


def _catalog():
    det = ModelArtifactConfig("detection", "PP-OCRv5_server_det", "v1", r"C:\x",
                              tuple(RUNTIME_FILES), tuple((f, "a" * 64) for f in RUNTIME_FILES))
    rec = ModelArtifactConfig("recognition", "PP-OCRv5_mobile_rec", "v1", r"C:\x",
                              tuple(RUNTIME_FILES), tuple((f, "b" * 64) for f in RUNTIME_FILES))
    return det, rec


# ============================================================================
# Identity separation makes same-account full-stack E2E impossible by design
# ============================================================================
@windows_only
def test_service_host_refuses_dev_same_account_identity():  # [REAL-WIN]
    """The dev identity collapses A/B/W, which the production host must refuse.

    Consequence (recorded, not worked around): a real-worker end-to-end run through the
    production control plane cannot be performed in this single-account environment.
    """
    me = win32.current_user_sid()
    with pytest.raises(ServiceHostError):
        BrokerServiceConfig(parent_sid=me, broker_sid=me, worker_sid=me).validated()
    with pytest.raises(ServiceHostError):
        BrokerServiceHost(BrokerServiceConfig(parent_sid=me, broker_sid=me, worker_sid=me),
                          _catalog())


@windows_only
def test_dev_broker_identity_is_still_allowed_for_plumbing():  # [MOCK]
    # BrokerIdentity.dev_same_account() remains available for same-account plumbing
    # tests; it is the *service host* that refuses it in production.
    ident = BrokerIdentity.dev_same_account()
    assert ident.dev_mode is True
    assert ident.broker_sid == ident.worker_sid == ident.expected_parent_sid


# ============================================================================
# The M-G.2 token-launcher seam is reachable through the real Broker
# ============================================================================
class _FakeJob:
    def __init__(self, order): self._order = order
    def set_limits(self, **kw): assert kw.get("active_process") is None
    def assign(self, h): self._order.append("assign")
    def terminate(self, code=1): self._order.append("terminate")
    def close(self): pass


class _FakeSpawned:
    process_handle = 0x1234

    def __init__(self, order):
        self._order = order
        self._running = True

    def resume(self): self._order.append("resume")
    def is_running(self): return self._running
    def wait(self, ms): return not self._running
    def terminate(self, code=1): self._running = False
    def close(self): pass


@windows_only
def test_broker_passes_token_launcher_through_to_the_real_launcher():  # [MOCK]
    """Broker(token_launcher=...) must reach RealWorkerLauncher.launch, not _spawn."""
    order = []
    calls = {"n": 0, "handles": None}

    class _TL:
        def launch(self, cmd, handles, *, suspended=True, env=None, cwd=None):
            calls["n"] += 1
            calls["handles"] = list(handles)
            assert suspended is True
            return _FakeSpawned(order)

    ident = BrokerIdentity(broker_sid=BROKER_SID, expected_parent_sid=PARENT_SID,
                           worker_sid=WORKER_SID)
    limits = BrokerLimits(readiness_timeout_s=0.4, watchdog_interval_s=0.1)
    broker = Broker(ident, _catalog(), limits=limits, token_launcher=_TL(),
                    job_factory=lambda: _FakeJob(order))
    try:
        # A fake process cannot hold the *inherited* child-side lifecycle read end, so
        # once the real launcher closes the broker's copy, the subsequent WORKER_CONFIG
        # send legitimately breaks. That happens AFTER the launch path under test, so
        # the ordering assertions below are still exactly what we mean to check.
        with pytest.raises((B.BrokerError, win32.BrokenPipe)):
            broker.start_session(PARENT_SID, _catalog())
        assert calls["n"] == 1, "token launcher was not used by the real launcher"
        assert len(calls["handles"]) == 3, "handle allowlist changed"
        assert order[:2] == ["assign", "resume"], "Job must be assigned before resume"
    finally:
        broker.shutdown()


@windows_only
def test_broker_without_token_launcher_uses_the_default_spawn_path():  # [MOCK]
    order = []
    used = {"n": 0}

    def fake_spawn(cmd, handles, *, suspended=True, env=None, cwd=None, token=None):
        used["n"] += 1
        assert token is None
        return _FakeSpawned(order)

    ident = BrokerIdentity.dev_same_account()
    limits = BrokerLimits(readiness_timeout_s=0.4, watchdog_interval_s=0.1)
    broker = Broker(ident, _catalog(), limits=limits, spawn_fn=fake_spawn,
                    job_factory=lambda: _FakeJob(order))
    try:
        with pytest.raises((B.BrokerError, win32.BrokenPipe)):   # see note above
            broker.start_session(ident.broker_sid, _catalog())
        assert used["n"] == 1
    finally:
        broker.shutdown()


# ============================================================================
# Startup failure in the launch path tears everything down
# ============================================================================
@windows_only
def test_token_launch_failure_aborts_session_bring_up():  # [MOCK]
    from tide.document_pilot.ocr_worker import token_launch

    class _FailingTL:
        def launch(self, cmd, handles, *, suspended=True, env=None, cwd=None):
            raise token_launch.CredentialUnavailable("no provisioned credential")

    ident = BrokerIdentity(broker_sid=BROKER_SID, expected_parent_sid=PARENT_SID,
                           worker_sid=WORKER_SID)
    broker = Broker(ident, _catalog(), limits=BrokerLimits(readiness_timeout_s=0.4,
                                                           watchdog_interval_s=0.1),
                    token_launcher=_FailingTL())
    try:
        with pytest.raises((B.BrokerError, token_launch.CredentialUnavailable)):
            broker.start_session(PARENT_SID, _catalog())
        assert broker.active_sessions == 0      # nothing registered on failure
    finally:
        broker.shutdown()
