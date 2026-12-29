"""M-G.2 tests: cross-account worker token launch (code-side foundation).

Labels:
  [MOCK]      Windows identity/launch APIs are injected (deterministic, no privilege,
              no real cross-account launch). Mocks NEVER establish OS isolation.
  [REAL-WIN]  a real, NON-privileged Windows API call (token introspection; a
              deliberately-failing LogonUserW). Proves the binding and fail-closed
              path only — NOT cross-account isolation.
  [DEFERRED]  genuine distinct-identity launch needs a provisioned worker account +
              broker privileges (M-G.5); skipped here.

No real OCR, no model downloads, no service install, no account/ACL/privilege change.
Nothing here is evidence of a cross-account boundary; that is M-G.5 with live SIDs.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import sys
import threading

import pytest

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="token launch is Windows-only")

# Import-time guard: the module-level test doubles below subclass Windows-only types that
# are imported under the platform check further down, so this module cannot even be
# COLLECTED off Windows. The hosted CI job runs on ubuntu-latest, where the per-test
# ``windows_only`` marker is too late -- collection fails before any test is selected.
if sys.platform != "win32":  # pragma: no cover - CI runs this branch on Linux
    pytest.skip('Windows-only: module-level fakes subclass WorkerCredentialProvider', allow_module_level=True)

if sys.platform == "win32":
    from tide.document_pilot.ocr_worker import (
        broker as B, protocol as p, token_launch as tl, win32, winspawn)
    from tide.document_pilot.ocr_worker.broker import (
        Broker, BrokerIdentity, BrokerLimits, LaunchResult, Session, WorkerLauncher)
    from tide.document_pilot.ocr_worker.worker_config import ModelArtifactConfig
    from tide.document_pilot.paddleocr_engine import RUNTIME_FILES
else:  # pragma: no cover
    tl = win32 = winspawn = B = None


# Distinct synthetic SIDs (NOT live tokens — these only exercise the control flow).
WORKER_SID = "S-1-5-21-111-222-333-1001"
BROKER_SID = "S-1-5-21-111-222-333-1002"
PARENT_SID = "S-1-5-21-111-222-333-1003"
OTHER_SID = "S-1-5-21-111-222-333-9999"
SECRET_PW = "P@ssw0rd-do-not-log-7f3a"


# --- fakes ------------------------------------------------------------------
class FakeSpawned:
    """Stand-in for winspawn.SpawnedProcess (suspended child)."""

    def __init__(self, handle=0x4321):
        self.process_handle = handle
        self.resumed = False
        self.terminated = False
        self.closed = False

    def resume(self):
        self.resumed = True

    def is_running(self):
        return not self.terminated

    def wait(self, ms):
        return self.terminated

    def terminate(self, code=1):
        self.terminated = True

    def close(self):
        self.closed = True


class RecordingSpawn:
    def __init__(self, proc=None, raises=None):
        self.calls = []
        self._proc = proc if proc is not None else FakeSpawned()
        self._raises = raises

    def __call__(self, command_line, inherit_handles, *, token=None, suspended=True, env=None, cwd=None):
        self.calls.append(dict(command_line=command_line, inherit_handles=list(inherit_handles),
                               token=token, suspended=suspended, env=env, cwd=cwd))
        if self._raises is not None:
            raise self._raises
        return self._proc


class RecordingProvider(tl.WorkerCredentialProvider):
    def __init__(self, password=SECRET_PW, username="EkosOcrWorker", domain="."):
        self.account_username = username
        self.account_domain = domain
        self._password = password
        self.acquired = 0
        self.last = None

    def acquire(self):
        self.acquired += 1
        buf = ctypes.create_unicode_buffer(self._password)
        self.last = tl.WorkerCredential(self.account_username, self.account_domain, buf)
        return self.last


class FailingProvider(tl.WorkerCredentialProvider):
    def acquire(self):
        raise tl.CredentialUnavailable("no secret provisioned")


def _make(**kw):
    """Build a WorkerTokenLauncher with every Windows call injected.

    Returns (launcher, provider, spawn, closed_tokens).
    """
    provider = kw.pop("provider", None) or RecordingProvider()
    spawn = kw.pop("spawn", None) or RecordingSpawn()
    worker_sid = kw.pop("worker_sid", WORKER_SID)
    broker_sid = kw.pop("broker_sid", BROKER_SID)
    logon_token = kw.pop("logon_token", 0xABCD)
    is_primary = kw.pop("is_primary", True)
    logon_sid = kw.pop("logon_sid", WORKER_SID)
    child_sid = kw.pop("child_sid", WORKER_SID)
    logon_raises = kw.pop("logon_raises", None)
    assert not kw, f"unexpected kwargs {kw}"

    closed = []

    def logon_fn(cred):
        if logon_raises is not None:
            raise logon_raises
        return logon_token

    launcher = tl.WorkerTokenLauncher(
        credential_provider=provider, expected_worker_sid=worker_sid, broker_sid=broker_sid,
        spawn_fn=spawn, logon_fn=logon_fn,
        token_is_primary_fn=lambda t: is_primary,
        token_user_sid_fn=lambda t: logon_sid,
        process_token_sid_fn=lambda h: child_sid,
        close_token_fn=lambda t: closed.append(t))
    return launcher, provider, spawn, closed


# ============================================================================
# Construction fail-closed
# ============================================================================
@windows_only
def test_construction_rejects_same_broker_worker_sid():  # [MOCK]
    with pytest.raises(tl.IdentityValidationError):
        tl.WorkerTokenLauncher(credential_provider=FailingProvider(),
                               expected_worker_sid=BROKER_SID, broker_sid=BROKER_SID)


@windows_only
@pytest.mark.parametrize("w,b", [("not-a-sid", BROKER_SID), (WORKER_SID, ""), (None, BROKER_SID)])
def test_construction_rejects_malformed_sids(w, b):  # [MOCK]
    with pytest.raises(tl.IdentityValidationError):
        tl.WorkerTokenLauncher(credential_provider=FailingProvider(),
                               expected_worker_sid=w, broker_sid=b)


# ============================================================================
# Token acquisition success
# ============================================================================
@windows_only
def test_launch_success_uses_token_closes_it_and_clears_credential():  # [MOCK]
    launcher, provider, spawn, closed = _make()
    handles = [11, 22, 33]
    proc = launcher.launch("cmd", handles, suspended=True, env=None, cwd="C:/w")

    assert isinstance(proc, FakeSpawned) and proc.terminated is False and proc.closed is False
    assert provider.acquired == 1
    assert len(spawn.calls) == 1
    call = spawn.calls[0]
    assert call["token"] == 0xABCD              # the minted token was passed to spawn
    assert call["token"] is not None            # never same-account (no token)
    assert call["inherit_handles"] == handles   # exact allowlist preserved, nothing added
    assert call["suspended"] is True            # suspended creation preserved
    assert closed == [0xABCD]                   # token closed exactly once on success
    assert provider.last._cleared is True       # password buffer wiped


@windows_only
def test_launch_never_passes_token_none_to_spawn():  # [MOCK] no same-account fallback
    launcher, provider, spawn, closed = _make()
    launcher.launch("cmd", [1], suspended=True)
    assert spawn.calls[0]["token"] is not None


# ============================================================================
# Token acquisition / logon failures (fail closed, no spawn, token cleanup)
# ============================================================================
@windows_only
def test_credential_provider_failure_fails_closed():  # [MOCK]
    launcher, provider, spawn, closed = _make(provider=FailingProvider())
    with pytest.raises(tl.CredentialUnavailable):
        launcher.launch("cmd", [1])
    assert spawn.calls == []                    # worker never created
    assert closed == []                         # no token to close


@windows_only
def test_logon_failure_fails_closed_and_clears_credential():  # [MOCK]
    launcher, provider, spawn, closed = _make(logon_raises=tl.CredentialUnavailable("bad creds"))
    with pytest.raises(tl.CredentialUnavailable):
        launcher.launch("cmd", [1])
    assert spawn.calls == []
    assert provider.last._cleared is True       # cleared even though logon failed


# ============================================================================
# Token type / SID validation (before spawn)
# ============================================================================
@windows_only
def test_wrong_token_type_rejected_before_spawn():  # [MOCK]
    launcher, provider, spawn, closed = _make(is_primary=False)
    with pytest.raises(tl.IdentityValidationError):
        launcher.launch("cmd", [1])
    assert spawn.calls == []                    # not spawned
    assert closed == [0xABCD]                   # token still closed


@windows_only
def test_wrong_worker_sid_rejected_before_spawn():  # [MOCK]
    launcher, provider, spawn, closed = _make(logon_sid=OTHER_SID)
    with pytest.raises(tl.IdentityValidationError):
        launcher.launch("cmd", [1])
    assert spawn.calls == []
    assert closed == [0xABCD]


@windows_only
def test_logon_token_equal_to_broker_sid_rejected():  # [MOCK] no-isolation guard
    launcher, provider, spawn, closed = _make(logon_sid=BROKER_SID)
    with pytest.raises(tl.IdentityValidationError) as ei:
        launcher.launch("cmd", [1])
    assert "broker" in str(ei.value).lower()
    assert spawn.calls == []
    assert closed == [0xABCD]


@windows_only
@pytest.mark.parametrize("bad", ["", "garbage", "1-2-3", None])
def test_malformed_logon_sid_rejected(bad):  # [MOCK]
    launcher, provider, spawn, closed = _make(logon_sid=bad)
    with pytest.raises(tl.IdentityValidationError):
        launcher.launch("cmd", [1])
    assert spawn.calls == []
    assert closed == [0xABCD]


# ============================================================================
# Post-launch child-process-token validation (after spawn, before resume)
# ============================================================================
@windows_only
def test_child_token_mismatch_terminates_suspended_child():  # [MOCK]
    proc = FakeSpawned()
    launcher, provider, spawn, closed = _make(spawn=RecordingSpawn(proc=proc),
                                              logon_sid=WORKER_SID, child_sid=OTHER_SID)
    with pytest.raises(tl.IdentityValidationError):
        launcher.launch("cmd", [1])
    assert spawn.calls and spawn.calls[0]["token"] == 0xABCD   # it WAS spawned
    assert proc.terminated is True and proc.closed is True      # then torn down
    assert proc.resumed is False                                # never resumed
    assert closed == [0xABCD]                                   # token closed


@windows_only
def test_child_token_equal_to_broker_sid_rejected():  # [MOCK]
    proc = FakeSpawned()
    launcher, provider, spawn, closed = _make(spawn=RecordingSpawn(proc=proc), child_sid=BROKER_SID)
    with pytest.raises(tl.IdentityValidationError) as ei:
        launcher.launch("cmd", [1])
    assert "broker" in str(ei.value).lower()
    assert proc.terminated is True and proc.closed is True


# ============================================================================
# Spawn (CreateProcessAsUserW) failure cleanup
# ============================================================================
@windows_only
def test_spawn_failure_closes_token_and_clears_credential():  # [MOCK]
    launcher, provider, spawn, closed = _make(spawn=RecordingSpawn(raises=winspawn.SpawnError("boom")))
    with pytest.raises(winspawn.SpawnError):
        launcher.launch("cmd", [1])
    assert closed == [0xABCD]                    # token closed on spawn failure
    assert provider.last._cleared is True


# ============================================================================
# No plaintext credential in args / logs / exceptions
# ============================================================================
@windows_only
def test_no_plaintext_password_in_spawn_arguments():  # [MOCK]
    launcher, provider, spawn, closed = _make()
    launcher.launch(f"worker.py --bootstrap 7", [1, 2, 3], env={"PATH": "x"}, cwd="C:/w")
    blob = repr(spawn.calls)
    assert SECRET_PW not in blob                 # password never on argv / env / cwd


@windows_only
def test_no_plaintext_password_in_error_messages():  # [MOCK]
    # Logon fails with a message that must not echo the secret.
    launcher, provider, spawn, closed = _make(
        logon_raises=tl.CredentialUnavailable("worker logon failed (win32 error 1326)"))
    with pytest.raises(tl.CredentialUnavailable) as ei:
        launcher.launch("cmd", [1])
    assert SECRET_PW not in str(ei.value)


# ============================================================================
# WorkerCredential buffer wiping
# ============================================================================
@windows_only
def test_credential_clear_zeroes_buffer_and_blocks_reuse():  # [MOCK]
    buf = ctypes.create_unicode_buffer("topsecret")
    cred = tl.WorkerCredential("EkosOcrWorker", ".", buf)
    assert cred._password_arg is buf
    cred.clear()
    assert bytes(buf) == b"\x00" * ctypes.sizeof(buf)        # wiped
    with pytest.raises(tl.TokenLaunchError):
        _ = cred._password_arg                               # cannot be reused
    cred.clear()                                             # idempotent


@windows_only
def test_in_memory_provider_is_not_persistence():  # [MOCK]
    prov = tl.InMemoryCredentialProvider("EkosOcrWorker", SECRET_PW)
    cred = prov.acquire()
    assert isinstance(cred, tl.WorkerCredential)
    assert cred.username == "EkosOcrWorker" and cred.domain == "."


# ============================================================================
# winspawn: CreateProcessAsUserW argument construction (mocked native call)
# ============================================================================
def _inheritable_handle():
    pipe = win32.create_anonymous_pipe()
    pipe.set_inheritable(read=True, write=False)
    return pipe


@windows_only
def test_spawn_with_token_routes_to_createprocessasuser(monkeypatch):  # [MOCK]
    records = []

    def fake_asuser(hToken, app, cmd, pa, ta, inherit, flags, env, cwd, startup, info):
        records.append((getattr(hToken, "value", hToken), bool(inherit), int(flags)))
        return 1  # pretend success; info left zeroed (we never use the process)

    def forbidden(*a, **k):
        raise AssertionError("CreateProcessW must not be called when a token is supplied")

    monkeypatch.setattr(winspawn._ADV, "CreateProcessAsUserW", fake_asuser)
    monkeypatch.setattr(winspawn._K32, "CreateProcessW", forbidden)

    pipe = _inheritable_handle()
    try:
        winspawn.spawn_with_handles("x", [pipe.read_handle], suspended=True, token=0x4321)
    finally:
        pipe.close()

    assert records, "CreateProcessAsUserW was not called"
    token_val, inherit, flags = records[0]
    assert token_val == 0x4321                               # the token was passed through
    assert inherit is True                                   # bInheritHandles TRUE preserved
    assert flags & winspawn._EXTENDED_STARTUPINFO_PRESENT     # handle-list attr path preserved
    assert flags & winspawn._CREATE_SUSPENDED                 # suspended preserved
    assert flags & winspawn._CREATE_NO_WINDOW


@windows_only
def test_spawn_without_token_still_uses_createprocessw(monkeypatch):  # [MOCK] no behavior change
    records = []

    def fake_cpw(app, cmd, pa, ta, inherit, flags, env, cwd, startup, info):
        records.append((bool(inherit), int(flags)))
        return 1

    def forbidden(*a, **k):
        raise AssertionError("CreateProcessAsUserW must not be called without a token")

    monkeypatch.setattr(winspawn._K32, "CreateProcessW", fake_cpw)
    monkeypatch.setattr(winspawn._ADV, "CreateProcessAsUserW", forbidden)

    pipe = _inheritable_handle()
    try:
        winspawn.spawn_with_handles("x", [pipe.read_handle], suspended=True)
    finally:
        pipe.close()

    assert records and records[0][0] is True
    assert records[0][1] & winspawn._CREATE_SUSPENDED


# ============================================================================
# Broker integration: RealWorkerLauncher routes through the token launcher,
# and still assigns the Job BEFORE resuming the worker.
# ============================================================================
def _catalog():
    det = ModelArtifactConfig("detection", "PP-OCRv5_server_det", "v1", r"C:\x",
                              tuple(RUNTIME_FILES), tuple((f, "a" * 64) for f in RUNTIME_FILES))
    rec = ModelArtifactConfig("recognition", "PP-OCRv5_mobile_rec", "v1", r"C:\x",
                              tuple(RUNTIME_FILES), tuple((f, "b" * 64) for f in RUNTIME_FILES))
    return det, rec


class _FakeJob:
    def __init__(self, order):
        self._order = order

    def set_limits(self, **kw):
        assert kw.get("active_process") is None

    def assign(self, handle):
        self._order.append("assign")

    def terminate(self, code=1):
        self._order.append("terminate")

    def close(self):
        pass


@windows_only
def test_real_launcher_routes_through_token_launcher_and_assigns_before_resume():  # [MOCK]
    order = []

    class _TL:
        def __init__(self):
            self.calls = 0
            self.handles = None

        def launch(self, cmd, handles, *, suspended=True, env=None, cwd=None):
            self.calls += 1
            self.handles = list(handles)
            assert suspended is True
            proc = FakeSpawned()
            real_resume = proc.resume

            def resume():
                order.append("resume")
                real_resume()

            proc.resume = resume
            return proc

    token_launcher = _TL()
    ident = BrokerIdentity(broker_sid=BROKER_SID, expected_parent_sid=PARENT_SID, worker_sid=WORKER_SID)
    launcher = B.RealWorkerLauncher(ident, BrokerLimits(), worker_mode="serve-dev",
                                    token_launcher=token_launcher,
                                    job_factory=lambda: _FakeJob(order))
    session = Session(session_id=p.new_session_id(), nonce=p.new_nonce(), parent_sid=PARENT_SID,
                      data_pipe_name=win32.generate_data_pipe_name(), models=_catalog())
    session.lock = threading.Lock()
    result = launcher.launch(session)
    try:
        assert token_launcher.calls == 1                 # token launcher was used, not _spawn
        assert len(token_launcher.handles) == 3          # the three inherited handles only
        assert order == ["assign", "resume"]             # Job assigned BEFORE resume (M-E invariant)
    finally:
        for pipe in result.pipes:
            try:
                pipe.close()
            except Exception:
                pass


@windows_only
def test_real_launcher_without_token_launcher_uses_spawn_fn():  # [MOCK] default path intact
    used = {"spawn": 0}

    def fake_spawn(cmd, handles, *, suspended=True, env=None, cwd=None, token=None):
        used["spawn"] += 1
        assert token is None                              # dev/default path: no token
        return FakeSpawned()

    order = []
    ident = BrokerIdentity.dev_same_account()
    launcher = B.RealWorkerLauncher(ident, BrokerLimits(), worker_mode="serve-dev",
                                    spawn_fn=fake_spawn, job_factory=lambda: _FakeJob(order))
    session = Session(session_id=p.new_session_id(), nonce=p.new_nonce(), parent_sid=ident.broker_sid,
                      data_pipe_name=win32.generate_data_pipe_name(), models=_catalog())
    session.lock = threading.Lock()
    result = launcher.launch(session)
    try:
        assert used["spawn"] == 1
    finally:
        for pipe in result.pipes:
            try:
                pipe.close()
            except Exception:
                pass


# ============================================================================
# REAL non-privileged Windows verification (NOT cross-account evidence)
# ============================================================================
@windows_only
def test_real_process_token_sid_matches_current_user():  # [REAL-WIN]
    sid = win32.process_token_sid(win32._K32.GetCurrentProcess())
    assert win32.sids_equal(sid, win32.current_user_sid())


@windows_only
def test_real_token_is_primary_for_current_process():  # [REAL-WIN]
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    adv.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    adv.OpenProcessToken.restype = wintypes.BOOL
    tok = wintypes.HANDLE()
    assert adv.OpenProcessToken(k.GetCurrentProcess(), 0x0008, ctypes.byref(tok))
    try:
        assert win32.token_is_primary(tok.value) is True
    finally:
        k.CloseHandle(tok)


@windows_only
def test_real_logon_user_with_bad_credentials_fails_closed():  # [REAL-WIN]
    # A real LogonUserW call with a bogus account/password must fail closed (no token).
    # Proves the binding and the fail-closed path; it does NOT create any account or
    # demonstrate a cross-account launch.
    prov = tl.InMemoryCredentialProvider(f"ekos_no_such_user_{p.new_nonce()[:8]}", "definitely-wrong-pw")
    cred = prov.acquire()
    try:
        with pytest.raises(tl.CredentialUnavailable):
            tl._logon_user_batch(cred)
    finally:
        cred.clear()


@windows_only
def test_real_distinct_identity_launch_is_deferred():  # [DEFERRED]
    pytest.skip("genuine distinct-account launch requires a provisioned worker account "
                "+ broker privileges (M-G.5); mocked SIDs are not cross-account evidence")
