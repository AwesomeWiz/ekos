"""M-G.5: cross-account isolation qualification harness.

Implements the M-G.1 §8 / M-G.0 §5 "Group E" acceptance matrix as an *executable,
reproducible* harness that reports status per check with the **live token SIDs** it
observed. It is deliberately a reporter, not an assertion suite: it runs in whatever
state the machine is in and tells the truth about it, so an unprovisioned run yields
``NOT-QUALIFIED`` rather than a false pass.

Design rule enforced here: a check may only report ``PASS`` when it was evaluated
against genuinely distinct live identities. Same-account runs report
``NOT-QUALIFIED`` (nothing was proven) or ``FAIL`` (something was actively shown to be
unprotected) — never ``PASS``. :func:`is_cross_account_qualified` is the single
predicate allowed to conclude isolation, and it requires every identity-dependent
check to have passed.

Negative control: in a same-account configuration the harness *demonstrates* that one
process can open another with ``PROCESS_TERMINATE``. That is real evidence of the gap
M-G exists to close — it is reported as a FAIL of the isolation property, not hidden.

This module performs no privileged operation: it opens process handles for probing,
reads token SIDs, and constructs (never registers) nothing else. It does not create
accounts, grant privileges, write LSA secrets, install services or change ACLs.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import ctypes
from ctypes import wintypes

from . import win32

PROCESS_TERMINATE = 0x0001
PROCESS_VM_READ = 0x0010
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_ERROR_ACCESS_DENIED = 5
_ERROR_INVALID_PARAMETER = 87

STATUS_PASS = "PASS"
STATUS_FAIL = "FAIL"
STATUS_SKIP = "SKIP"
STATUS_NOT_QUALIFIED = "NOT-QUALIFIED"


class QualificationError(RuntimeError):
    """The qualification harness could not run a check. Messages carry no secrets."""


def _load():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    return k


_K32 = _load()


@dataclass(frozen=True)
class ProcessAccessProbe:
    """Whether ``OpenProcess(desired_access, pid)`` succeeded, and why not if it failed."""

    pid: int
    desired_access: int
    granted: bool
    win32_error: int

    @property
    def access_denied(self) -> bool:
        return (not self.granted) and self.win32_error == _ERROR_ACCESS_DENIED


def probe_process_access(pid: int, desired_access: int = PROCESS_TERMINATE) -> ProcessAccessProbe:
    """Real, non-privileged probe: can this process obtain ``desired_access`` on ``pid``?

    This is the primitive behind M-G.1 §8 test 7 ("parent cannot control worker"). It
    opens and immediately closes the handle; it never terminates anything.
    """
    ctypes.set_last_error(0)
    handle = _K32.OpenProcess(desired_access, False, int(pid))
    error = ctypes.get_last_error()
    if handle:
        _K32.CloseHandle(wintypes.HANDLE(handle))
        return ProcessAccessProbe(pid=int(pid), desired_access=desired_access,
                                  granted=True, win32_error=0)
    return ProcessAccessProbe(pid=int(pid), desired_access=desired_access,
                              granted=False, win32_error=error)


def assert_distinct_identities(parent_sid: str, broker_sid: str, worker_sid: str) -> None:
    """The canonical A != B != W pairwise check. Fail closed on malformed or collapsed SIDs.

    Single authority for identity separation so no component re-implements it.
    """
    roles = (("parent", parent_sid), ("broker", broker_sid), ("worker", worker_sid))
    for role, sid in roles:
        if not (isinstance(sid, str) and sid.startswith("S-")):
            raise QualificationError(f"{role} SID is invalid (fail closed)")
    pairs = (("parent", parent_sid, "broker", broker_sid),
             ("broker", broker_sid, "worker", worker_sid),
             ("parent", parent_sid, "worker", worker_sid))
    for left_role, left, right_role, right in pairs:
        if win32.sids_equal(left, right):
            raise QualificationError(
                f"{left_role} and {right_role} SIDs are identical: same identity is not isolation")


def identities_are_distinct(parent_sid, broker_sid, worker_sid) -> bool:
    try:
        assert_distinct_identities(parent_sid, broker_sid, worker_sid)
        return True
    except QualificationError:
        return False


@dataclass(frozen=True)
class QualificationCheck:
    """One M-G.1 §8 acceptance check and what was actually observed."""

    id: str
    title: str
    status: str
    detail: str
    evidence: dict = field(default_factory=dict)

    @property
    def identity_dependent(self) -> bool:
        """True if this check can only be concluded with genuinely distinct identities."""
        return self.id in REQUIRED_IDENTITY_CHECKS


#: The M-G.1 §8 acceptance matrix, verbatim, as ``(id, title, identity_dependent)``.
#: The id **is** the §8 item number, so the matrix cannot drift from the approved
#: document. (M-G audit defect D1b: the termination-boundary check was previously filed
#: as ``E5``, which is §8 item 5 "peer verification source"; it is §8 item 7.)
ACCEPTANCE_ITEMS: tuple[tuple[str, str, bool], ...] = (
    ("E1", "Distinct identities (A != B != W)", True),
    ("E2", "Authorized IPC round trip (A -> W)", False),
    ("E3", "Unauthorized control pipe refused (DACL + peer SID)", True),
    ("E4", "Unauthorized data pipe refused (DACL + peer SID)", True),
    ("E5", "Peer verification reads the peer process-token SID", True),
    ("E6", "Worker cannot reach the parent; inherited handles are exactly three", True),
    ("E7", "Parent cannot terminate the worker", True),
    ("E8", "Broker can terminate the worker", True),
    ("E9", "No orphans: broker death and SCM restart leave zero workers", False),
    ("E10", "Model policy: non-admin denied; worker stages and loads", True),
)

ACCEPTANCE_TITLES = {item_id: title for item_id, title, _ in ACCEPTANCE_ITEMS}

#: Checks from M-G.1 §8 that CANNOT be concluded without distinct live identities, and
#: which must therefore ALL be present and PASS before any isolation claim is made.
#: This matches M-G.1 §8 and the M-G.4-G.6 report's own list (E1/E3/E4/E5/E6/E7/E8/E10).
REQUIRED_IDENTITY_CHECKS = frozenset(item_id for item_id, _, dependent in ACCEPTANCE_ITEMS
                                     if dependent)


class CrossAccountQualifier:
    """Runs the M-G.1 §8 matrix and reports honestly about what was proven.

    ``worker_pid`` / ``broker_pid``, when supplied by a live deployment, enable the
    process-access checks. ``observed_worker_sid`` is the worker's *live* token SID as
    read from its process token — the only acceptable evidence for the worker identity.
    """

    def __init__(self, *, parent_sid: str, broker_sid: str, worker_sid: str,
                 credential_provider=None, worker_pid: int | None = None,
                 observed_worker_sid: str | None = None,
                 observed_parent_sid: str | None = None,
                 observed_broker_sid: str | None = None):
        self.parent_sid = parent_sid
        self.broker_sid = broker_sid
        self.worker_sid = worker_sid
        self.credential_provider = credential_provider
        self.worker_pid = worker_pid
        self.observed_worker_sid = observed_worker_sid
        self.observed_parent_sid = observed_parent_sid or _safe_current_sid()
        # NOT defaulted to the current process: the broker runs as a different identity,
        # so there is no honest local fallback. Absent => E1 cannot be concluded.
        self.observed_broker_sid = observed_broker_sid

    # --- individual checks ------------------------------------------------
    def check_distinct_identities(self) -> QualificationCheck:
        """§8.1 — A != B != W from *live* tokens."""
        title = ACCEPTANCE_TITLES["E1"]
        evidence = {"configured_parent_sid": self.parent_sid,
                    "configured_broker_sid": self.broker_sid,
                    "configured_worker_sid": self.worker_sid,
                    "observed_parent_sid": self.observed_parent_sid,
                    "observed_broker_sid": self.observed_broker_sid,
                    "observed_worker_sid": self.observed_worker_sid}
        if not identities_are_distinct(self.parent_sid, self.broker_sid, self.worker_sid):
            return QualificationCheck("E1", title, STATUS_FAIL,
                                      "configured identities are collapsed or malformed", evidence)
        # §8.1 is "A != B != W from LIVE tokens": all THREE must have been observed.
        # Before the M-G audit fix (defect D5) the broker's live SID was never read, so
        # E1 could pass on a configuration value for B while only A and W were observed.
        observed = {"parent": self.observed_parent_sid, "broker": self.observed_broker_sid,
                    "worker": self.observed_worker_sid}
        absent = sorted(role for role, sid in observed.items() if not sid)
        if absent:
            return QualificationCheck(
                "E1", title, STATUS_NOT_QUALIFIED,
                "no live token SID was observed for: " + ", ".join(absent)
                + "; configuration alone is not evidence", evidence)
        pairs = (("worker", "parent"), ("worker", "broker"), ("parent", "broker"))
        for left, right in pairs:
            if win32.sids_equal(observed[left], observed[right]):
                return QualificationCheck(
                    "E1", title, STATUS_FAIL,
                    f"the live {left} and {right} token SIDs are equal "
                    "(same-account: not isolated)", evidence)
        for role, configured in (("worker", self.worker_sid), ("broker", self.broker_sid),
                                 ("parent", self.parent_sid)):
            if not win32.sids_equal(observed[role], configured):
                return QualificationCheck(
                    "E1", title, STATUS_FAIL,
                    f"the live {role} token SID does not match the configured identity", evidence)
        return QualificationCheck("E1", title, STATUS_PASS,
                                  "three live token SIDs observed, pairwise distinct and "
                                  "matching configuration", evidence)

    def check_parent_cannot_terminate_worker(self) -> QualificationCheck:
        """§8.7 — as the parent, OpenProcess(PROCESS_TERMINATE, worker) must be DENIED."""
        title = ACCEPTANCE_TITLES["E7"]
        if self.worker_pid is None:
            return QualificationCheck("E7", title, STATUS_NOT_QUALIFIED,
                                      "no live worker pid supplied", {})
        probe = probe_process_access(self.worker_pid, PROCESS_TERMINATE)
        evidence = {"worker_pid": probe.pid, "granted": probe.granted,
                    "win32_error": probe.win32_error,
                    "observed_parent_sid": self.observed_parent_sid,
                    "observed_worker_sid": self.observed_worker_sid}
        if probe.granted:
            same_account = bool(self.observed_worker_sid) and win32.sids_equal(
                self.observed_worker_sid, self.observed_parent_sid or "")
            return QualificationCheck(
                "E7", title, STATUS_FAIL,
                "PROCESS_TERMINATE was GRANTED on the worker"
                + (" (same-account configuration: the isolation this check exists to prove "
                   "is absent by construction)" if same_account else ""),
                evidence)
        if probe.access_denied:
            return QualificationCheck("E7", title, STATUS_PASS,
                                      "PROCESS_TERMINATE was denied (access denied)", evidence)
        return QualificationCheck("E7", title, STATUS_NOT_QUALIFIED,
                                  f"probe inconclusive (win32 error {probe.win32_error})", evidence)

    def check_credential_provider_fail_closed(self) -> QualificationCheck:
        """Credential-provider fail-closed behaviour (M-G.2 boundary, re-qualified here)."""
        from . import token_launch
        provider = self.credential_provider
        if provider is None:
            provider = token_launch.FailClosedCredentialProvider()
        try:
            provider.acquire()
        except token_launch.CredentialUnavailable:
            return QualificationCheck("C1", "Credential provider fails closed", STATUS_PASS,
                                      "acquire() refused without a provisioned credential", {})
        except Exception as exc:  # noqa: BLE001 - any other failure is still fail-closed
            return QualificationCheck("C1", "Credential provider fails closed", STATUS_PASS,
                                      f"acquire() refused ({type(exc).__name__})", {})
        return QualificationCheck("C1", "Credential provider fails closed", STATUS_NOT_QUALIFIED,
                                  "a credential was returned; provisioned-credential path in use", {})

    def check_identity_guard_rejects_same_sid(self) -> QualificationCheck:
        """The token launcher must refuse to be built with worker SID == broker SID."""
        from . import token_launch
        try:
            token_launch.WorkerTokenLauncher(
                credential_provider=token_launch.FailClosedCredentialProvider(),
                expected_worker_sid=self.broker_sid, broker_sid=self.broker_sid)
        except token_launch.IdentityValidationError:
            return QualificationCheck("C2", "Launcher refuses worker==broker identity", STATUS_PASS,
                                      "construction refused a collapsed identity", {})
        return QualificationCheck("C2", "Launcher refuses worker==broker identity", STATUS_FAIL,
                                  "a collapsed worker/broker identity was accepted", {})

    # --- driver -----------------------------------------------------------
    #: §8 items this harness can execute locally. Everything else in the matrix needs a
    #: live, provisioned, distinct-account deployment and is reported NOT-QUALIFIED with
    #: its reason, rather than omitted — an omitted check used to make the matrix look
    #: complete while proving nothing (M-G audit defect D1).
    _NOT_LOCALLY_EXECUTABLE = {
        "E2": "requires a provisioned worker and a live OCR session",
        "E3": "requires a second, distinct local account to be refused on the control pipe",
        "E4": "requires a second, distinct local account to be refused on the data pipe",
        "E5": "requires a live unauthorized peer whose process token can be read",
        "E6": "requires a live worker process running as the dedicated worker account",
        "E8": "requires a registered broker service holding the worker's Job Object",
        "E9": "requires a registered service and an SCM-driven restart",
        "E10": "requires a provisioned production model tree and the real worker SID",
    }

    def run(self) -> list[QualificationCheck]:
        """The COMPLETE §8 matrix: executed checks plus explicit NOT-QUALIFIED entries."""
        executed = {"E1": self.check_distinct_identities(),
                    "E7": self.check_parent_cannot_terminate_worker()}
        checks: list[QualificationCheck] = []
        for item_id, title, _ in ACCEPTANCE_ITEMS:
            if item_id in executed:
                checks.append(executed[item_id])
            else:
                checks.append(QualificationCheck(
                    item_id, title, STATUS_NOT_QUALIFIED,
                    self._NOT_LOCALLY_EXECUTABLE[item_id], {}))
        checks.append(self.check_credential_provider_fail_closed())
        checks.append(self.check_identity_guard_rejects_same_sid())
        return checks


def _safe_current_sid() -> str | None:
    try:
        return win32.current_user_sid()
    except Exception:  # pragma: no cover - token unavailable
        return None


def missing_required_checks(checks) -> tuple[str, ...]:
    """Required §8 identity-dependent checks that are absent from ``checks``."""
    present = {c.id for c in checks}
    return tuple(sorted(REQUIRED_IDENTITY_CHECKS - present))


def is_cross_account_qualified(checks) -> bool:
    """True ONLY if the whole required §8 matrix is present and passed.

    The single predicate permitted to conclude cross-account isolation. Three
    independent conditions, all necessary:

    1. **No check anywhere is FAIL.** A FAIL is a disproof; it cannot be outweighed.
    2. **Every required identity-dependent check is present.** A check that was never
       run proves nothing, so an absent one blocks qualification instead of being
       silently filtered away.
    3. **Every required check PASSed.**

    M-G audit defect D1: this previously filtered ``checks`` to the identity-dependent
    ones and required only that those passed. Because the termination-boundary check was
    missing from that set and six other required ids were never emitted, the filter
    collapsed to ``[E1]`` — so a run in which the parent **successfully terminated the
    worker** (a hard FAIL, the exact isolation failure the matrix exists to detect) was
    still reported as QUALIFIED. Regression tests:
    ``tests/test_document_pilot_ocr_audit_fixes.py::test_d1_*``.
    """
    checks = list(checks)
    if any(c.status == STATUS_FAIL for c in checks):
        return False
    if missing_required_checks(checks):
        return False
    by_id = {c.id: c for c in checks}
    return all(by_id[item_id].status == STATUS_PASS for item_id in REQUIRED_IDENTITY_CHECKS)


def render_report(checks) -> str:
    """Human-readable qualification report, including the live SIDs observed."""
    lines = ["EKOS M-G.5 cross-account qualification report", "=" * 46]
    for check in checks:
        lines.append(f"[{check.status:>13}] {check.id}  {check.title}")
        lines.append(f"{'':16}{check.detail}")
        for key, value in check.evidence.items():
            lines.append(f"{'':16}  {key} = {value}")
    checks = list(checks)
    qualified = is_cross_account_qualified(checks)
    lines.append("-" * 46)
    failed = [c.id for c in checks if c.status == STATUS_FAIL]
    if failed:
        lines.append("FAILED checks (disproof, not merely unproven): " + ", ".join(failed))
    missing = missing_required_checks(checks)
    if missing:
        lines.append("Required §8 checks never run: " + ", ".join(missing))
    lines.append("VERDICT: cross-account isolation "
                 + ("QUALIFIED" if qualified else "NOT QUALIFIED"))
    if not qualified:
        lines.append("No cross-account isolation claim may be made on this evidence.")
    return "\n".join(lines)
