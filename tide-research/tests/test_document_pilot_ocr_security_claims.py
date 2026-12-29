"""M-G.6 tests: the security-claims register is consistent and no claim outruns evidence.

This is the mechanical half of M-G.6 ("security review & closure"): the prose rules in
M-G.0 §10 are encoded as checks so a future change cannot quietly promote a claim above
the evidence that supports it. The human half (independent sign-off) and the
"update the M-E/M-F notes to cite proven results" step both depend on M-G.5 actually
passing, which it has not.
"""
from __future__ import annotations

import sys

import pytest

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="claims register is Windows-scoped")

if sys.platform == "win32":
    from tide.document_pilot.ocr_worker import qualify_cross_account as q
    from tide.document_pilot.ocr_worker import security_claims as sc
    from tide.document_pilot.ocr_worker.security_claims import (
        CLAIMS, ClaimError, EvidenceLevel, SecurityClaim)
else:  # pragma: no cover
    sc = None


@windows_only
def test_register_is_internally_consistent():
    sc.assert_no_claim_exceeds_evidence()
    assert len({c.id for c in CLAIMS}) == len(CLAIMS)
    for item in CLAIMS:
        assert item.statement.strip() and item.evidence.strip() and item.milestone.strip()
        assert isinstance(item.level, EvidenceLevel)


@windows_only
def test_no_claim_is_distinct_account_qualified_yet():
    # Nothing in this programme has been qualified against live distinct SIDs.
    assert all(c.level < EvidenceLevel.REAL_DISTINCT_ACCOUNT for c in CLAIMS)


@windows_only
def test_cross_account_isolation_claim_is_only_implemented():
    item = sc.claim("cross-account-isolation")
    assert item.level == EvidenceLevel.IMPLEMENTED
    assert item.requires_distinct_accounts is True
    assert "NOT demonstrated" in item.evidence


@windows_only
def test_parent_cannot_terminate_worker_is_recorded_as_disproven():
    # The negative control found PROCESS_TERMINATE granted same-account; the register
    # must say so rather than imply the protection exists.
    item = sc.claim("parent-cannot-terminate-worker")
    assert item.level == EvidenceLevel.IMPLEMENTED
    assert "DISPROVEN" in item.evidence


@windows_only
def test_closure_gate_rejects_unsupported_promotion(monkeypatch):
    promoted = SecurityClaim("cross-account-isolation", "x", EvidenceLevel.REAL_DISTINCT_ACCOUNT,
                             "M-G.5", "claimed without qualification",
                             requires_distinct_accounts=True)
    monkeypatch.setattr(sc, "CLAIMS", (promoted,))
    with pytest.raises(ClaimError, match="no distinct-account qualification"):
        sc.assert_no_claim_exceeds_evidence()
    # ...and is accepted once a real qualification is on record.
    sc.assert_no_claim_exceeds_evidence(distinct_account_qualified=True)


@windows_only
def test_closure_gate_rejects_duplicate_and_evidence_free_claims(monkeypatch):
    dup = SecurityClaim("x", "s", EvidenceLevel.IMPLEMENTED, "M", "e")
    monkeypatch.setattr(sc, "CLAIMS", (dup, dup))
    with pytest.raises(ClaimError, match="duplicate"):
        sc.assert_no_claim_exceeds_evidence()
    monkeypatch.setattr(sc, "CLAIMS", (SecurityClaim("y", "s", EvidenceLevel.IMPLEMENTED, "M", "  "),))
    with pytest.raises(ClaimError, match="no evidence"):
        sc.assert_no_claim_exceeds_evidence()


@windows_only
def test_unproven_claims_match_the_qualification_harness():
    # Anything needing distinct accounts is unproven while the harness reports
    # "not qualified" for an unprovisioned machine — the two must not disagree.
    unproven = {c.id for c in sc.unproven_claims()}
    assert "cross-account-isolation" in unproven
    assert "parent-cannot-terminate-worker" in unproven
    assert q.is_cross_account_qualified([]) is False


@windows_only
def test_claims_table_reports_outstanding_work():
    table = sc.render_claims_table()
    assert "security claims register" in table
    assert "require genuine distinct-account evidence" in table
    assert "cross-account-isolation" in table
