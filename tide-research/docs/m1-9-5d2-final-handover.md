# EKOS M1.9.5D.2 — Final Handover: Document Pilot (M-G.0 … M-G.6 + safely executable M-H)

**Branch:** `feature/alen-document-pilot` · **Base HEAD:** `0a471858a76619783dbe658990379681cd4337d0`
**Prepared by:** Alen · **Date:** 2026-12-29

**Headline:** the Document Pilot is complete and independently audited as a **single-account**
subsystem with an honest evidence layer. **Cross-account isolation is NOT QUALIFIED**, real
OCR is **disabled**, and GPU acceleration is **unqualified**. Nine defects were found and
fixed across the audit and this session. Two reviewer packages are ready; **no reviewer has
approved anything yet.**

---

## 1. M-G.0 – M-G.6 status

| Milestone | Status | Note |
| --- | --- | --- |
| **M-G.0** cross-account readiness | PASS WITH LIMITATIONS | Blockers B1–B4 identified; B4 closed by `model_acl.py` |
| **M-G.1** production identity decision | PASS WITH LIMITATIONS | §8 matrix defined and now executable; B-SEC and B-BROKER open |
| **M-G.2** cross-account token launch | PASS WITH LIMITATIONS | `CreateProcessAsUserW`, child-token verified before resume; no real worker account |
| **M-G.3** service host and control pipe | PASS WITH LIMITATIONS | Bounded shutdown via `CancelSynchronousIo`; service deliberately not registered |
| **M-G.4** model ACL / trust qualification | PASS WITH LIMITATIONS | Effective-access audit; production tree unqualified |
| **M-G.5** cross-account qualification harness | PASS (harness) / **BLOCKED** (real) | Harness trustworthy after D1; no distinct identities |
| **M-G.6** security review and closure | PASS (mechanical) / **BLOCKED** (sign-off) | Claims register machine-checked; independent review outstanding |

## 2. M-H implementation and acceptance status

M-H still has **no authoritative specification** (re-verified at this HEAD: "M-H" appears only
as a bare label). `m1-9-5d2-m-h-proposed-specification.md` proposes H1–H7, all marked
**PROPOSED — REQUIRES ABHI APPROVAL**. Nothing in it is approved.

| Item | Proposed class | Status now |
| --- | --- | --- |
| **H1** distinct-identity provisioning + cross-account qualification | Mandatory | **NO-GO, not executed.** Runbook complete (§4) |
| **H2** end-to-end SCM lifecycle | Mandatory | Partial: host restart cycles proven; **SCM not registered** |
| **H3** approved fingerprint + production ACL qualification | Mandatory | **Blocked.** `APPROVED_MODELS` empty |
| **H4** real OCR execution and output validation | Mandatory | **Blocked.** Real OCR disabled |
| **H5** failure recovery / restart / cleanup | Split | **Largely DONE** single-account (§3) |
| **H6** RTX 4050 GPU qualification | Abhi's call → **confirmed NOT mandatory for core Phase 2** | Unqualified; tracked separately (§8) |
| **H7** independent security review and sign-off | Abhi's call | Packages ready; **awaiting Antony and Abhishikth** |

### Completed this session (safely executable M-H work)

- **H5 acceptance suite** — `tests/test_document_pilot_mh_acceptance.py` (9 tests): orphan
  freedom over **10 real launch/teardown cycles**, job accounting returning to zero, staging
  cleanup on failure, staging reentrancy over 10 sessions, staged-tree privacy held for a whole
  session, and **host stop→restart→serve cycles** on the same pipe name.
- **D9 CI integration compatibility** — see §5.
- **H1 runbook** — provisioning plan, per-item expected outcomes, rollback, and the NO-GO
  determination.
- **Reviewer packages** for Antony (security) and Abhishikth (integration).

## 3. The eleven corrected defects

Eight from the independent M-G audit, all **re-verified fixed** this session (22/22 regression
tests pass), plus three found and fixed in this session (D9–D11).

| ID | Severity | Defect | Fail-open? |
| --- | --- | --- | --- |
| **D1** | **CRITICAL** | Verdict could read **QUALIFIED while the parent had successfully terminated the worker**; the required-check filter collapsed to a single check | **Yes** |
| D1b | — | Check ids had drifted from §8 (`E5` used for item 7) | — |
| **D2** | HIGH | Source policy accepted a tree where an **unenumerated principal held FULL CONTROL** | **Yes** |
| **D3** | MEDIUM | A conditional ACE **silently dropped its principal** from the audit | **Yes** |
| **D4** | MEDIUM | Source policy never enforced the required **protected DACL** | Partially |
| **D5** | MEDIUM | E1 claimed "live token SIDs" while **never observing the broker's** | **Yes** |
| **D6** | MEDIUM | Staged **files** were never ACL-audited | **Yes** |
| **D7** | LOW | A claim **exceeded its own recorded evidence** | — |
| **D8** | HARDENING | `sids_equal("", "")` was `True` | Latent |
| **D9** | **HIGH (integration)** | Five suites broke **pytest collection on Linux**, which would have failed the hosted CI job on the first publish | **Yes (CI)** |
| **D10** | **HIGH (stability)** | `request_stop()` issued `CancelSynchronousIo` on a **stale accept-thread id**; Windows recycles thread ids, so it could abort an unrelated live thread's I/O — **aborting the interpreter** (`STATUS_STACK_BUFFER_OVERRUN`, 0xC0000409) in ~1 run in 6 | n/a (crash) |
| **D11** | MEDIUM (test) | `test_peer_sid_matches_in_both_directions` was **15% flaky**: both ends raced to read the peer pid before the other closed | n/a (flake) |
| O1 | OBSERVATION | PID-reuse TOCTOU in peer-SID resolution — analysed, **no action: fail-closed** | No |

### D10 — the one real product defect found this session

`BrokerServiceHost.request_stop()` called `_cancel_thread_io(accept_tid)` **unconditionally**,
with no liveness check — while the connection-draining loop immediately below it already
guarded with `is_alive()`. Once the accept thread had exited, that id could be **recycled by
Windows for a different thread in the same process**, and `CancelSynchronousIo` would then
abort *that* thread's synchronous I/O. Under rapid start→stop→start cycles this aborted the
interpreter with `STATUS_STACK_BUFFER_OVERRUN` (0xC0000409) in roughly **one run in six**,
reproducible with the two restart tests alone.

It was found only because the new restart-cycle tests exercise a pattern nothing else did.
It is a genuine defect in a security-sensitive shutdown path, not a test artefact: the same
sequence occurs whenever a service is stopped and started again.

**Fix (two stages, both measured).** First, guarding the cancellation with `is_alive()` and a
bounded deadline cut it to ~1 in 10 — better, but a residual race remained by construction
(the thread can exit between the check and the call). The complete fix **pins the thread's
identity**: each accept and connection thread opens a handle to *itself* at start, which keeps
the kernel thread object — and therefore its id — from being recycled while held;
cancellation now goes through that handle, which is closed after the join. **0 crashes in 15
consecutive suite runs**, and 4 consecutive full Document Pilot runs clean.

Regression test: `test_rapid_start_stop_cycles_do_not_cancel_io_on_a_recycled_thread_id`
(12 start/stop cycles with deliberate thread churn to make id reuse likely).

### D11 — a 15% flaky pre-existing test

`test_peer_sid_matches_in_both_directions` had **two** unsynchronised races: the server reads
the client's pid via `GetNamedPipeClientProcessId` (fails once the client closes) while the
client reads the server's pid via `GetNamedPipeServerProcessId` (fails once `_serve` closes the
connection after the handler returns). Measured at **3 failures in 20 isolated runs**.

Fixed with a two-phase rendezvous — each side publishes its own observation **before** waiting
on the other's, so it cannot deadlock: **0 failures in 30 runs**. No assertion was changed.

Worth noting: the failure mode was `"peer process id could not be read"` — i.e. **fail-closed**,
which independently corroborates the O1 analysis that the peer-pid race cannot yield a
*passing* check for an unauthorized principal.

`is_cross_account_qualified()` now requires three independent conditions: **no FAIL anywhere**,
**every required identity-dependent check present**, and **every required check PASS**. A
check that was never run blocks the verdict instead of being filtered away.

## 4. H1 qualification status — NO-GO

Three independent blockers, each sufficient alone:

1. **No explicit machine-owner approval.** Abhi's authorization is conditional *on* it and does
   not substitute for it.
2. **Not an isolated test environment.** This is the engineer's primary workstation.
3. **Windows 11 Home.** `secpol.msc` and `lusrmgr.msc` are absent, so privilege grants would
   need direct `LsaAddAccountRights` calls. **H1 cannot be executed on this host even with
   approval using standard tooling** — a Pro/Enterprise VM or dedicated test host is required.
   This is an unbudgeted environment dependency Abhi should know about.

Read-only probe: `PartOfDomain=False` (standalone, so gMSA is impossible — confirms B-SEC);
neither `NT SERVICE\EkosOcrBroker` nor `EkosOcrWorker` resolves.

**Nothing was provisioned:** no account created, no privilege granted, no LSA secret written,
no service registered, no ACL or security policy changed. **The production isolation NO-GO
verdict stands.** Full detail: `m1-9-5d2-h1-qualification-runbook.md`.

## 5. Security properties: demonstrated vs unproven

**Demonstrated for real (single account):** exact three-handle inheritance
(`bInheritHandles=FALSE` + handle list fails with ERROR 87); token-launch ordering with the
child's **process-token SID verified before resume**; credential buffers wiped and absent from
argv/env/IPC/logs/exceptions; peer authentication from the peer **process token**; control-pipe
DACL limited to the configured parent + SYSTEM, with the broker holding **no ACE on its own
pipe**; bounded shutdown via `CancelSynchronousIo` (ERROR 995) without widening that DACL;
model-source trust (no ancestor reparse point; canonical path == requested path); OS-evaluated
ACL audit over **all** DACL trustees, directories **and** files; orphan-freedom over 10 real
cycles; staging cleanup and reentrancy.

**Unproven, and must not be claimed:** cross-account isolation (**E1/E3/E4/E6/E8/E10**); SCM
restart (**E9**); real OCR; GPU acceleration.

**Actively disproven:** **E7 — the parent CAN terminate the worker** in a same-account
configuration. `OpenProcess(PROCESS_TERMINATE)` on another process of the same user is
**GRANTED**. This is a deliberate negative control: it proves the probe detects the failure,
and proves same-account testing can never substitute for distinct accounts.

## 6. Reviewer packages and outstanding approvals

| Reviewer | Package | Status |
| --- | --- | --- |
| **Antony** (security) | `docs/m1-9-5d2-review-package-antony-security.md` | **AWAITING REVIEW** — 7 questions, incl. approval of the H1 plan and a second opinion on O1 |
| **Abhishikth** (integration) | `docs/m1-9-5d2-review-package-abhishikth-integration.md` | **AWAITING REVIEW** — 6 questions, incl. error reason codes and the Linux-skip CI policy |

**Neither reviewer has reviewed or approved any part of this.** Every H1–H7 criterion remains
**PROPOSED — REQUIRES ABHI APPROVAL**.

## 7. Production-only blockers

| ID | Blocker | Blocks |
| --- | --- | --- |
| **B-OWNER** | **Machine-owner approval + an isolated Pro/Enterprise host** | H1, and therefore everything identity-dependent |
| B-SEC | Worker credential store (LSA secret + rotation policy) | H1 |
| B-BROKER | Broker holding `SeAssignPrimaryTokenPrivilege` + `SeIncreaseQuotaPrivilege` | H1, H2 |
| B-ACCT | No `EkosOcrWorker`; no second account for unauthorized-peer tests | §8 E1/E3/E4/E5/E6/E7/E8/E10 |
| B-SVC | Broker service not registered | §8 E9, H2 |
| B-MODEL | `APPROVED_MODELS` empty; no reviewed fingerprint | H3, H4, §8 E10 |
| B-OCR | Real OCR not authorized | H4 |
| B-MH | M-H has no authoritative specification | Formal M-H start |
| B-SIGNOFF | Independent review not performed (M-G audit was self-performed) | M-G.6 closure, H7 |

**Single unblocking action: B-OWNER.** It gates H1, which gates H3's production ACL audit
(unqualifiable with an admin account, because `GetEffectiveRightsFromAclW` expands group
membership) and therefore H4.

## 8. RTX 4050 and real OCR status

**Abhi has confirmed RTX 4050 qualification is NOT mandatory for core Phase 2 completion.** It
is mandatory *before* claiming qualified GPU-accelerated OCR or distributed inference.

- **GPU: UNQUALIFIED.** No GPU execution has been attempted or measured. Tracked as a separate
  outstanding capability; **it must not delay core integration**, and no GPU claim is made.
- **Real OCR: DISABLED.** `APPROVED_MODELS` is **empty and unmodified**. No model downloaded,
  no fingerprint approved, no OCR executed. Every payload in every test is synthetic.
- Neither is claimed at any evidence level above `IMPLEMENTED`.

## 9. Reproducible setup and integration instructions

```bash
cd tide-research

# Full Document Pilot + model integrity suite (Windows)
PYTHONPATH="$(pwd)" python -m pytest $(ls tests/test_document_pilot*.py) -q

# The nine corrected defects
PYTHONPATH="$(pwd)" python -m pytest tests/test_document_pilot_ocr_audit_fixes.py -q

# M-H acceptance (lifecycle, restart, recovery, cleanup)
PYTHONPATH="$(pwd)" python -m pytest tests/test_document_pilot_mh_acceptance.py -q

# Read-only acceptance evidence bundle (creates nothing, changes nothing)
python -m tide.document_pilot.ocr_worker.acceptance_evidence
python -m tide.document_pilot.ocr_worker.acceptance_evidence --json > evidence.json

# The hosted CI gate, exactly as GitHub Actions runs it
python verify_team.py
```

Operational qualification: `m1-9-5d2-h1-qualification-runbook.md`.
Integration surface: `m1-9-5d2-review-package-abhishikth-integration.md` §2–§3.

## 10. Test results

| Suite | Baseline | **This session** | Delta |
| --- | --- | --- | --- |
| Document Pilot + model integrity | 544 passed, 13 skipped | **556 passed, 13 skipped** | +12 |
| Whole repository | 789 passed, 17 skipped, 1 deselected | **801 passed, 17 skipped, 1 deselected** | +12 |

The +12 is exactly the new tests: 9 in `test_document_pilot_mh_acceptance.py`, 2 in
`test_document_pilot_ci_linux_collection.py`, and 1 D10 regression test in
`test_document_pilot_ocr_service_host.py`. Skips (13 / 17) and the single pre-existing
deselection (`test_maintenance_a2.py::test_differential_reused_evidence_always_equals_fresh_b0`,
slow) are unchanged.

### Stability (measured, not assumed)

Before the D10 and D11 fixes the suite was **intermittently unstable on Windows**: ~1 in 3
whole-repository runs aborted natively, and one transport test failed 15% of the time. I
initially mis-attributed the crash as pre-existing — the run that seemed to exonerate my new
tests had in fact already included them. Correcting that attribution is what led to D10.

After the fixes: service-host suite **0 crashes / 15 runs**, Document Pilot **4 / 4 clean**,
the flaky test **0 / 30**.

**Zero regressions. No assertion weakened, no test deleted or skipped to obtain a green run.**

### Linux collection verification

All 28 Document Pilot test modules were imported in a subprocess simulating Linux
(`sys.platform="linux"`, the `WinDLL` family removed from `ctypes`, `_winapi`/`msvcrt`/`winreg`
blocked): **22 imported clean, 6 skipped at module level, 0 failed.** Permanently guarded by
`tests/test_document_pilot_ci_linux_collection.py`.

## 11. Published checkpoint and the CI incident

| | |
| --- | --- |
| Remote | `origin` = `https://github.com/AwesomeWiz/ekos.git` (**public**) |
| Branch | `feature/alen-document-pilot` — **created** by this publish; it did not exist remotely |
| First commit | `2dea44bb3af8dc0d1f47ca6f17ec1d90a2080235` — 57 files, 17,277 insertions |
| Fix commit | `bc888dfe469fd9289db25ffb2e2151b917cbda3f` — 3 files |
| Push type | fast-forward only; **no force-push**, no history rewrite, no other branch touched |

### The incident, and what it exposed

The first checkpoint **failed hosted CI**, and the cause was a mistake of mine worth recording
rather than quietly fixing.

I had treated the three already-modified tracked files
(`paddleocr_engine.py`, `test_document_pilot_paddleocr.py`, `paddleocr_runtime_check.py`) as
"pre-existing, unrelated" and deliberately excluded them from the commit, per the standing
instruction to preserve and not modify them. But they are not unrelated: they are the
M1.9.5D.1 model-integrity hardening that the committed code **imports**. `RUNTIME_FILES`,
`METADATA_FILES` and `APPROVED_MODELS` exist only there, and ten committed files reference
them. On the published tree, nine test modules failed collection with

```
ImportError: cannot import name 'RUNTIME_FILES' from 'tide.document_pilot.paddleocr_engine'
```

**Why my local verification missed it:** every local run used the working tree, where those
modifications are present. The published tree is a different tree, and I never tested *it*.
"The tests pass on my machine" was true and irrelevant.

**How it was diagnosed:** `git archive <sha> | tar -x` into a scratch directory, then
collection against that tree — reproducing CI's exact view without touching the repository.
Result: 9 collection errors, matching CI precisely.

**Fix:** commit the three files exactly as they already stood in the working tree (no edit to
their contents). Collection on the resulting tree: **819 tests, 0 errors**, and all 28 Document
Pilot modules import clean or skip at module level under the simulated-Linux import.
`APPROVED_MODELS` ships with an **empty fingerprint map for every model**, so nothing is
approved and every model is still refused — no unreviewed fingerprint was introduced.

**The general lesson, for the next checkpoint:** verify the *committed* tree, not the working
tree. A dependency held back for policy reasons is still a dependency.

### Note on repository visibility

`AwesomeWiz/ekos` is a **public** repository (confirmed by an unauthenticated API read). These
engineering reports — including the defect analysis, the NO-GO determination and the
architecture detail — are therefore publicly visible. Nothing secret is published (no
credential, no fingerprint, no machine name; the collector's SID was redacted before publish),
and the code described is unprovisioned and not deployed. Flagging it so the team can decide
whether this level of security detail belongs in a public branch.

## 12. Repository preservation

The three previously-modified tracked files were **committed with their contents unchanged** —
no line of them was edited at any point (see §11 for why they had to be included). Everything
else is preserved: no reset, clean, stash or branch switch; no tracked or untracked file
deleted or overwritten; `git stash list` empty; no other branch or worktree touched. All eight
audit fixes, the 61-criterion matrix, every historical report and every pre-existing test are
intact. The base commit `0a471858a76619783dbe658990379681cd4337d0` remains the parent of the
published history.
