# EKOS M1.9.5D.2 — M-H Final Acceptance: **PROPOSED — REQUIRES ABHI APPROVAL**

> **Status of this document.** Every item below is a **PROPOSAL written for Abhi's review**.
> Nothing here has been approved by anyone. Abhi has not seen, reviewed or agreed to any
> part of it. It exists so that the final-acceptance conversation can start from concrete,
> evidence-grounded options rather than from a blank page — not to pre-empt that decision.
>
> Where I recommend something, I say so and give the reason. Where a judgement is genuinely
> Abhi's to make (notably H6 and H7), I say that instead of recommending.

---

## 0. The specification gap this responds to

M-H currently has **no authoritative specification**. I searched the repository again at
HEAD `0a471858a76619783dbe658990379681cd4337d0` (`*.md`, `*.py`, `*.txt`). "M-H" appears
only as a bare label:

- `docs/m1-9-5d2-m-f-parent-engine-integration.md:147` — heading "Deferred (M-G / M-H)"
- `docs/m1-9-5d2-m-f-parent-engine-integration.md:152` — "**Final acceptance (M-H)**: not started."
- plus passing references in `tests/test_document_pilot_ocr_parent_engine.py:12` and
  `tide/document_pilot/ocr_worker/parent_engine.py:28`

No scope, no subtask list, no acceptance criteria exist. The proposal below is therefore
derived **only** from (a) deliverables the approved documents already describe as deferred,
and (b) acceptance criteria M-G.1 §8 already states but which remain unmet. I have not
invented new product requirements, and I have deliberately **not** assumed that every
possible production-hardening task belongs in Phase 2.

## 1. Proposed shape

Seven items. Four proposed **mandatory** for Phase 2 completion, three proposed as
**later production hardening**. The split is the single most important thing for Abhi to
agree or override, because it decides what "done" means.

| ID | Item | Proposed classification |
| --- | --- | --- |
| **H1** | Distinct-identity provisioning and cross-account qualification | **Mandatory** |
| **H2** | End-to-end service → broker → worker lifecycle under SCM | **Mandatory** |
| **H3** | Approved model fingerprint and real model-source qualification | **Mandatory** |
| **H4** | Real OCR execution and output validation | **Mandatory** |
| **H5** | Failure recovery, restart and cleanup qualification | Later hardening (partially mandatory — see item) |
| **H6** | RTX 4050 vision-worker qualification | **Abhi's call — depends on the approved project plan** |
| **H7** | Independent security review and acceptance sign-off | **Abhi's call — governance, not engineering** |

---

## H1 — Distinct-identity provisioning and cross-account qualification

**Proposed classification: MANDATORY.** Rationale: the entire D.2 rev-2 architecture exists
to put the OCR runtime in a different security principal from the application. Without this
item, the subsystem's central security claim is unproven — and for E7 it is currently
*disproven*. Shipping Phase 2 without it would mean shipping an isolation architecture that
has never been shown to isolate anything.

**Objective.** Provision `EkosOcrWorker` and the broker service identity, then execute the
M-G.1 §8 matrix with three genuinely distinct live identities.

**Proposed acceptance criteria.**
1. `A ≠ B ≠ W` from **live process tokens** for all three principals (§8.1 / E1).
2. `OpenProcess(PROCESS_TERMINATE, worker_pid)` from the parent returns
   **ERROR_ACCESS_DENIED (5)** (§8.7 / E7).
3. A second local account `X ≠ A` is refused on both the control and data pipes, by DACL
   **and** by peer process-token SID (§8.3–8.5 / E3, E4, E5).
4. As `W`, opening an `A`-owned file and the A↔broker pipe is denied; the worker's
   inherited handles are exactly the three expected (§8.6 / E6).
5. The broker terminates the worker; the parent cannot (§8.8 / E8).
6. `qualify_cross_account.is_cross_account_qualified()` returns `True` with **no**
   NOT-QUALIFIED and **no** FAIL in the matrix.

**Required evidence.** An `acceptance_evidence` bundle (JSON + Markdown) from the
provisioned machine showing all three live SIDs, every §8 item PASS, and
`principals_provisioned: true`. Saved into `docs/evidence/` with the collection timestamp.

**Procedure.** `python -m tide.document_pilot.ocr_worker.acceptance_evidence --json`, run
as the parent identity against a live broker and worker. The harness is already written and
tested; no new test code is needed, only a provisioned environment.

**Dependencies.** Local administrator rights; a decision on the worker credential store
(M-G.1 blocker **B-SEC**: an LSA secret with a machine-generated random password is the
recommended standalone option); confirmation that the broker identity can hold
`SeAssignPrimaryTokenPrivilege` + `SeIncreaseQuotaPrivilege` (blocker **B-BROKER**), with
LocalSystem as the documented fallback.

**Approval needed from.** Abhi, plus whoever owns machine provisioning on the target host.

---

## H2 — End-to-end service → broker → worker lifecycle under SCM

**Proposed classification: MANDATORY.** Rationale: the production control plane has never
been run by the Service Control Manager. Everything about service startup, shutdown
timeouts, crash recovery and the service account's actual token differs from an in-process
test host, and a Phase 2 that ships an unregistered service ships an untested deployment.

**Objective.** Register the broker as a Windows service, exercise a full OCR session
through the real three-channel architecture, and stop it cleanly through the SCM.

**Proposed acceptance criteria.**
1. `sc create` using the **existing, already-tested** `service_host.scm_create_command`
   builder succeeds and the service starts.
2. A parent process completes a document OCR round trip end to end: ch1 control → broker →
   token launch → ch3 data → result, with the broker never seeing image bytes.
3. `sc stop` completes within the service's declared timeout; no worker survives.
4. A broker crash (forced termination) leaves **zero** orphaned workers.
5. An SCM-driven restart leaves **zero** orphaned workers (§8.9 / E9 — the half currently
   recorded as `IMPLEMENTED` only).

**Required evidence.** Service state transitions, process-tree snapshots before/after each
stop and restart, and the `scm-restart-orphan-free` claim promoted from `IMPLEMENTED` to at
least `REAL_SINGLE_ACCOUNT` with its evidence string updated.

**Note.** H2 can be done single-account for the lifecycle half, but criteria 2 and 4 are
only meaningful once H1 is done. **Recommended sequencing: H1 before H2.**

**Dependencies.** H1; administrator rights; a decision on the service's recovery policy.

---

## H3 — Approved model fingerprint and real model-source qualification

**Proposed classification: MANDATORY.** Rationale: `APPROVED_MODELS` is empty, so the
Document Pilot cannot load any model at all. This is the narrowest remaining blocker
between the subsystem and doing its actual job.

**Objective.** Review and approve real PaddleOCR model artefacts, record their fingerprints,
and qualify the production model tree's ACLs against the **real** worker SID.

**Proposed acceptance criteria.**
1. Each model artefact is obtained from a named, recorded source and its SHA-256 digest is
   **reviewed by a human** before entry into `APPROVED_MODELS`.
2. `model_acl.assert_source_policy(production_tree, worker_sid=<real worker SID>)` passes:
   worker read+execute, **no** write for any non-admin principal, protected DACL.
3. `model_acl.assert_source_trusted(production_tree)` passes (no reparse point in any
   ancestor; canonical path equals requested path).
4. `staged_models(...)` completes with ACL verification enabled, and every staged
   directory **and file** is private to the staging identity.
5. A tampered artefact is rejected (digest mismatch) and a widened staged-file DACL is
   rejected (ACL audit) — both demonstrated, not assumed.

**Required evidence.** The review record for each fingerprint (who approved it, from what
source, when), plus an `assert_source_policy` audit transcript naming the real worker SID.

**Critical constraint, already verified empirically:** criterion 2 **cannot be qualified
using an administrator account** as the worker stand-in. `GetEffectiveRightsFromAclW`
expands group membership, so an admin reports `FILE_ALL_ACCESS` via the Administrators ACE
regardless of the worker's own ACE. H3 genuinely requires the real non-admin worker account
from H1.

**Dependencies.** H1 (real worker SID); an owner for fingerprint approval — **this is a
human review gate and should not be automated**.

**Approval needed from.** Abhi for the approval process itself; a named reviewer per
fingerprint.

---

## H4 — Real OCR execution and output validation

**Proposed classification: MANDATORY.** Rationale: "the Document Pilot performs OCR" is the
one capability the subsystem exists for, and it has never been demonstrated through the
isolated-worker path. Every current test uses synthetic payloads.

**Objective.** Execute real PaddleOCR in the isolated worker against real documents and
validate the output.

**Proposed acceptance criteria.**
1. OCR runs **inside** the worker process, as the worker identity, with an approved model.
2. Output passes the existing protocol/locator/citation validation already covered by
   `test_document_pilot_ocr_protocol.py` and the locator suites.
3. Accuracy is measured against a small, fixed, human-checked document set, with the
   result recorded as a baseline rather than compared to an invented threshold.
4. Resource limits hold under real load: memory cap, timeout, and bounded cancellation all
   behave as specified with a real PaddleX process subtree.
5. Known-bad inputs (corrupt, oversized, wrong-type) fail closed without crashing the
   broker or leaking a worker.

**Required evidence.** OCR output for the fixed document set with the model fingerprint and
worker SID recorded alongside, plus resource-limit observations under real load.

**Explicitly out of scope of this proposal:** setting an accuracy *threshold*. I have no
approved basis for one, and inventing a number would be exactly the kind of fabricated
acceptance criterion the brief forbids. **Abhi should set it, or confirm that a recorded
baseline is sufficient for Phase 2.**

**Dependencies.** H1, H3; explicit authorization to run real OCR (currently withheld).

---

## H5 — Failure recovery, restart and cleanup qualification

**Proposed classification: SPLIT.** The parts that overlap §8.9 (orphan-freedom) are
**mandatory via H2**. The broader resilience matrix below is proposed as **later production
hardening**, because no approved document requires it for Phase 2 and the core safety
property — a worker never outlives its broker — is already covered.

**Objective.** Qualify behaviour under worker crash, broker crash, parent crash, pipe
breakage mid-transfer, disk-full during staging, and model-load failure.

**Proposed acceptance criteria.** Each scenario leaves no orphaned process, no leaked
handle, no stale staged tree, and surfaces a typed, non-leaking error to the parent.

**Required evidence.** A scenario matrix with observed outcomes per row.

**Recommendation.** Treat the orphan-freedom rows as mandatory (they are already §8.9) and
the rest as a post-Phase-2 hardening task, unless Abhi judges the deployment risk otherwise.

---

## H6 — RTX 4050 vision-worker qualification

**Proposed classification: ABHI'S CALL — I cannot determine this.**

M-F §10 lists "RTX 4050 vision qualification" among deferred work, which is the only basis I
have. **I could not find an approved project plan in this repository that states whether GPU
vision-worker qualification is required for Phase 2 completion or is a later capability.**

I am deliberately not guessing. The brief says not to assume every production-hardening task
is mandatory, and also not to invent requirements — so the honest answer is that this one
needs Abhi to say which it is.

**If Abhi rules it in scope**, a reasonable shape would be: the vision worker launches under
the same isolated-worker architecture (no separate security path), GPU memory limits hold,
CPU fallback works when the GPU is unavailable, and the device is verified at runtime rather
than assumed. **If ruled out of scope**, H6 should be recorded as an explicit non-goal of
Phase 2 so it does not silently reappear as an implied acceptance criterion later.

**Dependencies.** H1, H4, plus a project-plan decision that does not exist in the repository.

---

## H7 — Independent security review and acceptance sign-off

**Proposed classification: ABHI'S CALL — governance, not engineering.**

**The constraint that motivates this item:** the M-G audit
(`m1-9-5d2-m-g-independent-audit.md`) was **self-performed**. It found eight real defects,
five of them fail-open, in the very layer whose job is to decide whether the architecture's
guarantees hold — including a verdict function that could have reported cross-account
isolation as QUALIFIED on a run that disproved it. That is a useful result, but it is
evidence *for* independent review, not a substitute for it. A reviewer who did not write
the code should look at this.

**Proposed acceptance criteria (if Abhi wants them).**
1. A reviewer who did not write the code reviews the security boundaries and the evidence
   bundles from H1–H4.
2. Every `security_claims` entry is checked against its stated evidence, and any promotion
   to `REAL_DISTINCT_ACCOUNT` is gated on H1's bundle.
3. Residual risks are accepted explicitly and in writing, not left implicit.

**Dependencies.** H1–H4 complete. **Approval needed from: Abhi** — both for whether this
item exists and for who performs it.

---

## 2. Proposed sequencing

```
H1 (provisioning + cross-account qualification)   <-- unblocks everything
 ├─> H2 (SCM lifecycle, E9 completion)
 ├─> H3 (fingerprint approval + production ACL audit, needs real worker SID)
 │     └─> H4 (real OCR + output validation)
 │           └─> H6? (only if Abhi rules it in scope)
 └─> H5 (orphan rows via H2; remainder later)
                                    H7 (independent review, after H1-H4)
```

**H1 is the single unblocking action.** Provisioning the worker account and granting the
broker its two launch privileges unblocks M-G.5 closure, every identity-dependent claim, the
production ACL audit in H3, and therefore H4. Until it happens, no amount of further code
work can raise a single claim above `REAL_SINGLE_ACCOUNT`.

## 3. What is already prepared, whatever the approved scope turns out to be

So that none of this waits on a scope decision, the scope-independent machinery exists now:

| Prepared | Where |
| --- | --- |
| Executable §8 matrix, complete and honest | `qualify_cross_account.ACCEPTANCE_ITEMS`, `CrossAccountQualifier.run()` |
| Verdict function that cannot fail open | `qualify_cross_account.is_cross_account_qualified` (audit D1) |
| Read-only evidence collection + JSON/Markdown bundles | `acceptance_evidence.collect()` / `render_markdown()` |
| Requirement → implementation → test traceability | `acceptance_evidence.REQUIREMENT_TRACE`, machine-checked |
| Reproducible CLI snapshot | `python -m tide.document_pilot.ocr_worker.acceptance_evidence` |
| Machine-checked claims register | `security_claims.assert_no_claim_exceeds_evidence()` |
| Read-only principal probing | `acceptance_evidence.probe_account` (no `sc.exe`, AST-asserted) |

None of this adds a product feature or a new security mechanism, and none of it can render
a verdict of its own — the evidence module is structurally prevented from re-implementing
the authority it delegates to.

## 4. Decisions required from Abhi

1. **Approve, amend or replace the H1–H7 scope.** It is derived, not authoritative.
2. **Confirm the mandatory / later-hardening split** (§1), especially H5.
3. **Rule on H6** — is RTX 4050 vision qualification in Phase 2 or not?
4. **Rule on H7** — is independent review required, and who performs it?
5. **Authorize provisioning** for H1: worker account creation, broker privileges, service
   registration. All are currently forbidden and none has been performed.
6. **Name the fingerprint approver** for H3, and **set or waive the accuracy threshold** for
   H4 criterion 3.
7. **Authorize real OCR execution**, which is currently withheld.

> **Reminder: none of the above is approved.** This document is a proposal for Abhi's
> review. No provisioning, account creation, privilege grant, service registration, model
> download, fingerprint approval or real OCR run has been performed, and none will be
> without explicit approval.
