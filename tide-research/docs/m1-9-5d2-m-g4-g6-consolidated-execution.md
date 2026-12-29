# M1.9.5D.2 — Consolidated Production Qualification Execution (M-G.4 → M-G.6, M-H status)

**One continuous execution session. Code-side only; no privileged machine change.** Covers M-G.4 (model ACL/trust qualification), M-G.5 (cross-account qualification harness), M-G.6 (security review & closure, mechanical half) and the **M-H definition gap**. Verified against code at HEAD `0a471858a76619783dbe658990379681cd4337d0`.

> **No cross-account isolation is claimed or demonstrated.** Every identity-dependent property remains unproven pending provisioned accounts. The qualification harness built here is constructed so that a single-account run *cannot* report PASS on an identity-dependent check.

---

## 0. Pre-execution state and preservation

- **Branch** `feature/alen-document-pilot` · **HEAD** `0a471858a76619783dbe658990379681cd4337d0`.
- The task's reported HEAD `0a471858a76619783dbe658990379681cd4337d` is a 39-character truncation of the same commit; the real 40-character id is above. **Deviation from reported state: none** — the worktree matched exactly (25 status lines).
- **Status before:** 25 lines — 3 pre-existing modified tracked files (`tests/paddleocr_runtime_check.py`, `tests/test_document_pilot_paddleocr.py`, `tide/document_pilot/paddleocr_engine.py`) + 22 untracked (M-A…M-G.3 docs, tests, `model_staging.py`, `ocr_worker/`).
- **Preserved:** no reset, clean, stash, branch switch, commit, push, or deletion. No pre-existing untracked work was overwritten.

---

## 1. M-G.4 — Model source and staged-copy ACL qualification

**Authoritative scope:** M-G.1 §6 (policy) + §7 (M-G.4 acceptance: "the §6 policy holds under an **effective-access audit**"), M-G.0 §3.4 (B4) and §4 T5/T10.

### What existed vs. what was missing
The existing 44-test model-integrity suite already covers integrity thoroughly: tamper, source-swap-during-copy, added files, unlisted files, symlinks/junctions, writer-prevents-locking, staged-tree removal on failure. The genuine gap was that **nothing could read a security descriptor back**, so the §6 policy could not be audited at all.

### Implemented — [`model_acl.py`](../tide/document_pilot/ocr_worker/model_acl.py)
A read-only audit module (**no setter by design**; setting production ACLs stays an elevated provisioning step):
- `describe()` — owner SID, SDDL, protected flag, ACE SIDs via `GetNamedSecurityInfoW`.
- `effective_rights()` — **`GetEffectiveRightsFromAclW`**, i.e. the OS's own evaluation of the DACL for a trustee. This is the literal "effective-access audit" M-G.1 §7 requires.
- `assert_staged_private()` — owner == staging identity, DACL protected, only SYSTEM/Administrators/Owner.
- `assert_source_policy()` — worker reads+executes, **no non-admin principal may write**, broad-group grants (`WD`/`AU`/`BU`…) refused.
- `assert_source_trusted()` — absolute, local, supported filesystem, not a reparse point, **no reparse point in any ancestor**, and the canonical final path must equal the requested path (an ancestor junction cannot silently substitute the source tree).

### Enforced, not merely auditable
`staged_models()` now runs the private-ACL audit on **every** verification pass (before and after load), default **on**, converting `AclError` → `ModelStagingError`. A widened DACL or changed owner between verification and use therefore fails closed. ([`model_staging.py`](../tide/document_pilot/model_staging.py) — the one pre-existing file modified, directly within M-G.4 scope.)

### Two empirical findings that changed the design
1. **`win_fs.create_private_directory` always yields a *protected* DACL** — an SDDL supplied without `P` came back as `D:P`. An unprotected staged tree therefore cannot be produced by that path; the guard is kept (for trees created or altered another way) but its negative is exercised against a synthesised report, not a fake OS claim.
2. **`GetEffectiveRightsFromAclW` *does* expand group membership.** A tree granting a user only `FILE_GENERIC_READ|FILE_GENERIC_EXECUTE` reported `FILE_ALL_ACCESS` for that user, because the DACL also granted `Administrators` full control and the user is an admin. **This corrected an assumption I had written into the module docstring.** Consequence: *the "worker may not write" policy cannot be qualified with an administrator account.* The tests therefore use a real **non-admin** principal — `NT AUTHORITY\NETWORK SERVICE` (S-1-5-20) — as the worker stand-in, and the admin behaviour is asserted explicitly so the limitation is recorded rather than hidden.

### Evidence (real, this machine)
- Staged tree: owner = the staging identity, `protected = True`, ACEs `{SY, BA, OW}`; owner effective rights `0x001f01ff`; **a non-ACE principal's effective rights = `0x00000000`**.
- Source tree granting a non-admin read+execute: `READ` bits set, `EXECUTE` set, **`rights & WRITE_RIGHTS == 0`** — the §6 source policy genuinely exercised.
- Junction at the directory and junction in an ancestor both refused.

**Verdict: PASS WITH LIMITATIONS** — the policy is implemented, enforced and audited against real Windows ACLs on isolated test trees. Not done: the **production** model source tree (needs the elevated ACL set) and a **real second non-admin user**.

---

## 2. M-G.5 — Genuine cross-account isolation qualification

**Authoritative scope:** M-G.1 §8 (ten acceptance tests) + M-G.0 §5 Group E.

### Implemented — [`qualify_cross_account.py`](../tide/document_pilot/ocr_worker/qualify_cross_account.py)
An **executable, reproducible** qualification harness that reports per-check status with the live SIDs observed, built so it cannot lie:
- `probe_process_access()` — real `OpenProcess` probe (opens and immediately closes; never terminates) behind §8.7.
- `assert_distinct_identities()` — the **single canonical** A ≠ B ≠ W authority. `service_host.BrokerServiceConfig.validated()` was refactored to delegate to it, so there is now exactly one implementation of the rule (no parallel security mechanism).
- `CrossAccountQualifier` — runs the matrix; `render_report()` prints evidence.
- `is_cross_account_qualified()` — **the only predicate permitted to conclude isolation**; it requires *every* identity-dependent check to be `PASS`. `NOT-QUALIFIED` or `FAIL` anywhere ⇒ not qualified.

A check may report `PASS` only when evaluated against genuinely distinct live identities. Same-account runs yield `NOT-QUALIFIED` (nothing proven) or `FAIL` (something shown to be unprotected) — never `PASS`.

### Negative control (real evidence of the gap)
A real child process in the same account was probed: **`PROCESS_TERMINATE` is GRANTED**. The harness reports this as `FAIL` of §8.7 with the detail *"same-account configuration: the isolation this check exists to prove is absent by construction"*. This is recorded, not hidden — it is precisely why a distinct worker account is required.

### Actual harness output on this machine
```
[NOT-QUALIFIED] E1  Distinct identities (A != B != W)
                no live worker token SID was observed; configuration alone is not evidence
                  configured_parent_sid = S-1-5-21-<redacted-machine>-1001
                  configured_worker_sid = S-1-5-21-555-666-777-3003
                  observed_worker_sid   = None
[NOT-QUALIFIED] E5  Parent cannot terminate the worker
[         PASS] C1  Credential provider fails closed
[         PASS] C2  Launcher refuses worker==broker identity
VERDICT: cross-account isolation NOT QUALIFIED
No cross-account isolation claim may be made on this evidence.
```

**Verdict: BLOCKED for real qualification / PASS for the harness.** Genuinely distinct live Windows identities are **not available without privileged machine changes** (creating `EkosOcrWorker`, granting `SeBatchLogonRight`, storing an LSA secret, granting the broker `SeAssignPrimaryTokenPrivilege`+`SeIncreaseQuotaPrivilege`) — all explicitly out of bounds. Per instruction, distinct identities were **not simulated and called qualification**.

---

## 3. M-G.6 — Security review and closure

**Authoritative scope:** M-G.1 §7 — "M-G implementation report; update the M-E/M-F deferred notes to cite proven results; independent review signs off; **no claim exceeds proven evidence**; depends on M-G.5."

Because M-G.5 did not qualify, the two evidence-dependent closure tasks (citing proven results; sign-off) **cannot** complete. The automatable half was implemented.

### Implemented — [`security_claims.py`](../tide/document_pilot/ocr_worker/security_claims.py)
A machine-checked claims register encoding exactly the four evidence levels this programme distinguishes:

1. `IMPLEMENTED` — code exists, fails closed, nothing demonstrated.
2. `MOCK_TESTED` — injected/mocked Windows identity APIs.
3. `REAL_SINGLE_ACCOUNT` — real Windows objects, one account, no cross-account property follows.
4. `REAL_DISTINCT_ACCOUNT` — genuinely distinct live token SIDs. **Only this level may support an isolation claim.**

`assert_no_claim_exceeds_evidence()` is the closure gate: a claim flagged `requires_distinct_accounts` may not sit above `REAL_SINGLE_ACCOUNT` unless a real qualification is on record. Promoting a claim without evidence is a **test failure by construction** — the M-G.0 §10 prose rules are now mechanically enforced and cannot rot.

Current register: **20 claims, none at level 4.** `cross-account-isolation` is `IMPLEMENTED`; `parent-cannot-terminate-worker` is `IMPLEMENTED` and its evidence field records it as **actively DISPROVEN same-account**.

**Verdict: PASS WITH LIMITATIONS** (mechanical closure complete; evidence-dependent closure blocked on M-G.5).

---

## 4. M-H — status: **BLOCKED (no authoritative specification)**

I searched the entire repository (`*.md`, `*.py`, `*.txt`) for M-H scope. It appears in exactly four places, all as a bare label:

- `docs/m1-9-5d2-m-f-parent-engine-integration.md:147` — heading "Deferred (M-G / M-H)"
- `docs/m1-9-5d2-m-f-parent-engine-integration.md:152` — "**Final acceptance (M-H)**: not started."
- `tests/test_document_pilot_ocr_parent_engine.py:12` and `tide/document_pilot/ocr_worker/parent_engine.py:28` — passing references.

**There is no M-H scope, no subtask list and no acceptance criteria anywhere in the project documentation.** Per the instruction *"Do not invent requirements or claim acceptance criteria that are absent from the approved documents"*, I did not fabricate them. This is a genuine specification gap requiring human definition — one of the stated stop conditions.

Separately, the only M-H content that *can* be inferred (M-F §10: real fingerprints, real PaddleOCR in the worker, RTX 4050 vision qualification) is **doubly blocked**: it is gated behind proven isolation (M-G.5), and it is explicitly forbidden by this task's own security restrictions (no model download, no real OCR, no unreviewed fingerprint approval).

### What was done instead (approved behaviour only)
§6's integration priorities describe already-approved M-E/M-F/M-G behaviour, so integration coverage was added without inventing criteria — [`tests/test_document_pilot_ocr_integration.py`](../tests/test_document_pilot_ocr_integration.py):
- The M-G.2 token-launcher seam is reachable **through the real `Broker`** (not just `RealWorkerLauncher`), with the handle allowlist unchanged and **Job-assigned-before-resume** preserved.
- The default (no token launcher) spawn path is unchanged.
- A token-launch failure aborts session bring-up and registers nothing.

**Architectural finding recorded:** because the production service host enforces A ≠ B ≠ W, a full-stack **same-account** end-to-end run through it is **impossible by design** (asserted by test). Final acceptance therefore genuinely requires provisioned accounts; this environment cannot self-certify it. That is correct behaviour, not a defect.

---

## 5. Files created and modified

| File | Status | Milestone |
|---|---|---|
| `tide/document_pilot/ocr_worker/model_acl.py` | **created** | M-G.4 |
| `tide/document_pilot/ocr_worker/qualify_cross_account.py` | **created** | M-G.5 |
| `tide/document_pilot/ocr_worker/security_claims.py` | **created** | M-G.6 |
| `tests/test_document_pilot_ocr_model_acl.py` | **created** | M-G.4 |
| `tests/test_document_pilot_ocr_cross_account.py` | **created** | M-G.5 |
| `tests/test_document_pilot_ocr_security_claims.py` | **created** | M-G.6 |
| `tests/test_document_pilot_ocr_integration.py` | **created** | integration |
| `docs/m1-9-5d2-m-g4-g6-consolidated-execution.md` | **created** | this report |
| `tide/document_pilot/model_staging.py` | **modified** — staged-copy ACL audit wired into `verify()` (opt-out `verify_private_acl`) | M-G.4 |
| `tide/document_pilot/ocr_worker/service_host.py` | **modified** — `validated()` delegates to the canonical identity authority (removes a duplicate mechanism) | M-G.5 |

No other pre-existing file was touched.

---

## 6. Tests and regression comparison

| Suite | Result | Baseline |
|---|---|---|
| `ocr_model_acl` (new, M-G.4) | **25 passed, 1 skipped** | new |
| `ocr_cross_account` (new, M-G.5) | **21 passed, 1 skipped** | new |
| `ocr_security_claims` (new, M-G.6) | **8 passed** | new |
| `ocr_integration` (new) | **5 passed** | new |
| `ocr_token_launch` | 29 passed, 1 skipped | = M-G.2 |
| `ocr_service_host` | 14 passed, 1 skipped | = M-G.3 |
| `ocr_broker` | 27 passed, 2 skipped | = M-E |
| `ocr_parent_engine` | 27 passed, 1 skipped | = M-F |
| `ocr_transport` | 29 passed, 2 skipped | = M-C |
| `ocr_worker` / `ocr_worker_runtime` | 17/1 · 31/2 | = M-D |
| `ocr_protocol` | 66 passed | = M-B |
| `model_integrity` | 44 passed, 1 skipped | = D.1 (green **with** the new ACL audit wired in) |
| `paddleocr` | 64 passed | unchanged |
| **All document_pilot + model_integrity** | **512 passed, 13 skipped** | M-F baseline 410/9 |

**Whole repository:** `pytest tests/ --deselect tests/test_maintenance_a2.py::test_differential_reused_evidence_always_equals_fresh_b0` → **757 passed, 17 skipped, 1 deselected in 68 s (exit 0)**. Only the pre-existing compute-heavy A2 test is deselected (it dominated runtime in M-F and touches no OCR code; it is under the A2 preservation rule and was not modified). This is the first fully green whole-repo run since M-E — M-F's run could not finish under its time cap. Reconciliation against M-F's projected 656/13: 656 + 102 = **758** = 757 passed + 1 deselected; 13 + 4 = **17** skipped. ✓

**Reconciliation (document_pilot):** 410 + 102 new = **512**; 9 + 4 = **13**. Every prior suite sits exactly at its established baseline — **zero regressions**. No test was weakened, skipped or deleted to achieve this; the two integration failures found during development were investigated and fixed by correcting the *test's* premise (a fake process cannot hold an inherited pipe end), and the two M-G.4 failures were fixed by **correcting the module and its docstring** after the empirical findings in §1.

Mocked vs. real is labelled per test (`[REAL-ACL]`, `[REAL-WIN]`, `[NEGATIVE-CTL]`, `[MOCK]`, `[DEFERRED]`). 13 skips are platform/deferred, each explicit.

---

## 7. Security properties — demonstrated vs. unproven

**Genuinely demonstrated on real Windows objects (single account):**
- Staged model trees are owner-private with a protected DACL; a non-ACE principal has **effective rights 0x0**.
- A non-admin principal granted read+execute on a source tree has **no write rights** (group-aware OS evaluation).
- Source paths that are, or traverse, reparse points are refused; a path that does not resolve to itself is refused.
- Staging fails closed if a staged tree stops being private.
- Control pipe admits only the configured parent SID (OS-enforced); bounded, restart-safe service shutdown.
- Broker remains the sole worker lifecycle authority; Job assigned before resume; exact handle inheritance.

**Unproven — requires distinct live accounts (M-G.5):**
- Cross-account isolation itself (`IMPLEMENTED` only).
- Parent cannot terminate the worker — **actively disproven same-account**.
- Worker cannot reach parent resources.
- Model trees protected from a *real* second non-admin user (proven only for a synthetic no-ACE principal).
- Worker identity validated before resume against *real* SIDs (mock-tested only).

---

## 8. Remaining manual qualification — exact commands

Run **elevated**, once, on a machine where this is authorised. None of this was performed.

```powershell
# 1. Worker account (standalone box; use a gMSA instead if domain-joined)
$pw = [System.Web.Security.Membership]::GeneratePassword(32,8)
New-LocalUser  -Name EkosOcrWorker -Password (ConvertTo-SecureString $pw -AsPlainText -Force) `
               -PasswordNeverExpires -UserMayNotChangePassword
Add-LocalGroupMember -Group Users -Member EkosOcrWorker
# Grant SeBatchLogonRight; deny interactive/network/RDP  (secedit or LsaAddAccountRights)

# 2. Store the secret so the production provider can read it (replaces
#    FailClosedCredentialProvider; never put it on a command line in real use)
#    -> write an LSA secret, e.g. EKOS_OCR_WORKER_PW

# 3. Register the broker service (string is produced by the host, never executed by it)
python -c "from tide.document_pilot.ocr_worker.service_host import *; \
  print(BrokerServiceHost(BrokerServiceConfig('S-1-...A','S-1-...B','S-1-...W'),[]).scm_create_command(r'C:\ekos\broker.exe'))"
# then run the printed: sc.exe create EkosOcrBroker binPath= "..." start= auto obj= "NT SERVICE\EkosOcrBroker"

# 4. Grant the broker the two launch privileges
#    SeAssignPrimaryTokenPrivilege + SeIncreaseQuotaPrivilege   (or run as LocalSystem)

# 5. Record the real SIDs AFTER registration (NT SERVICE\* does not resolve before it)
python -c "from tide.document_pilot.ocr_worker.win32 import account_sid; \
  print(account_sid(r'NT SERVICE\EkosOcrBroker'), account_sid('EkosOcrWorker'))"

# 6. ACL the model source tree: W read+execute, no write for non-admins, protected DACL
icacls C:\ekos\models /inheritance:r /grant:r "SYSTEM:(OI)(CI)F" "Administrators:(OI)(CI)F" "EkosOcrWorker:(OI)(CI)RX"

# 7. Audit it (read-only, safe to run any time)
python -c "from tide.document_pilot.ocr_worker.model_acl import assert_source_policy; \
  print(assert_source_policy(r'C:\ekos\models', worker_sid='S-1-...W', untrusted_sids=['S-1-...A']))"

# 8. Qualify and attach the report
python -c "from tide.document_pilot.ocr_worker.qualify_cross_account import *; \
  print(render_report(CrossAccountQualifier(parent_sid='S-1-...A', broker_sid='S-1-...B', \
      worker_sid='S-1-...W', worker_pid=<live worker pid>, observed_worker_sid='<live token SID>').run()))"
```

**Expected outcomes:** step 7 passes with the worker having read+execute and **no** write; step 8 reports `E1 PASS` (three distinct live SIDs) and `E5 PASS` (`PROCESS_TERMINATE` **denied**, win32 error 5). Only then may `security_claims` levels be raised to `REAL_DISTINCT_ACCOUNT` — and `assert_no_claim_exceeds_evidence(distinct_account_qualified=True)` becomes the gate that permits it.

---

## 9. Blockers

| Id | Blocker | Impact |
|---|---|---|
| **B-SEC** | No LSA-secret-backed credential provider; worker account not provisioned | M-G.5 real qualification; real worker launch |
| **B-BROKER** | Broker launch privileges unconfirmed (virtual account vs. LocalSystem); `NT SERVICE\EkosOcrBroker` does not resolve pre-registration | M-G.3 production host; M-G.5 |
| **B-ACL** | Production model source tree ACLs not set; no real second non-admin user | M-G.4 production audit |
| **B-MH** | **M-H has no authoritative specification** | M-H cannot start |
| **B-OCR** | `APPROVED_MODELS` empty; real OCR/model work gated behind proven isolation **and** out of this task's bounds | Final acceptance |

---

## 10. Verdicts

| Milestone | Verdict |
|---|---|
| **M-G.4** | **PASS WITH LIMITATIONS** — implemented, enforced, audited on real ACLs; production tree + real second user pending |
| **M-G.5** | **PASS (harness) / BLOCKED (real qualification)** — harness + all safe tests complete; distinct identities unavailable without privileged changes |
| **M-G.6** | **PASS WITH LIMITATIONS** — mechanical closure gate complete; evidence-dependent closure blocked on M-G.5 |
| **M-H** | **BLOCKED** — no authoritative specification exists; not invented |
| **Overall** | **PASS WITH LIMITATIONS** |

**Acceptance criteria still unmet:** M-G.1 §8 tests E1/E3/E4/E5/E6/E7/E8/E10 (all identity-dependent), M-G.4's production-tree audit, M-G.6 independent sign-off, and all of M-H (undefined).

**Single most important remaining action:** provision the `EkosOcrWorker` account with an LSA-stored secret and grant the broker its two launch privileges, then run §8 steps 7–8. That one step unblocks M-G.5, which in turn unblocks M-G.6 closure and every identity-dependent claim. Defining M-H is the necessary parallel action, and requires a human decision.

**Confirmation:** no commits, pushes, resets, cleans, stashes or branch switches occurred; no service was installed or registered; no account, privilege, LSA secret, machine-wide ACL or security policy was changed; no model was downloaded and no real OCR was executed; `APPROVED_MODELS` remains empty. The service-host `sc.exe` command builder was tested but **never executed**.
