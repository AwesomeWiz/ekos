# Review Package — Antony: Independent Security Review of M1.9.5D.2 (Document Pilot)

**Requested of:** Antony
**Prepared by:** Alen
**Status: AWAITING REVIEW — Antony has not reviewed or approved any part of this.**
**Code reviewed:** branch `feature/alen-document-pilot`, base HEAD `0a471858a76619783dbe658990379681cd4337d0`

---

## 1. Why this review is being requested

The M-G engineering audit was **self-performed**. It found eight defects, five of them
fail-open, in the layer whose job is to decide whether the architecture's security guarantees
hold — including a verdict function that would have reported cross-account isolation as
**QUALIFIED on a run that disproved it**. That result argues for an independent reviewer
rather than against one. You are being asked to look at code the author already audited, on
the assumption that a self-audit finds the defects its author can imagine.

**The single most important thing to know before reading further:** cross-account isolation is
**NOT QUALIFIED**, and M-G.1 §8 item E7 ("the parent cannot terminate the worker") is not
merely unproven — it is **actively disproven** in the only configuration that can currently be
tested. No claim in the register sits above `REAL_SINGLE_ACCOUNT`.

## 2. What to read, in order

| Order | Document | What it gives you |
| --- | --- | --- |
| 1 | `docs/m1-9-5d2-m-g-independent-audit.md` | The eight defects, each with its demonstration and security significance |
| 2 | `docs/m1-9-5d2-m-g-acceptance-evidence-matrix.md` | All 61 criteria classified, with per-row evidence genuineness (`REAL-WIN` / `REAL-ACL` / `MOCK` / `NEG-CTL`) |
| 3 | `docs/m1-9-5d2-m-g0-cross-account-readiness.md`, `...-m-g1-production-identity-decision.md` | The approved architecture and the §8 acceptance matrix |
| 4 | `docs/m1-9-5d2-h1-qualification-runbook.md` | The NO-GO determination and the provisioning plan you would be approving |
| 5 | `docs/m1-9-5d2-final-handover.md` | Status, blockers, and what changed in this session |

## 3. The security boundaries, and where each is actually proven

| Boundary | Mechanism | Proven to what level |
| --- | --- | --- |
| Parent cannot control the worker | Distinct account + `OpenProcess` denial | **DISPROVEN same-account** (negative control) |
| Broker is the sole lifecycle authority | Job Object owned by the broker; `assert_distinct_identities` is the one identity rule | REAL single-account |
| Worker identity verified before execution | Child **process-token** SID checked **before resume** | Real binding; mocked identity |
| Exact handle inheritance (3 handles) | `PROC_THREAD_ATTRIBUTE_HANDLE_LIST` + `bInheritHandles=TRUE` | **REAL** — a handle list with `bInheritHandles=FALSE` fails with ERROR 87 |
| Control-pipe peer authentication | `GetNamedPipeClientProcessId` → peer **process token** SID | Mechanism real; refusal of a *different* account unproven |
| Control-pipe DACL | Configured parent SID + SYSTEM only; broker holds **no ACE on its own pipe** | REAL |
| Bounded shutdown without widening the DACL | `CancelSynchronousIo` aborts a pending `ConnectNamedPipe` (ERROR 995) | REAL |
| Credentials never exposed | `create_unicode_buffer` + `memset` wipe; reuse blocked; absent from argv/env/IPC/logs/exceptions | REAL mechanism, mocked credential |
| Model source trust | No reparse point in any ancestor; canonical path == requested path | REAL |
| Model ACL policy | OS-evaluated `GetEffectiveRightsFromAclW`, universal over DACL trustees | REAL on temp trees, non-admin stand-in |
| Staged-copy privacy | Owner + protected DACL + principal set, **directories and files** | REAL on temp trees |
| No claim exceeds evidence | `security_claims.assert_no_claim_exceeds_evidence()` | Machine-checked |

## 4. The eight corrected defects — please re-derive these independently

| ID | Severity | Defect | Regression test |
| --- | --- | --- | --- |
| D1 | **CRITICAL** | Verdict could read QUALIFIED while the parent had **successfully terminated the worker**; the required-check filter collapsed to a single check | `test_d1_*` (5) |
| D1b | — | Check ids had drifted from §8 (`E5` used for item 7) | `test_d1_terminate_check_is_identity_dependent` |
| D2 | HIGH | Source policy accepted a tree where an **unenumerated principal held FULL CONTROL** | `test_d2_*` (3) |
| D3 | MEDIUM | A conditional ACE **silently dropped its principal** from the audit | `test_d3_*` (4) |
| D4 | MEDIUM | Source policy never enforced the required **protected DACL** | `test_d4_*` |
| D5 | MEDIUM | E1 claimed "live token SIDs" while **never observing the broker's** | `test_d5_*` (3) |
| D6 | MEDIUM | Staged **files** were never ACL-audited | `test_d6_*` (2) |
| D7 | LOW | A claim **exceeded its own recorded evidence** | `test_d7_*` (2) |
| D8 | HARDENING | `sids_equal("", "")` was `True` — two *unknown* identities compared as the *same* | `test_d8_*` (2) |

All in `tests/test_document_pilot_ocr_audit_fixes.py` (22 tests). Each was written to **fail
before** its fix.

### Plus one found after the audit, in the shutdown path — please review this closely

| ID | Severity | Defect | Regression test |
| --- | --- | --- | --- |
| **D10** | **HIGH (stability, security-adjacent)** | `BrokerServiceHost.request_stop()` issued `CancelSynchronousIo` on a **stale accept-thread id**. Windows recycles thread ids, so `OpenThread(tid)` could succeed against an unrelated live thread in the same process and cancel **that** thread's synchronous I/O — aborting the interpreter (`STATUS_STACK_BUFFER_OVERRUN`) in ~1 run in 6 | `test_rapid_start_stop_cycles_do_not_cancel_io_on_a_recycled_thread_id` |

This matters to you for two reasons beyond the crash. First, the bounded-shutdown design
deliberately uses `CancelSynchronousIo` **instead of widening the control-pipe DACL** — so the
correctness of this cancellation is load-bearing for a security decision you are being asked
to approve. Second, aborting an arbitrary thread's I/O inside the broker process is an
availability concern in its own right.

**Fix:** each accept and connection thread now opens a handle to *itself* at start, pinning
its id against reuse while held; cancellation goes through that handle, closed after the join.
Measured 0 crashes in 15 consecutive runs (previously ~1 in 6).

**Please confirm:** is handle-pinning the right mitigation, or would you prefer the host avoid
cross-thread I/O cancellation altogether (e.g. an overlapped/alertable accept)? The latter is
a larger change I did not attempt.

## 5. One finding I deliberately did not act on — please second-guess it

**O1: PID-reuse TOCTOU in peer-SID resolution.** `PipeConnection.peer_sid()` calls
`GetNamedPipeClientProcessId` and then opens that PID to read its token. Between the two, the
client could exit and Windows could reuse the PID.

**My reasoning for no change:** to *pass* the check, the reused PID would have to belong to a
process already running as the **allowed** SID — an attacker who can achieve that already
holds the authorized identity. Every other outcome is a false rejection, which is fail-closed.

**What I want from you:** confirm or refute that reasoning. If there is a path where the reuse
yields a *passing* check for an unauthorized principal, this becomes a real defect and the
mitigation is probably `ImpersonateNamedPipeClient` with an explicit SQOS, with the
impersonation-level trade-off documented.

## 6. Where mocks could be hiding something — the areas I trust least

Judged by my own evidence labels, these are where a reviewer's time is best spent:

1. **E3/E4 (pipe refusal) are MOCK-TESTED ONLY.** The DACL is built correctly and
   `verify_peer_sid` reads the right thing, but **no second account has ever been refused**.
   The `test_control_pipe_dacl_refuses_non_parent_account` test *skips* when running as SYSTEM.
   If the DACL or peer check were subtly wrong, today's tests would not notice.
2. **E1 is MOCK-TESTED ONLY.** All identity tests synthesise SIDs. They prove the predicate,
   never isolation.
3. **The `[MOCK]`/`[REAL-*]` labels are my own.** If you disagree with a label, the matrix row
   is wrong and should be corrected — the labels are load-bearing for every claim.
4. **`security_claims` compares a level against a *declared* level, not against prose.** D7
   shows that a claim can contradict its own evidence string and still pass the gate.

## 7. Questions requiring your explicit security approval

1. **Is the architecture sound enough to proceed to H1 provisioning?** (The runbook is written
   but NO-GO; nothing has been provisioned.)
2. **Do you approve the H1 provisioning plan** in `m1-9-5d2-h1-qualification-runbook.md` §2 —
   specifically the virtual service account for B, the non-admin local account for W, the
   LSA-secret credential store (M-G.1 blocker B-SEC), and the two launch privileges for B
   (B-BROKER)? Or do you require the LocalSystem fallback instead?
3. **Is O1 (§5) acceptable as analysed, or does it need fixing?**
4. **Is `CreateProcessAsUserW` the right choice** given it requires
   `SeAssignPrimaryTokenPrivilege`, versus the rejected `CreateProcessWithTokenW` (which breaks
   exact handle inheritance via seclogon)?
5. **Is the deliberate decision to leave `JOB_OBJECT_LIMIT_ACTIVE_PROCESS` disabled correct?**
   PaddleX's process count is unqualified and a worker subtree already exceeds one process
   because Windows attaches `conhost.exe`.
6. **What evidence would you require before E7 may be claimed?** My position: nothing short of
   a real distinct-account `OpenProcess(PROCESS_TERMINATE)` returning ERROR_ACCESS_DENIED.
7. **Do you accept the four-level evidence vocabulary** (IMPLEMENTED → MOCK_TESTED →
   REAL_SINGLE_ACCOUNT → REAL_DISTINCT_ACCOUNT) as the standard for every future claim?

## 8. Proposed M-H criteria needing your security approval

From `m1-9-5d2-m-h-proposed-specification.md`, all **PROPOSED — REQUIRES ABHI APPROVAL**:

- **H1** distinct-identity provisioning and cross-account qualification — *security-critical*
- **H3** approved model fingerprint and production ACL qualification — *you may want to own the
  fingerprint approval gate; it should not be automated*
- **H7** independent security review and sign-off — *this item is about you*

## 9. How to reproduce everything

```bash
cd tide-research
PYTHONPATH="$(pwd)" python -m pytest tests/test_document_pilot_ocr_audit_fixes.py -q   # the 8 defects
PYTHONPATH="$(pwd)" python -m pytest $(ls tests/test_document_pilot*.py) -q            # full pilot suite
python -m tide.document_pilot.ocr_worker.acceptance_evidence                           # evidence bundle
```

The evidence collector is read-only: it creates no account, registers no service, grants no
privilege and executes no `sc.exe` command (asserted over the parsed AST).

**Nothing in this package should be read as claiming your approval.** Every item above is
awaiting your independent judgement.
