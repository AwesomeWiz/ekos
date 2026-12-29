# EKOS M1.9.5D.2 — Consolidated Final Execution Report (Engineering Audit + M-H Preparation)

**Session type:** one continuous session. Independent audit of M-G.0 → M-G.6, defect
remediation, acceptance classification, and M-H acceptance preparation. **Code-side only;
no privileged machine change of any kind.**

**Verified against** HEAD `0a471858a76619783dbe658990379681cd4337d0`, branch
`feature/alen-document-pilot`, worktree `C:\Users\alena\EKOS-worktrees\pilot`.

---

## 1. What was done

An independent audit of the *implemented code* rather than the milestone reports, driven by
one question per security property: *what would have to be true for this check to pass while
the property is false?* Eight such cases were found and **all eight were fixed**, each with a
focused regression test written to fail first. The remaining work — acceptance
classification, the M-H proposal, and scope-independent M-H machinery — was then completed.

**Four deliverables, all under `tide-research/docs/`:**

| Deliverable | File |
| --- | --- |
| Independent M-G audit report | `m1-9-5d2-m-g-independent-audit.md` |
| M-G acceptance evidence matrix | `m1-9-5d2-m-g-acceptance-evidence-matrix.md` |
| Proposed M-H specification (awaiting Abhi) | `m1-9-5d2-m-h-proposed-specification.md` |
| This consolidated report | `m1-9-5d2-final-engineering-audit-execution.md` |

## 2. Defects found and fixed

| ID | Severity | Component | Defect | Fail-open? |
| --- | --- | --- | --- | --- |
| **D1** | **CRITICAL** | `qualify_cross_account.py` | Verdict could read **QUALIFIED while the parent had successfully terminated the worker** | **Yes** |
| D1b | — | `qualify_cross_account.py` | Check ids had drifted from M-G.1 §8 (`E5` used for §8 item 7) | — |
| **D2** | **HIGH** | `model_acl.py` | Source policy accepted a tree where an **unenumerated principal held FULL CONTROL** | **Yes** |
| **D3** | MEDIUM | `model_acl.py` | Conditional ACEs **silently dropped their principal** from the audit | **Yes** |
| **D4** | MEDIUM | `model_acl.py` | Source policy never enforced the required **protected DACL** | Partially |
| **D5** | MEDIUM | `qualify_cross_account.py` | E1 claimed "live token SIDs" while **never observing the broker's** | **Yes** |
| **D6** | MEDIUM | `model_staging.py` | Staged **files** were never ACL-audited | **Yes** |
| **D7** | LOW | `security_claims.py` | A claim **exceeded its own recorded evidence** | — |
| **D8** | HARDENING | `win32.py` | `sids_equal("", "")` was `True` — two *unknown* identities compared as the *same* | Latent |
| O1 | OBSERVATION | `win32.py` | PID-reuse TOCTOU in peer-SID resolution — **analysed, no action: fail-closed** | No |

**The headline finding is D1.** Three facts combined: the termination-boundary check was
absent from `_IDENTITY_DEPENDENT`; six other required ids were never emitted at all; and the
predicate filtered to that set and required only that the survivors passed. The filter
therefore collapsed to a single check, and this returned `True`:

```python
[QualificationCheck('E1', ..., STATUS_PASS,  'distinct'),
 QualificationCheck('E5', 'Parent cannot terminate the worker', STATUS_FAIL,
                    'PROCESS_TERMINATE GRANTED')]
```

The harness would have declared cross-account isolation **QUALIFIED** on a run that
**disproved it in the same run** — and `security_claims` would then have accepted promotion
of every claim to `REAL_DISTINCT_ACCOUNT` on that verdict.

**The pattern matters more than any single defect.** The architecture's hard parts — exact
handle inheritance, token-launch ordering, credential hygiene, single lifecycle authority,
bounded shutdown without DACL widening — were all correct and held under attack. Five of
eight defects were in the **verification and reporting layer**: the code whose only job is to
decide whether the guarantees hold. The architecture was not the weak point; the evidence
machinery was.

## 3. Fixes applied (smallest safe correction each)

- **D1:** `is_cross_account_qualified` now requires three independent conditions — no FAIL
  anywhere, every required check **present**, every required check PASS. `run()` emits the
  **complete** §8 matrix with an explicit NOT-QUALIFIED entry and reason for each item that
  needs a provisioned deployment, so a matrix can no longer look complete while proving
  nothing.
- **D1b:** `ACCEPTANCE_ITEMS` holds all ten §8 items verbatim with id == item number;
  `REQUIRED_IDENTITY_CHECKS` is derived from it. The termination check moved `E5` → `E7`.
- **D2:** The no-write rule is now **universal** over the DACL's own trustees (aliases
  resolved), not only over SIDs a caller happened to name.
- **D3:** `parse_dacl_aces()` is depth-aware and **fails closed** on nested parentheses,
  conditional/resource ACE types, malformed field counts and empty trustees.
- **D4:** `require_protected=True` enforced on source trees.
- **D5:** `observed_broker_sid` added, deliberately **not** defaulted to the current process;
  all three live SIDs must be observed, pairwise distinct and match configuration.
- **D6:** Staged files audited via `assert_staged_entry_private(..., require_protected=False)`
  — the flag is necessary because files inside a protected directory carry *inherited*
  (`AI`/`ID`) ACEs, not a protected DACL of their own.
- **D7:** Split into `worker-dies-with-broker` (`REAL_SINGLE_ACCOUNT`, genuinely proven) and
  `scm-restart-orphan-free` (`IMPLEMENTED`, service deliberately not registered).
- **D8:** Empty or missing SIDs are never equal to anything, including each other.

**No security control was weakened to make a test pass.** Every change tightens behaviour.

## 4. Tests added and changed

**Added — 32 tests, all passing:**

- `tests/test_document_pilot_ocr_audit_fixes.py` — **22 tests**, one or more per defect, each
  written to fail before its fix. Labelled `[REAL-ACL]` (real security descriptors on
  isolated temp trees) or `[MOCK]`.
- `tests/test_document_pilot_ocr_acceptance_evidence.py` — **10 tests** for the M-H
  machinery, including structural guards: the evidence module must delegate the verdict and
  **not re-implement it**, and must not import a process launcher (asserted over the parsed
  AST so docstring prose cannot satisfy or break it).

**Changed — 5 pre-existing tests, every change strictly stricter:**

| Test | Change | Why |
| --- | --- | --- |
| `test_same_account_worker_is_reported_as_failed_not_passed` | supply `observed_broker_sid`; `E5`→`E7` | D5, D1b |
| `test_worker_sid_not_matching_configuration_fails` | supply `observed_broker_sid` | D5 |
| `test_distinct_observed_worker_sid_passes_identity_check` | supply `observed_broker_sid` | D5 |
| `test_qualified_requires_every_identity_dependent_check` | driven off `REQUIRED_IDENTITY_CHECKS`; now proves that **dropping, downgrading or failing any single** required check blocks the verdict | It had hard-coded the *buggy* set and so could never have caught D1 |
| `test_staging_fails_closed_when_staged_tree_is_not_private` | patches `assert_staged_entry_private` | D6 rename |

**A test that passed for the wrong reason:** `test_qualified_requires_every_identity_dependent_check`
asserted the seven-id list that *was* the defect. This is worth noting generally — a test
written from the implementation rather than from the requirement will ratify the bug.

## 5. Regression results

| Suite | Baseline | After audit fixes | **Final** |
| --- | --- | --- | --- |
| Document Pilot + model integrity | 512 passed, 13 skipped | 534 passed, 13 skipped | **544 passed, 13 skipped** |
| Whole repository | 757 passed, 17 skipped, 1 deselected | 779 passed, 17 skipped, 1 deselected | **789 passed, 17 skipped, 1 deselected** |

Deltas reconcile exactly: **+22** audit regression tests, then **+10** M-H preparation tests
= **+32**. Skipped counts unchanged (13 / 17). The single deselection is the pre-existing
slow `tests/test_maintenance_a2.py::test_differential_reused_evidence_always_equals_fresh_b0`.

**Zero regressions. No failure hidden, no assertion weakened, no test deleted or skipped to
obtain a green run.**

## 6. M-H status and preparation

**M-H still has no authoritative specification.** Re-verified at this HEAD: "M-H" appears in
the repository only as a bare label (`docs/m1-9-5d2-m-f-parent-engine-integration.md:147,152`
plus passing references in `parent_engine.py:28` and `test_document_pilot_ocr_parent_engine.py:12`).
No scope, no subtask list, no acceptance criteria. **I did not invent one.**

`m1-9-5d2-m-h-proposed-specification.md` proposes seven items (H1–H7) derived **only** from
deliverables the approved documents already defer and from M-G.1 §8 criteria that remain
unmet. Four are proposed mandatory (H1 distinct-identity qualification, H2 SCM lifecycle, H3
fingerprint + production ACL qualification, H4 real OCR), one split (H5 recovery), and two
are explicitly left as **Abhi's call** rather than guessed: H6 (RTX 4050 — no approved
project plan in the repository states whether it is Phase 2 scope) and H7 (independent
sign-off — governance). Every page is marked **PROPOSED — REQUIRES ABHI APPROVAL**, and the
document states plainly that Abhi has not seen or agreed to any of it.

**Scope-independent machinery built (§6 of the brief) — no product feature, no new security
mechanism, no new authority:**

- `tide/document_pilot/ocr_worker/acceptance_evidence.py` — read-only environment and
  principal probing, evidence-bundle collection (JSON + Markdown), requirement traceability,
  and a reproducible CLI (`python -m tide.document_pilot.ocr_worker.acceptance_evidence`).
- `REQUIREMENT_TRACE` — every §8 item mapped to its implementing module, its test files, the
  evidence level claimable **today**, and its blocker. Machine-checked: tests assert the
  table covers each §8 item exactly once, names modules and test files that really exist, and
  that **no row claims `REAL_DISTINCT_ACCOUNT`**.

On this unprovisioned machine the collector correctly reports both required principals as
absent and the verdict as **NOT QUALIFIED**, with the identity-dependent checks reading as an
*absence of evidence* rather than a disproof — a distinction the bundle makes explicit,
because the two must not be confused in an acceptance document.

**Privacy note:** the bundle deliberately records the hostname as a boolean only and carries
no machine or account name, since it is meant to be shared. A test asserts this.

## 7. Security boundaries — all observed

Nothing privileged was performed. Specifically: **no** service installed or registered; **no**
account created; **no** privilege granted; **no** LSA secret written; **no** machine-wide ACL
or security policy changed; **no** model downloaded; `APPROVED_MODELS` **still empty and
unmodified**; **no** real OCR executed; `JOB_OBJECT_LIMIT_ACTIVE_PROCESS` **still disabled**;
the `sc.exe` command builder **tested but never executed** (the evidence module is
AST-asserted not even to import a process launcher).

Fail-closed behaviour and every existing guarantee are preserved and in several places
strengthened. The broker remains the sole worker lifecycle authority. No new authority was
introduced — `service_host` and the new evidence module both delegate to
`qualify_cross_account`, and a structural test prevents the evidence module from
re-implementing the verdict.

**No distinct identities were simulated and presented as qualification.** The harness reports
synthesised-identity runs as NOT QUALIFIED by construction.

## 8. Repository preservation

| Check | Result |
| --- | --- |
| Branch | `feature/alen-document-pilot` — unchanged |
| HEAD | `0a471858a76619783dbe658990379681cd4337d0` — unchanged |
| Commits / pushes | **none** |
| reflog | no new entries from this session |
| Working-tree status | 30 → 36 lines (+4 new docs, +2 new test files; the new module sits inside the already-untracked `ocr_worker/` directory entry) |
| `git stash list` | empty |
| Pre-existing modified tracked files | all three untouched — still the **only** modified tracked files |

The three pre-existing modified tracked files (`tests/paddleocr_runtime_check.py`,
`tests/test_document_pilot_paddleocr.py`, `tide/document_pilot/paddleocr_engine.py`) were not
modified: **no defect in them was demonstrated**, so the rule against touching them held. No
reset, clean, stash or branch switch. No tracked or untracked file was deleted or overwritten.

**Files added (3):** `tests/test_document_pilot_ocr_audit_fixes.py`,
`tests/test_document_pilot_ocr_acceptance_evidence.py`,
`tide/document_pilot/ocr_worker/acceptance_evidence.py`, plus the four documents in `docs/`.
**Files modified (all previously untracked work from this programme):** `model_acl.py`,
`qualify_cross_account.py`, `security_claims.py`, `win32.py`, `model_staging.py`,
`test_document_pilot_ocr_cross_account.py`, `test_document_pilot_ocr_model_acl.py`.

## 9. Remaining blockers

| ID | Blocker | Blocks |
| --- | --- | --- |
| **B-SEC** | Worker credential store on a standalone box (LSA secret + rotation policy) | H1, and every identity-dependent claim |
| **B-BROKER** | Broker service identity holding `SeAssignPrimaryTokenPrivilege` + `SeIncreaseQuotaPrivilege` | H1, H2 |
| **B-ACCT** | No `EkosOcrWorker` account; no second local account for unauthorized-peer tests | §8 E1/E3/E4/E5/E6/E7/E8/E10 |
| **B-SVC** | Broker service not registered | §8 E9 (SCM restart), H2 |
| **B-MODEL** | `APPROVED_MODELS` empty; no reviewed fingerprint; no production model tree | H3, H4, §8 E10 |
| **B-OCR** | Real OCR execution not authorized | H4 |
| **B-MH** | **M-H has no authoritative specification** | Formal M-H start |
| **B-SIGNOFF** | Independent security review not performed (this audit was self-performed) | M-G.6 closure, H7 |

**The single unblocking action remains H1:** provision `EkosOcrWorker` with an LSA-stored
secret and grant the broker its two launch privileges. That one step unblocks M-G.5 closure,
H3's production ACL audit (which **cannot** be qualified with an admin account, because
`GetEffectiveRightsFromAclW` expands group membership), and therefore H4. Defining M-H is the
necessary parallel action and requires a human decision.

## 10. Verdict

**PASS WITH LIMITATIONS.**

- **Audit:** complete. Eight defects found, eight fixed, each with a regression test written
  to fail first. Five were fail-open.
- **M-G.0 – M-G.4, M-G.6 (mechanical half):** **PASS WITH LIMITATIONS** — implemented, tested
  against real Windows objects where possible, honestly classified.
- **M-G.5:** **PASS** for the harness (now trustworthy and the most densely negative-tested
  component in the subsystem); **BLOCKED** for real distinct-account qualification.
- **M-G.6 closure:** **BLOCKED** — independent sign-off is outstanding, and this audit being
  self-performed is itself an argument for it.
- **M-H:** **BLOCKED** on specification; a proposal and all scope-independent machinery are
  ready for Abhi.

**Cross-account isolation remains NOT QUALIFIED, and §8 item E7 remains actively disproven in
the only configuration currently testable** (same-account `OpenProcess(PROCESS_TERMINATE)` is
GRANTED — a deliberate negative control proving the test can detect the failure). The fixes
make the evidence layer trustworthy; they do not substitute for the distinct-account
qualification run, and no claim in the register sits above `REAL_SINGLE_ACCOUNT`.

The honest summary for Abhi's package: **the architecture held up under audit; the code that
judges the architecture did not, and now does.**
