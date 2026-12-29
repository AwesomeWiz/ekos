"""Regression tests for defects found by the independent M-G audit (D1-D7).

Each test here FAILED before the corresponding fix and encodes the security property
that was missing. They are kept separate from the milestone suites so the audit's
findings stay individually traceable to evidence.

Labels: [REAL-ACL] real Windows security descriptors on isolated temp trees;
        [MOCK] logic-level with synthesised inputs.
"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import secrets
import shutil
import sys
import tempfile

import pytest

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows-only")

if sys.platform == "win32":
    from tide.document_pilot.ocr_worker import model_acl as acl
    from tide.document_pilot.ocr_worker import qualify_cross_account as q
    from tide.document_pilot.ocr_worker import security_claims as sc
    from tide.document_pilot.ocr_worker import win_fs, win32
    from tide.document_pilot.model_staging import _PRIVATE_SDDL
else:  # pragma: no cover
    acl = q = sc = None

NON_ADMIN_WORKER = "S-1-5-20"                      # NT AUTHORITY\NETWORK SERVICE
ROGUE = "S-1-5-21-777-888-999-5555"                # in the DACL, not in untrusted_sids


@contextmanager
def _tree(sddl):
    base = Path(tempfile.gettempdir()).resolve()
    path = base / f"ekos-audit-{secrets.token_hex(12)}"
    held = win_fs.create_private_directory(path, sddl)
    try:
        yield held.path
    finally:
        held.close()
        shutil.rmtree(path, ignore_errors=True)


# ============================================================================
# D1 (CRITICAL): the qualification predicate could report QUALIFIED while the
# parent-cannot-terminate-worker check was a hard FAIL.
# ============================================================================
@windows_only
def test_d1_failed_terminate_boundary_blocks_qualification():  # [MOCK]
    checks = [q.QualificationCheck("E1", "Distinct identities", q.STATUS_PASS, "distinct"),
              q.QualificationCheck("E7", "Parent cannot terminate the worker", q.STATUS_FAIL,
                                   "PROCESS_TERMINATE GRANTED")]
    assert q.is_cross_account_qualified(checks) is False, (
        "a FAILED termination-boundary check must never be reported as qualified")


@windows_only
def test_d1_any_failed_check_blocks_qualification():  # [MOCK]
    checks = [q.QualificationCheck(i, i, q.STATUS_PASS, "") for i in q.REQUIRED_IDENTITY_CHECKS]
    assert q.is_cross_account_qualified(checks) is True
    broken = checks[:-1] + [q.QualificationCheck(sorted(q.REQUIRED_IDENTITY_CHECKS)[-1], "x",
                                                 q.STATUS_FAIL, "")]
    assert q.is_cross_account_qualified(broken) is False


@windows_only
def test_d1_missing_required_checks_block_qualification():  # [MOCK]
    # A partial matrix proves nothing about the checks that were never run.
    partial = [q.QualificationCheck("E1", "Distinct identities", q.STATUS_PASS, "")]
    assert q.is_cross_account_qualified(partial) is False


@windows_only
def test_d1_terminate_check_is_identity_dependent():  # [MOCK]
    # The termination boundary is M-G.1 §8 item 7 and is identity-dependent: it is
    # meaningless without distinct accounts, and the M-G.4-G.6 report already listed it.
    assert "E7" in q.REQUIRED_IDENTITY_CHECKS
    assert q.ACCEPTANCE_TITLES["E7"] == "Parent cannot terminate the worker"
    assert q.QualificationCheck("E7", "x", q.STATUS_PASS, "").identity_dependent is True


@windows_only
def test_d1_harness_emits_the_full_identity_matrix():  # [MOCK]
    qualifier = q.CrossAccountQualifier(parent_sid="S-1-5-21-1-1-1-1",
                                        broker_sid="S-1-5-21-1-1-1-2",
                                        worker_sid="S-1-5-21-1-1-1-3")
    ids = {c.id for c in qualifier.run()}
    assert q.REQUIRED_IDENTITY_CHECKS <= ids, "harness must report every required check"
    assert q.is_cross_account_qualified(qualifier.run()) is False


# ============================================================================
# D2 (HIGH): assert_source_policy accepted a tree where a principal present in the
# DACL (but absent from untrusted_sids) had FULL CONTROL.
# ============================================================================
@windows_only
def test_d2_unexpected_dacl_principal_with_write_is_rejected():  # [REAL-ACL]
    sddl = (f"D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)"
            f"(A;OICI;FRFX;;;{NON_ADMIN_WORKER})(A;OICI;FA;;;{ROGUE})")
    with _tree(sddl) as path:
        assert acl.effective_rights(path, ROGUE) & acl.WRITE_RIGHTS, "precondition"
        with pytest.raises(acl.AclError):
            # ROGUE deliberately NOT passed in untrusted_sids: the policy is universal.
            acl.assert_source_policy(path, worker_sid=NON_ADMIN_WORKER, untrusted_sids=[])


@windows_only
def test_d2_read_only_extra_principal_is_still_allowed():  # [REAL-ACL]
    # The policy forbids WRITE by others, not read. A read-only extra principal passes.
    sddl = (f"D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)"
            f"(A;OICI;FRFX;;;{NON_ADMIN_WORKER})(A;OICI;FR;;;{ROGUE})")
    with _tree(sddl) as path:
        acl.assert_source_policy(path, worker_sid=NON_ADMIN_WORKER, untrusted_sids=[])


@windows_only
def test_d2_explicitly_allowed_writer_is_permitted():  # [REAL-ACL]
    sddl = (f"D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)"
            f"(A;OICI;FRFX;;;{NON_ADMIN_WORKER})(A;OICI;FA;;;{ROGUE})")
    with _tree(sddl) as path:
        acl.assert_source_policy(path, worker_sid=NON_ADMIN_WORKER,
                                 allow_write_sids=[ROGUE])


# ============================================================================
# D3 (MEDIUM): a conditional ACE was silently dropped, hiding its principal.
# ============================================================================
@windows_only
def test_d3_conditional_ace_is_not_silently_dropped():  # [MOCK]
    dacl = f"P(A;OICI;FA;;;SY)(XA;OICI;FA;;;{ROGUE};(Member_of{{SID(BA)}}))"
    with pytest.raises(acl.AclError):
        acl.parse_dacl_aces(dacl)


@windows_only
def test_d3_malformed_dacl_fails_closed():  # [MOCK]
    for bad in ["P(A;OICI;FA;;;SY", "P(A;OICI;FA;;;SY))", "P(A;OICI;FA)"]:
        with pytest.raises(acl.AclError):
            acl.parse_dacl_aces(bad)


@windows_only
def test_d3_well_formed_dacl_still_parses():  # [MOCK]
    aces = acl.parse_dacl_aces("P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FRFX;;;S-1-5-20)")
    assert aces == ("SY", "BA", "S-1-5-20")


@windows_only
def test_d3_describe_rejects_unparseable_descriptor(monkeypatch):  # [MOCK]
    with _tree(_PRIVATE_SDDL) as path:
        real = acl._render_sddl

        def fake(descriptor, info):
            return f"O:BAG:BAD:P(A;;FA;;;SY)(XA;;FA;;;{ROGUE};(cond))"

        monkeypatch.setattr(acl, "_render_sddl", fake)
        with pytest.raises(acl.AclError):
            acl.describe(path)


# ============================================================================
# D4 (MEDIUM): the source policy never required a protected DACL.
# ============================================================================
@windows_only
def test_d4_source_policy_requires_protected_dacl(monkeypatch):  # [MOCK]
    report = acl.AclReport(path="x", owner_sid="S-1-5-32-544", sddl="", protected=False,
                           ace_sids=("SY", "BA", NON_ADMIN_WORKER))
    monkeypatch.setattr(acl, "describe", lambda p: report)
    monkeypatch.setattr(acl, "effective_rights",
                        lambda p, s: acl.READ_RIGHTS | acl.EXECUTE_RIGHTS)
    with pytest.raises(acl.AclError, match="protected"):
        acl.assert_source_policy("x", worker_sid=NON_ADMIN_WORKER)


# ============================================================================
# D5 (MEDIUM): E1 claimed "live token SIDs" but never observed the broker SID.
# ============================================================================
@windows_only
def test_d5_identity_check_requires_an_observed_broker_sid():  # [MOCK]
    qualifier = q.CrossAccountQualifier(
        parent_sid="S-1-5-21-1-1-1-1", broker_sid="S-1-5-21-1-1-1-2",
        worker_sid="S-1-5-21-1-1-1-3",
        observed_worker_sid="S-1-5-21-1-1-1-3", observed_parent_sid="S-1-5-21-1-1-1-1")
    check = qualifier.check_distinct_identities()
    assert check.status == q.STATUS_NOT_QUALIFIED, (
        "without a live broker SID, A != B != W is not established from live tokens")


@windows_only
def test_d5_identity_check_passes_with_all_three_observed():  # [MOCK]
    qualifier = q.CrossAccountQualifier(
        parent_sid="S-1-5-21-1-1-1-1", broker_sid="S-1-5-21-1-1-1-2",
        worker_sid="S-1-5-21-1-1-1-3",
        observed_parent_sid="S-1-5-21-1-1-1-1", observed_broker_sid="S-1-5-21-1-1-1-2",
        observed_worker_sid="S-1-5-21-1-1-1-3")
    assert qualifier.check_distinct_identities().status == q.STATUS_PASS


@windows_only
def test_d5_observed_broker_colliding_with_worker_fails():  # [MOCK]
    qualifier = q.CrossAccountQualifier(
        parent_sid="S-1-5-21-1-1-1-1", broker_sid="S-1-5-21-1-1-1-2",
        worker_sid="S-1-5-21-1-1-1-3",
        observed_parent_sid="S-1-5-21-1-1-1-1", observed_broker_sid="S-1-5-21-1-1-1-3",
        observed_worker_sid="S-1-5-21-1-1-1-3")
    assert qualifier.check_distinct_identities().status == q.STATUS_FAIL


# ============================================================================
# D6 (MEDIUM): staged FILES were never ACL-audited (confidentiality gap).
# ============================================================================
@windows_only
def test_d6_staged_files_are_audited():  # [REAL-ACL]
    from hashlib import sha256
    from tide.document_pilot.model_staging import staged_models
    base = Path(tempfile.gettempdir()).resolve()
    src = base / f"ekos-src-{secrets.token_hex(10)}"
    src.mkdir()
    payload = b"model-bytes"
    (src / "weights.bin").write_bytes(payload)
    sums = {"weights.bin": sha256(payload).hexdigest()}
    seen: list[str] = []
    original = acl.assert_staged_entry_private

    def recording(path, *, expected_owner_sid, require_protected=True, allowed_extra_sids=()):
        seen.append(str(path))
        return original(path, expected_owner_sid=expected_owner_sid,
                        require_protected=require_protected, allowed_extra_sids=allowed_extra_sids)

    try:
        import tide.document_pilot.ocr_worker.model_acl as module
        module.assert_staged_entry_private = recording
        try:
            with staged_models({"detection": (src, sums)}) as staged:
                assert staged["detection"].is_dir()
        finally:
            module.assert_staged_entry_private = original
    finally:
        shutil.rmtree(src, ignore_errors=True)
    assert any(s.endswith("weights.bin") for s in seen), "staged files must be audited too"


@windows_only
def test_d6_staged_file_audit_allows_inherited_dacl():  # [REAL-ACL]
    # Files inside a protected tree carry INHERITED (AI/ID) ACEs, not a protected DACL;
    # the file-level audit must accept that while still checking owner and principals.
    from hashlib import sha256
    from tide.document_pilot.model_staging import staged_models
    base = Path(tempfile.gettempdir()).resolve()
    src = base / f"ekos-src-{secrets.token_hex(10)}"
    src.mkdir()
    payload = b"abc"
    (src / "w.bin").write_bytes(payload)
    try:
        with staged_models({"detection": (src, {"w.bin": sha256(payload).hexdigest()})}) as staged:
            staged_file = staged["detection"] / "w.bin"
            acl.assert_staged_entry_private(staged_file, expected_owner_sid=win32.current_user_sid(),
                                            require_protected=False)
            assert acl.effective_rights(staged_file, ROGUE) == 0
    finally:
        shutil.rmtree(src, ignore_errors=True)


# ============================================================================
# D7 (LOW): a claim in the register exceeded its own recorded evidence.
# ============================================================================
@windows_only
def test_d7_scm_restart_claim_is_not_overstated():
    # The old combined "orphan-free-service-restart" claim asserted REAL_SINGLE_ACCOUNT
    # while its own evidence said SCM restart was never exercised.
    scm = sc.claim("scm-restart-orphan-free")
    assert scm.level == sc.EvidenceLevel.IMPLEMENTED
    assert "not registered" in scm.evidence or "not exercised" in scm.evidence
    proven = sc.claim("worker-dies-with-broker")
    assert proven.level == sc.EvidenceLevel.REAL_SINGLE_ACCOUNT


# ============================================================================
# D8 (hardening): two UNKNOWN identities must not compare as the SAME identity.
# ============================================================================
@windows_only
def test_d8_empty_sids_are_never_equal():  # [MOCK]
    assert win32.sids_equal("", "") is False
    assert win32.sids_equal("", "S-1-5-18") is False
    assert win32.sids_equal(None, None) is False
    assert win32.sids_equal("S-1-5-18", "s-1-5-18") is True


@windows_only
def test_d8_peer_verification_rejects_an_unset_expected_sid():  # [MOCK]
    class _Conn(win32.PipeConnection):
        def __init__(self):  # no real pipe needed: only the comparison is under test
            pass

        def peer_sid(self):
            return "S-1-5-21-1-1-1-7"

    with pytest.raises(win32.Win32Error):
        _Conn().verify_peer_sid([""])
    with pytest.raises(win32.Win32Error):
        _Conn().verify_peer_sid([])


@windows_only
def test_d7_register_still_passes_the_closure_gate():
    sc.assert_no_claim_exceeds_evidence()
    assert all(c.level < sc.EvidenceLevel.REAL_DISTINCT_ACCOUNT for c in sc.CLAIMS)
