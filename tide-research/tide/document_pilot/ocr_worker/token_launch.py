"""M-G.2: cross-account worker token launch (code-side foundation).

This module mints a logon token for a *distinct, low-privilege worker account* and
launches the OCR worker under that identity via ``CreateProcessAsUserW`` (routed
through :func:`winspawn.spawn_with_handles`), preserving every M-E launch guarantee
(STARTUPINFOEXW + ``PROC_THREAD_ATTRIBUTE_HANDLE_LIST`` exact inheritance, suspended
start, Job-before-resume). It is the single authority for *worker identity*
validation on the launch path.

What it does NOT do (other milestones / provisioning, by design):

* It does not create the worker account, grant privileges, install a service, change
  machine ACLs, or write/read machine LSA secrets. Those are elevated provisioning
  steps (M-G.2 blocker B-SEC / B-BROKER).
* It does not prove cross-account isolation. A distinct-SID boundary is only
  *demonstrated* by the M-G.5 live-identity acceptance tests; this is the code that
  makes that launch possible.

Security invariants (fail closed, no secrets in messages):

* The worker credential is obtained through a narrow :class:`WorkerCredentialProvider`
  so a future LSA-secret-backed provider drops in without touching this code. The
  password lives only in a wipeable ctypes buffer and is cleared as soon as the logon
  call returns. It never reaches argv, environment, JSON IPC or any log/exception.
* ``LogonUserW`` uses ``LOGON32_LOGON_BATCH`` + ``LOGON32_PROVIDER_DEFAULT`` to mint a
  *primary* token. The token type is verified primary, and its user SID is verified:
  well-formed, != the broker SID, == the configured worker SID. A mismatch fails
  closed.
* After ``CreateProcessAsUserW`` (suspended), the child's *actual* process-token SID
  is read from the OS-held process handle and re-validated the same way, BEFORE the
  broker resumes the worker. A mismatch terminates the suspended child and raises.
* Token handles are closed on every success and failure path; a child created before a
  validation failure is terminated and closed.
* There is NO fallback to ``CreateProcessW`` / same-account execution. Any failure
  raises; the worker is never launched under the broker's own identity by accident.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes

from . import win32
from . import winspawn

LOGON32_LOGON_BATCH = 4
LOGON32_PROVIDER_DEFAULT = 0


class TokenLaunchError(OSError):
    """A token-launch step failed. Messages never contain credentials or secrets."""


class CredentialUnavailable(TokenLaunchError):
    """The worker credential could not be obtained or the logon failed (fail closed)."""


class IdentityValidationError(TokenLaunchError):
    """A minted or child token did not match the expected worker identity."""


# --- credential material ----------------------------------------------------
class WorkerCredential:
    """A worker logon credential whose password lives in a wipeable ctypes buffer.

    The password is held in a ``create_unicode_buffer`` so it can be zeroed the moment
    the logon call returns (:meth:`clear`). A production provider should materialize
    the secret straight into such a buffer (e.g. read it from an LSA secret), never via
    a Python ``str`` — a ``str`` is immutable and cannot itself be wiped.
    """

    def __init__(self, username: str, domain: str, password_buffer):
        if not (isinstance(username, str) and username):
            raise CredentialUnavailable("worker credential requires a username")
        self.username = username
        self.domain = domain or "."
        self._buf = password_buffer
        self._cleared = False

    @property
    def _password_arg(self):
        if self._cleared:
            raise TokenLaunchError("credential password already cleared")
        return self._buf

    def clear(self) -> None:
        """Zero the password buffer. Idempotent; safe to call on every path."""
        if not self._cleared and self._buf is not None:
            try:
                ctypes.memset(ctypes.addressof(self._buf), 0, ctypes.sizeof(self._buf))
            except TypeError:  # pragma: no cover - non-ctypes buffer in a test
                pass
        self._cleared = True


class WorkerCredentialProvider:
    """Narrow interface: return a fresh :class:`WorkerCredential` for the worker account.

    Deliberately minimal so a Windows-LSA-secret-backed implementation can replace the
    default without the launcher changing: read the machine-managed secret at call time,
    return it in a wipeable buffer, and never persist the plaintext.
    """

    account_username: str = ""
    account_domain: str = "."

    def acquire(self) -> "WorkerCredential":  # pragma: no cover - interface
        raise NotImplementedError


class FailClosedCredentialProvider(WorkerCredentialProvider):
    """Production default until an LSA-secret-backed provider exists — fails closed.

    Provisioning dependency (blocker B-SEC): a dedicated low-privilege local account
    (e.g. ``EkosOcrWorker``) whose password is stored in a machine LSA secret and
    rotated by the installer/service. Until the real provider is wired, ``acquire``
    raises, so the system never silently launches the worker under the broker's own
    account. This is the explicit production boundary required by M-G.2.
    """

    def __init__(self, account_username: str = "EkosOcrWorker", account_domain: str = "."):
        self.account_username = account_username
        self.account_domain = account_domain

    def acquire(self) -> "WorkerCredential":
        raise CredentialUnavailable(
            "no worker credential provider is configured: provision the dedicated "
            "worker account and an LSA-secret-backed provider before launching a worker")


class InMemoryCredentialProvider(WorkerCredentialProvider):
    """Dev/integration-test-only provider holding the secret in process memory.

    NOT persistence — nothing is written to disk. Intended only for elevated
    integration tests against a provisioned throwaway account, never for production.
    The input ``str`` cannot be wiped (Python immutability); it is copied into a
    wipeable buffer at :meth:`acquire` and that buffer is zeroed by the launcher.
    """

    def __init__(self, username: str, password: str, domain: str = "."):
        if not username:
            raise CredentialUnavailable("username required")
        self.account_username = username
        self.account_domain = domain
        self._password = password  # dev/test only

    def acquire(self) -> "WorkerCredential":
        buf = ctypes.create_unicode_buffer(self._password)
        return WorkerCredential(self.account_username, self.account_domain, buf)


# --- native logon helpers ---------------------------------------------------
def _load():
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    adv.LogonUserW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR,
                               wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    adv.LogonUserW.restype = wintypes.BOOL
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle.restype = wintypes.BOOL
    return adv, k32


_ADV, _K32 = _load()


def _logon_user_batch(cred: WorkerCredential) -> int:
    """Mint a primary token for ``cred`` via batch logon. Fail closed, no secrets leaked."""
    token = wintypes.HANDLE()
    ok = _ADV.LogonUserW(cred.username, cred.domain, cred._password_arg,
                         LOGON32_LOGON_BATCH, LOGON32_PROVIDER_DEFAULT, ctypes.byref(token))
    if not ok:
        raise CredentialUnavailable(f"worker logon failed (win32 error {ctypes.get_last_error()})")
    return token.value


def _close_token(token: int) -> None:
    if token:
        _K32.CloseHandle(wintypes.HANDLE(token))


# --- the launcher -----------------------------------------------------------
class WorkerTokenLauncher:
    """Mint, validate and launch the worker under a distinct worker identity.

    Drop-in for ``winspawn.spawn_with_handles`` from the broker's point of view:
    :meth:`launch` has the same signature and returns a suspended
    :class:`winspawn.SpawnedProcess`, which the broker then assigns to a Job and
    resumes. Every Windows call is injectable for deterministic, non-privileged tests;
    the defaults are the real ``LogonUserW`` / ``CreateProcessAsUserW`` path.
    """

    def __init__(self, *, credential_provider: WorkerCredentialProvider, expected_worker_sid: str,
                 broker_sid: str, spawn_fn=None, logon_fn=None, token_is_primary_fn=None,
                 token_user_sid_fn=None, process_token_sid_fn=None, close_token_fn=None):
        if not (isinstance(expected_worker_sid, str) and expected_worker_sid.startswith("S-")):
            raise IdentityValidationError("expected worker SID is invalid (fail closed)")
        if not (isinstance(broker_sid, str) and broker_sid.startswith("S-")):
            raise IdentityValidationError("broker SID is invalid (fail closed)")
        if win32.sids_equal(expected_worker_sid, broker_sid):
            raise IdentityValidationError(
                "worker and broker SIDs must differ: same identity is not isolation")
        self._provider = credential_provider
        self._worker_sid = expected_worker_sid
        self._broker_sid = broker_sid
        self._spawn = spawn_fn or winspawn.spawn_with_handles
        self._logon = logon_fn or _logon_user_batch
        self._is_primary = token_is_primary_fn or win32.token_is_primary
        self._token_sid = token_user_sid_fn or win32.token_user_sid
        self._proc_sid = process_token_sid_fn or win32.process_token_sid
        self._close_token = close_token_fn or _close_token

    def launch(self, command_line, inherit_handles, *, suspended: bool = True,
               env=None, cwd=None):
        cred = self._provider.acquire()
        if not isinstance(cred, WorkerCredential):
            raise CredentialUnavailable("credential provider returned no credential")
        token = None
        process = None
        try:
            token = self._logon(cred)           # LogonUserW(BATCH) -> primary token
            cred.clear()                         # wipe the password immediately
            if not token:
                raise CredentialUnavailable("worker logon produced no token")
            if not self._is_primary(token):
                raise IdentityValidationError("worker logon token is not a primary token")
            self._assert_worker_sid(self._token_sid(token), "worker logon token")

            # Create the worker SUSPENDED under the worker token. Identical launch path
            # to CreateProcessW bar the token, so exact handle inheritance is preserved.
            process = self._spawn(command_line, inherit_handles, token=token,
                                  suspended=suspended, env=env, cwd=cwd)

            # Validate the child's ACTUAL process token BEFORE the broker resumes it.
            self._assert_worker_sid(self._proc_sid(process.process_handle), "worker process token")

            result, process = process, None     # ownership passes to the caller
            return result
        finally:
            cred.clear()
            if token:
                try:
                    self._close_token(token)
                except Exception:
                    pass
            if process is not None:
                # A validation failed after the child was created: terminate it (it is
                # still suspended / never Job-assigned) and release its handles.
                try:
                    process.terminate(1)
                except Exception:
                    pass
                try:
                    process.close()
                except Exception:
                    pass

    def _assert_worker_sid(self, sid: str, what: str) -> None:
        if not (isinstance(sid, str) and sid.startswith("S-")):
            raise IdentityValidationError(f"{what} SID is malformed (fail closed)")
        if win32.sids_equal(sid, self._broker_sid):
            raise IdentityValidationError(f"{what} SID equals the broker SID: no isolation")
        if not win32.sids_equal(sid, self._worker_sid):
            raise IdentityValidationError(f"{what} SID does not match the expected worker identity")
