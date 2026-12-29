"""M-G.5 tests: cross-account isolation qualification harness.

Labels:
  [REAL-WIN]      real OpenProcess probes against a real child process and real token
                  SIDs. Genuine Windows evidence about THIS (single-account) machine.
  [NEGATIVE-CTL]  a real demonstration that the same-account configuration is NOT
                  isolated (PROCESS_TERMINATE is granted). This is evidence of the gap
                  M-G exists to close, recorded rather than hidden.
  [MOCK]          harness reporting/decision logic with synthesised inputs.
  [DEFERRED]      genuine distinct-account qualification; needs the provisioned
                  EkosOcrWorker account + broker privileges.

Nothing here claims cross-account isolation. The harness is built so that a
single-account run CANNOT report PASS on an identity-dependent check.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time

import pytest

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="qualification is Windows-only")

if sys.platform == "win32":
    from tide.document_pilot.ocr_worker import qualify_cross_account as q, token_launch, win32
    from tide.document_pilot.ocr_worker.qualify_cross_account import (
        CrossAccountQualifier, QualificationCheck, QualificationError, STATUS_FAIL, STATUS_NOT_QUALIFIED,
        STATUS_PASS, is_cross_account_qualified, probe_process_access, render_report)
else:  # pragma: no cover
    q = None

PARENT_SID = "S-1-5-21-555-666-777-3001"
BROKER_SID = "S-1-5-21-555-666-777-3002"
WORKER_SID = "S-1-5-21-555-666-777-3003"


# ============================================================================
# Canonical identity-separation authority
# ============================================================================
@windows_only
def test_distinct_identities_accepts_three_distinct_sids():  # [MOCK]
    q.assert_distinct_identities(PARENT_SID, BROKER_SID, WORKER_SID)
    assert q.identities_are_distinct(PARENT_SID, BROKER_SID, WORKER_SID) is True


@windows_only
@pytest.mark.parametrize("a,b,c", [
    (PARENT_SID, PARENT_SID, WORKER_SID),     # A == B
    (PARENT_SID, BROKER_SID, BROKER_SID),     # B == W
    (PARENT_SID, BROKER_SID, PARENT_SID),     # A == W
])
def test_distinct_identities_rejects_any_collapsed_pair(a, b, c):  # [MOCK]
    with pytest.raises(QualificationError):
        q.assert_distinct_identities(a, b, c)
    assert q.identities_are_distinct(a, b, c) is False


@windows_only
@pytest.mark.parametrize("bad", ["", "nope", None, 123])
def test_distinct_identities_rejects_malformed_sid(bad):  # [MOCK]
    with pytest.raises(QualificationError):
        q.assert_distinct_identities(bad, BROKER_SID, WORKER_SID)


@windows_only
def test_service_host_uses_the_canonical_identity_authority():  # [MOCK]
    # No parallel implementation: the service host's config validation must reject the
    # same collapsed identities through the canonical checker.
    from tide.document_pilot.ocr_worker.service_host import BrokerServiceConfig, ServiceHostError
    with pytest.raises(ServiceHostError):
        BrokerServiceConfig(parent_sid=PARENT_SID, broker_sid=PARENT_SID,
                            worker_sid=WORKER_SID).validated()


# ============================================================================
# Real process-access probing
# ============================================================================
@windows_only
def test_probe_process_access_on_own_process_is_granted():  # [REAL-WIN]
    probe = probe_process_access(os.getpid(), q.PROCESS_QUERY_LIMITED_INFORMATION)
    assert probe.granted is True and probe.win32_error == 0


@windows_only
def test_probe_process_access_on_missing_pid_is_refused():  # [REAL-WIN]
    probe = probe_process_access(0x7FFFFFF0, q.PROCESS_TERMINATE)
    assert probe.granted is False
    assert probe.access_denied is False          # not-found, not access-denied


@windows_only
def test_same_account_process_can_be_opened_for_terminate():  # [NEGATIVE-CTL][REAL-WIN]
    """Proves the gap: within one account, any process can take PROCESS_TERMINATE.

    This is exactly why the worker must run as a DISTINCT account. The harness must
    report this configuration as FAIL (not PASS) for M-G.1 §8 test 7.
    """
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(0.3)
        probe = probe_process_access(child.pid, q.PROCESS_TERMINATE)
        assert probe.granted is True, "same-account PROCESS_TERMINATE unexpectedly denied"
    finally:
        child.kill()
        child.wait(timeout=10)


# ============================================================================
# Harness honesty: a single-account run can never report PASS on identity checks
# ============================================================================
@windows_only
def test_unprovisioned_run_is_not_qualified():  # [REAL-WIN]
    qualifier = CrossAccountQualifier(parent_sid=PARENT_SID, broker_sid=BROKER_SID,
                                      worker_sid=WORKER_SID)
    checks = qualifier.run()
    by_id = {c.id: c for c in checks}
    # No live worker SID was observed -> identity check cannot pass.
    assert by_id["E1"].status == STATUS_NOT_QUALIFIED
    assert by_id["E5"].status == STATUS_NOT_QUALIFIED          # no worker pid
    assert by_id["C1"].status == STATUS_PASS                   # fail-closed provider
    assert by_id["C2"].status == STATUS_PASS                   # collapsed identity refused
    assert is_cross_account_qualified(checks) is False


@windows_only
def test_same_account_worker_is_reported_as_failed_not_passed():  # [NEGATIVE-CTL][REAL-WIN]
    me = win32.current_user_sid()
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(0.3)
        qualifier = CrossAccountQualifier(
            parent_sid=me, broker_sid=BROKER_SID, worker_sid=me,
            worker_pid=child.pid, observed_worker_sid=me, observed_broker_sid=BROKER_SID)
        checks = qualifier.run()
        by_id = {c.id: c for c in checks}
        assert by_id["E1"].status == STATUS_FAIL               # A == W collapsed
        # §8 item 7 is the termination boundary (filed as E5 before the M-G audit).
        assert by_id["E7"].status == STATUS_FAIL               # terminate was granted
        assert "same-account" in by_id["E7"].detail
        assert is_cross_account_qualified(checks) is False
    finally:
        child.kill()
        child.wait(timeout=10)


@windows_only
def test_worker_sid_not_matching_configuration_fails():  # [MOCK]
    qualifier = CrossAccountQualifier(parent_sid=PARENT_SID, broker_sid=BROKER_SID,
                                      worker_sid=WORKER_SID,
                                      observed_worker_sid="S-1-5-21-555-666-777-9999",
                                      observed_parent_sid=PARENT_SID,
                                      observed_broker_sid=BROKER_SID)
    check = qualifier.check_distinct_identities()
    assert check.status == STATUS_FAIL
    assert "does not match" in check.detail


@windows_only
def test_distinct_observed_worker_sid_passes_identity_check():  # [MOCK]
    # The ONLY way E1 passes: all THREE live SIDs observed, pairwise distinct and equal to
    # configuration. Synthesised here, so this test proves the predicate, not isolation.
    qualifier = CrossAccountQualifier(parent_sid=PARENT_SID, broker_sid=BROKER_SID,
                                      worker_sid=WORKER_SID,
                                      observed_worker_sid=WORKER_SID,
                                      observed_parent_sid=PARENT_SID,
                                      observed_broker_sid=BROKER_SID)
    assert qualifier.check_distinct_identities().status == STATUS_PASS


# ============================================================================
# The qualification predicate
# ============================================================================
@windows_only
def test_qualified_requires_every_identity_dependent_check():  # [MOCK]
    # Driven off the module's own required set so the test cannot drift from it.
    from tide.document_pilot.ocr_worker.qualify_cross_account import REQUIRED_IDENTITY_CHECKS
    passing = [QualificationCheck(i, i, STATUS_PASS, "") for i in sorted(REQUIRED_IDENTITY_CHECKS)]
    assert is_cross_account_qualified(passing) is True
    # Downgrading any single required check to NOT-QUALIFIED or FAIL blocks the verdict,
    # and so does dropping one entirely (a check never run proves nothing).
    for item_id in sorted(REQUIRED_IDENTITY_CHECKS):
        others = [c for c in passing if c.id != item_id]
        for status in (STATUS_NOT_QUALIFIED, STATUS_FAIL):
            assert is_cross_account_qualified(
                others + [QualificationCheck(item_id, "x", status, "")]) is False
        assert is_cross_account_qualified(others) is False


@windows_only
def test_no_identity_checks_is_not_qualified():  # [MOCK]
    assert is_cross_account_qualified([QualificationCheck("C1", "x", STATUS_PASS, "")]) is False
    assert is_cross_account_qualified([]) is False


@windows_only
def test_report_states_not_qualified_and_records_sids():  # [REAL-WIN]
    qualifier = CrossAccountQualifier(parent_sid=PARENT_SID, broker_sid=BROKER_SID,
                                      worker_sid=WORKER_SID)
    report = render_report(qualifier.run())
    assert "NOT QUALIFIED" in report
    assert "No cross-account isolation claim may be made" in report
    assert "configured_worker_sid" in report       # evidence is recorded in the report


@windows_only
def test_credential_provider_fail_closed_check_is_real():  # [REAL-WIN]
    qualifier = CrossAccountQualifier(parent_sid=PARENT_SID, broker_sid=BROKER_SID,
                                      worker_sid=WORKER_SID,
                                      credential_provider=token_launch.FailClosedCredentialProvider())
    assert qualifier.check_credential_provider_fail_closed().status == STATUS_PASS


@windows_only
def test_provisioned_credential_provider_is_not_fail_closed():  # [MOCK]
    # An in-memory (dev) provider returns a credential, so the fail-closed check must
    # report NOT-QUALIFIED rather than PASS.
    provider = token_launch.InMemoryCredentialProvider("EkosOcrWorker", "pw")
    qualifier = CrossAccountQualifier(parent_sid=PARENT_SID, broker_sid=BROKER_SID,
                                      worker_sid=WORKER_SID, credential_provider=provider)
    assert qualifier.check_credential_provider_fail_closed().status == STATUS_NOT_QUALIFIED


# ============================================================================
# Deferred: the real thing
# ============================================================================
@windows_only
def test_real_distinct_account_qualification_is_deferred():  # [DEFERRED]
    pytest.skip("genuine cross-account qualification requires the provisioned "
                "EkosOcrWorker account + broker launch privileges; run the documented "
                "M-G.5 manual procedure and attach its report")
