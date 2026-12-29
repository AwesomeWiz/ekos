"""M-G.6: machine-checked security-claims register ("no claim exceeds proven evidence").

M-G.1 §7 defines M-G.6 as *security review and closure*, whose acceptance is "no claim
exceeds proven evidence". M-G.0 §10 lists the claims that must NOT be made until
proven. Those are prose rules; this module makes them **mechanically checkable** so the
distinction cannot silently rot as the system changes.

Every security claim carries an :class:`EvidenceLevel`, using exactly the four levels
the programme distinguishes:

1. ``IMPLEMENTED`` — code exists and fails closed; nothing was demonstrated.
2. ``MOCK_TESTED`` — exercised with injected/mocked Windows identity APIs.
3. ``REAL_SINGLE_ACCOUNT`` — demonstrated against real Windows objects, but within one
   account, so no cross-account property follows.
4. ``REAL_DISTINCT_ACCOUNT`` — demonstrated with genuinely distinct live token SIDs.
   **Only this level may support a cross-account isolation claim.**

:func:`assert_no_claim_exceeds_evidence` is the closure gate: a claim flagged
``requires_distinct_accounts`` may not sit above ``REAL_SINGLE_ACCOUNT`` unless a real
distinct-account qualification is on record. Raising the level without the evidence is
a test failure, by construction.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum


class EvidenceLevel(IntEnum):
    IMPLEMENTED = 1
    MOCK_TESTED = 2
    REAL_SINGLE_ACCOUNT = 3
    REAL_DISTINCT_ACCOUNT = 4


class ClaimError(AssertionError):
    """A security claim is recorded above the evidence that supports it."""


@dataclass(frozen=True)
class SecurityClaim:
    id: str
    statement: str
    level: EvidenceLevel
    milestone: str
    evidence: str
    #: True when the claim is *about* a boundary between two Windows accounts and can
    #: therefore never be concluded from a single-account run.
    requires_distinct_accounts: bool = False


#: The authoritative register. Raising a level requires attaching real evidence; the
#: closure test enforces the distinct-account rule.
CLAIMS: tuple[SecurityClaim, ...] = (
    SecurityClaim(
        "broker-sole-lifecycle-authority",
        "The broker is the only component that creates, supervises and terminates workers.",
        EvidenceLevel.REAL_SINGLE_ACCOUNT, "M-E",
        "Real Job Object + real child: kill-on-job-close and TerminateJobObject kill the worker."),
    SecurityClaim(
        "exact-handle-inheritance",
        "A worker inherits exactly the three intended handles and no others.",
        EvidenceLevel.REAL_SINGLE_ACCOUNT, "M-E",
        "Real child enumerates handles; an inheritable sentinel is provably excluded."),
    SecurityClaim(
        "job-assigned-before-resume",
        "A worker is assigned to its Job Object before any of its code runs.",
        EvidenceLevel.REAL_SINGLE_ACCOUNT, "M-E/M-G.2",
        "Suspended creation then assign then resume; ordering asserted in tests."),
    SecurityClaim(
        "worker-identity-validated-before-resume",
        "The worker's actual process-token SID is validated before the worker is resumed.",
        EvidenceLevel.MOCK_TESTED, "M-G.2",
        "Injected token/SID APIs; mismatch terminates the suspended child. Real SIDs pending.",
        requires_distinct_accounts=True),
    SecurityClaim(
        "token-launch-no-same-account-fallback",
        "A configured token launch never falls back to CreateProcessW / the broker account.",
        EvidenceLevel.MOCK_TESTED, "M-G.2",
        "Every failure path raises without spawning; spawn is never called with token=None."),
    SecurityClaim(
        "credential-never-exposed",
        "Worker credentials never reach argv, environment, IPC payloads, logs or exceptions.",
        EvidenceLevel.MOCK_TESTED, "M-G.2",
        "Secret absent from recorded spawn args/env and from error text; buffer zeroed."),
    SecurityClaim(
        "credential-provider-fails-closed",
        "Without a provisioned credential the system refuses to launch a worker.",
        EvidenceLevel.REAL_SINGLE_ACCOUNT, "M-G.2/M-G.5",
        "FailClosedCredentialProvider.acquire() refuses; real LogonUserW with bad creds fails."),
    SecurityClaim(
        "control-pipe-restricted-to-parent",
        "Only the configured parent identity may connect to the control pipe.",
        EvidenceLevel.REAL_SINGLE_ACCOUNT, "M-G.3",
        "Real pipe whose DACL grants another SID: this account's connect is refused by the OS.",
        requires_distinct_accounts=True),
    SecurityClaim(
        "control-pipe-peer-sid-authentication",
        "The parent is authenticated by its peer process-token SID, not by payload data.",
        EvidenceLevel.REAL_SINGLE_ACCOUNT, "M-C/M-G.3",
        "verify_peer_sid reads the peer process token; real pipe round trip.",
        requires_distinct_accounts=True),
    SecurityClaim(
        "service-host-bounded-shutdown",
        "The service host stops promptly and leaves no blocked thread or claimed pipe name.",
        EvidenceLevel.REAL_SINGLE_ACCOUNT, "M-G.3",
        "Real CancelSynchronousIo unblocks a pending accept and an idle reader; threads joined."),
    SecurityClaim(
        "staged-copy-private",
        "Staged model copies are owned by the staging identity with a protected owner/SYSTEM/Admins DACL.",
        EvidenceLevel.REAL_SINGLE_ACCOUNT, "M-G.4",
        "Real security descriptor audited; a non-ACE principal gets effective rights 0x0."),
    SecurityClaim(
        "model-source-read-only-to-worker",
        "The worker may read+execute the model source but may not write it.",
        EvidenceLevel.REAL_SINGLE_ACCOUNT, "M-G.4",
        "Real DACL + group-aware GetEffectiveRightsFromAclW on a non-admin principal: no write bits.",
        requires_distinct_accounts=True),
    SecurityClaim(
        "model-source-integrity",
        "Only manifest-listed files with matching SHA-256 are staged and loaded.",
        EvidenceLevel.REAL_SINGLE_ACCOUNT, "M-A/D.1",
        "Real staging: tamper, swap-during-copy, added-file and reparse cases all fail closed."),
    SecurityClaim(
        "staging-fails-closed-on-acl-change",
        "Staging aborts if a staged tree is not private to the staging identity.",
        EvidenceLevel.REAL_SINGLE_ACCOUNT, "M-G.4",
        "Audit runs on every verification pass; injected non-private result raises ModelStagingError."),
    # --- the claims that are NOT demonstrated -----------------------------
    SecurityClaim(
        "cross-account-isolation",
        "The OCR worker runs under a Windows account distinct from the broker and parent.",
        EvidenceLevel.IMPLEMENTED, "M-G.2",
        "Launch path implemented (LogonUserW(BATCH) -> CreateProcessAsUserW). NOT demonstrated: "
        "no provisioned worker account, so no live distinct SIDs exist.",
        requires_distinct_accounts=True),
    SecurityClaim(
        "parent-cannot-terminate-worker",
        "The parent cannot obtain PROCESS_TERMINATE on the worker process.",
        EvidenceLevel.IMPLEMENTED, "M-G.5",
        "ACTIVELY DISPROVEN in the current same-account configuration: a real probe shows "
        "PROCESS_TERMINATE is granted. Requires a distinct worker account.",
        requires_distinct_accounts=True),
    SecurityClaim(
        "worker-cannot-reach-parent-resources",
        "A compromised worker cannot open parent-owned files, handles or pipes.",
        EvidenceLevel.IMPLEMENTED, "M-G.5",
        "Handle confinement is proven; identity-based denial is not, within one account.",
        requires_distinct_accounts=True),
    SecurityClaim(
        "model-tree-protected-from-other-users",
        "Other local non-admin users cannot read or modify model source or staged copies.",
        EvidenceLevel.MOCK_TESTED, "M-G.4",
        "Proven for a synthetic principal with no ACE (effective rights 0x0); a real second "
        "non-admin user account has not been tested.",
        requires_distinct_accounts=True),
    # M-G audit defect D7: these were ONE claim ("a broker crash or SCM restart leaves no
    # orphaned worker") recorded at REAL_SINGLE_ACCOUNT while its own evidence string said
    # the SCM restart had never been exercised — a claim exceeding its evidence inside the
    # module built to prevent exactly that. Split so each half carries its real level.
    SecurityClaim(
        "worker-dies-with-broker",
        "A broker crash leaves no orphaned worker process: the worker dies with the Job Object.",
        EvidenceLevel.REAL_SINGLE_ACCOUNT, "M-E",
        "Real kill-on-job-close test with a real child process "
        "(tests/test_document_pilot_ocr_broker.py)."),
    SecurityClaim(
        "scm-restart-orphan-free",
        "An SCM-driven service restart leaves zero orphaned worker processes.",
        EvidenceLevel.IMPLEMENTED, "M-G.3",
        "Bounded stop path implemented and unit-tested, but SCM-driven restart is NOT "
        "exercised: the service is deliberately not registered. M-G.1 §8 item 9 is open."),
)


def claim(claim_id: str) -> SecurityClaim:
    for item in CLAIMS:
        if item.id == claim_id:
            return item
    raise KeyError(claim_id)


def assert_no_claim_exceeds_evidence(*, distinct_account_qualified: bool = False) -> None:
    """Closure gate for M-G.6.

    Unless a genuine distinct-account qualification is on record, no claim that is
    *about* an inter-account boundary may be recorded above ``REAL_SINGLE_ACCOUNT``.
    """
    seen: set[str] = set()
    for item in CLAIMS:
        if item.id in seen:
            raise ClaimError(f"duplicate claim id: {item.id}")
        seen.add(item.id)
        if not item.evidence.strip():
            raise ClaimError(f"claim {item.id} records no evidence")
        if (item.requires_distinct_accounts
                and item.level >= EvidenceLevel.REAL_DISTINCT_ACCOUNT
                and not distinct_account_qualified):
            raise ClaimError(
                f"claim {item.id} is recorded as distinct-account qualified, but no "
                "distinct-account qualification is on record")


def unproven_claims() -> tuple[SecurityClaim, ...]:
    """Claims that still need genuine distinct-account evidence."""
    return tuple(c for c in CLAIMS
                 if c.requires_distinct_accounts and c.level < EvidenceLevel.REAL_DISTINCT_ACCOUNT)


def render_claims_table() -> str:
    width = max(len(c.id) for c in CLAIMS)
    lines = ["EKOS Document Pilot — security claims register", "=" * 46]
    for item in CLAIMS:
        flag = " [needs distinct accounts]" if item.requires_distinct_accounts else ""
        lines.append(f"{item.id:<{width}}  {item.level.name:<20} {item.milestone}{flag}")
    lines.append("-" * 46)
    lines.append(f"{len(unproven_claims())} claim(s) still require genuine distinct-account evidence.")
    return "\n".join(lines)
