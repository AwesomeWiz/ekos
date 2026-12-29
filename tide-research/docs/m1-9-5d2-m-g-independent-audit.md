# EKOS M1.9.5D.2 — Independent Engineering Audit of M-G.0 … M-G.6

**Scope:** an independent audit of the *implemented code*, not of the milestone reports.
Every finding below was established by running code against real Windows APIs or by a
demonstrated logic failure, then fixed with a focused regression test. Findings are
numbered D1…D8 and each links to the test that now prevents its return.

**Method.** For each claimed security property I asked one question: *what would have to
be true for this check to pass while the property is false?* — then tried to make that
happen. Eight such cases were found; five were genuine fail-open defects.

**Worktree:** `C:\Users\alena\EKOS-worktrees\pilot`, branch `feature/alen-document-pilot`,
HEAD `0a471858a76619783dbe658990379681cd4337d0` (unchanged by this audit). No commit, no
push, no reset, no file removed. The three pre-existing modified tracked files
(`paddleocr_runtime_check.py`, `test_document_pilot_paddleocr.py`, `paddleocr_engine.py`)
were **not** touched: no defect in them was demonstrated.

---

## 1. Summary of findings

| ID | Severity | Component | Defect | Status |
| --- | --- | --- | --- | --- |
| **D1** | **CRITICAL** | `qualify_cross_account.py` | The qualification predicate could report **QUALIFIED while the parent had successfully terminated the worker** | **FIXED** |
| **D2** | **HIGH** | `model_acl.py` | `assert_source_policy` accepted a model source tree in which an unenumerated principal held **FULL CONTROL** | **FIXED** |
| **D3** | **MEDIUM** | `model_acl.py` | A conditional ACE silently **dropped its principal** from the audit | **FIXED** |
| **D4** | **MEDIUM** | `model_acl.py` | Source policy never enforced the required **protected DACL** | **FIXED** |
| **D5** | **MEDIUM** | `qualify_cross_account.py` | E1 claimed "live token SIDs" while **never observing the broker's** | **FIXED** |
| **D6** | **MEDIUM** | `model_staging.py` | Staged **files** were never ACL-audited (directories only) | **FIXED** |
| **D7** | **LOW** | `security_claims.py` | A claim **exceeded its own recorded evidence**, inside the module built to prevent that | **FIXED** |
| **D8** | **HARDENING** | `win32.py` | `sids_equal("", "")` was `True`: two *unknown* identities compared as the *same* identity | **FIXED** (latent; not reachable today) |
| **O1** | **OBSERVATION** | `win32.py` | Peer-SID resolution has a PID-reuse TOCTOU | **No action — fail-closed, see §4** |

Five of these (D1, D2, D3, D5, D6) were **fail-open**: a check reported success while the
property it names was false. That is the failure mode an evidence-based programme can
least afford, because it produces confident, wrong acceptance documents.

---

## 2. Critical finding D1 — a failed isolation boundary could still read "QUALIFIED"

### What was wrong

`is_cross_account_qualified()` filtered the check list to the *identity-dependent* checks
and required only that those passed:

```python
_IDENTITY_DEPENDENT = frozenset({"E1", "E3", "E4", "E6", "E7", "E8", "E10"})
identity_checks = [c for c in checks if c.identity_dependent]
if not identity_checks:
    return False
return all(c.status == STATUS_PASS for c in identity_checks)
```

Three facts combine into the defect:

1. The termination-boundary check — *"as the parent, `OpenProcess(PROCESS_TERMINATE,
   worker)` must be DENIED"* — was emitted with id `E5`, which is **absent from the set**.
2. `CrossAccountQualifier.run()` emitted only `{E1, E5, C1, C2}`; the ids `E3`, `E4`,
   `E6`, `E7`, `E8`, `E10` were **never produced at all**.
3. Therefore the filter collapsed to exactly `[E1]` — one check, on synthesised input.

### Demonstration

```python
checks = [QualificationCheck('E1', 'Distinct identities', STATUS_PASS, 'distinct'),
          QualificationCheck('E5', 'Parent cannot terminate the worker', STATUS_FAIL,
                             'PROCESS_TERMINATE GRANTED')]
is_cross_account_qualified(checks)   # -> True
```

The harness would have declared cross-account isolation **QUALIFIED** on a run in which the
parent demonstrably **could kill the worker** — the precise failure the matrix exists to
detect, recorded as a hard FAIL, and outweighed by a single passing check.

### Security significance

This is the worst class of defect in this programme. The entire architecture's value rests
on "the parent cannot control the worker"; the whole point of `qualify_cross_account.py`
is to be the one place allowed to conclude that. A fail-open verdict function does not
merely fail to prove isolation — it would have actively asserted isolation that had been
disproved in the same run, and `security_claims` would then have accepted promotion of
every claim to `REAL_DISTINCT_ACCOUNT` on that verdict.

### Fix

Three independent conditions, all necessary:

1. **No check anywhere is FAIL.** A FAIL is a disproof and cannot be outweighed.
2. **Every required identity-dependent check is present.** An absent check proves nothing,
   so it blocks qualification instead of being silently filtered away.
3. **Every required check PASSed.**

`run()` now emits the **complete** §8 matrix: the two locally executable checks plus an
explicit `NOT-QUALIFIED` entry, with its reason, for each item that needs a provisioned
distinct-account deployment. A matrix that looks complete but proves nothing is no longer
possible.

### D1b — the ids had drifted from M-G.1 §8

While fixing D1 I found the termination check filed as `E5`, but M-G.1 §8 item 5 is *"the
rejecting check reads the peer process-token SID"*; the termination boundary is **item 7**.
The id scheme had silently drifted from the approved document. `ACCEPTANCE_ITEMS` now
holds all ten §8 items verbatim with the id equal to the item number, and
`REQUIRED_IDENTITY_CHECKS` is derived from it, so the matrix cannot drift again. Note the
M-G.4–G.6 report's own §8 list (`E1/E3/E4/E5/E6/E7/E8/E10`) had **already** included the
termination check as identity-dependent — the report and the code disagreed, and the code
was wrong. This is a documentation-vs-implementation divergence that only a code-level
audit would catch.

**Regression tests:** `tests/test_document_pilot_ocr_audit_fixes.py::test_d1_*` (5 tests).

---

## 3. Model-trust findings (D2, D3, D4, D6)

### D2 (HIGH) — a source tree with an unknown full-control principal was accepted

`assert_source_policy` documents "no non-admin principal may write", but only checked the
SIDs a caller happened to pass in `untrusted_sids`. Demonstrated on a **real** directory:

```
ACEs: ('SY', 'BA', 'NS', 'S-1-5-21-777-888-999-5555')
rogue effective rights = 0x001f01ff      (FILE_ALL_ACCESS)
assert_source_policy(...)  -> accepted
```

**Significance.** The model source policy exists so the worker can stage models that
nothing else can tamper with. A principal with FULL CONTROL on the source tree can replace
model files before staging. Integrity is still defended downstream (digest verification
over locked handles), so this is not a complete break — but the *policy audit* that is
supposed to be the first line of defence returned a pass on a tree that violates it, and
it would have done so for any principal the operator forgot to enumerate. A security check
that only inspects what you already suspected is of little value.

**Fix.** The no-write rule is now **universal**: every trustee in the path's own DACL is
resolved (aliases included) and audited via `GetEffectiveRightsFromAclW`. Anything other
than SYSTEM, Administrators, or an explicitly passed `allow_write_sids` principal must
have no write rights. Read-only extra principals still pass — the policy forbids write,
not read.

### D3 (MEDIUM) — conditional ACEs made principals invisible

The DACL parser was `re.compile(r"\(([^()]*)\)")`, which cannot handle nested parentheses.
A conditional ACE carries a trailing `(condition)` expression:

```
D:P(A;OICI;FA;;;SY)(XA;OICI;FA;;;S-1-5-21-777-888-999-5555;(Member_of{SID(BA)}))
  raw regex groups : ['A;OICI;FA;;;SY', 'BA']
  parsed ACE sids  : ('SY',)
  rogue present?   : False
```

The rogue principal **disappears entirely** from `ace_sids`, so
`assert_staged_private`'s "unexpected principal" check cannot see it. Fail-open.

**Significance.** The staged-copy policy's confidentiality guarantee is "only SYSTEM,
Administrators and the owner appear in this DACL". A principal the parser cannot see is a
principal the policy cannot exclude. (This is not reachable through
`create_private_directory`, which writes a fixed SDDL — it matters for auditing a tree
staged or modified by anything else, which is exactly what an audit is for.)

**Fix.** `parse_dacl_aces()` is depth-aware and **fails closed** on nested parentheses,
unbalanced parentheses, conditional/resource ACE types (`XA`/`XD`/`XU`/`ZA`/`RA`/…),
too-few fields, and empty trustees. The audit now refuses to render a verdict on a
descriptor it cannot fully parse, rather than rendering one on the part it understood.

### D4 (MEDIUM) — the source policy ignored inheritance

`describe()` reports `protected`, and M-G.1 §6 requires the source DACL to be protected
("no inheritance surprises"), but `assert_source_policy` never read the flag. An
unprotected source tree inherits ACEs from its parent, so a later change higher up the
tree can grant access without the audited directory changing at all. Now enforced via
`require_protected=True`.

### D6 (MEDIUM) — staged files were never audited

`model_staging.verify()` called `assert_staged_private` on the staging root and on each
model *directory* — never on the copied **files**. A file whose own DACL was widened after
the copy would pass every check.

**Significance.** Bounded: integrity is protected by share-mode locks plus digest
re-verification through those same handles, so tampering is still caught. The gap is
**confidentiality** — a widened file DACL would let another principal *read* staged model
bytes undetected.

**Fix.** Each staged file is now audited through `assert_staged_entry_private(...,
require_protected=False)`. The flag is necessary and correct: a file created inside a
protected directory carries that directory's *inherited* (`AI`/`ID`) ACEs rather than a
protected DACL of its own, so requiring `P` on files would reject correctly staged trees.
Owner and principal set are still enforced, which is what catches the actual attack.

---

## 4. Identity and claim findings (D5, D7, D8, O1)

### D5 (MEDIUM) — E1 never observed the broker's live SID

`check_distinct_identities` is documented as "A ≠ B ≠ W from *live* tokens", and the §8
wording is explicit that each test prints the live token SIDs. The implementation observed
only the parent and the worker; the broker's identity came from **configuration**. E1 could
therefore PASS while B's live identity was unverified — including the case where the broker
is in fact running as the parent or the worker.

**Fix.** `observed_broker_sid` was added and is **not** defaulted to the current process
(there is no honest local fallback: the broker runs as a different identity). All three
live SIDs must be observed, pairwise distinct, and equal to their configured values. Absent
observations yield `NOT-QUALIFIED` naming which role is missing.

### D7 (LOW) — a claim exceeded its own evidence, in the register built to prevent that

```python
SecurityClaim("orphan-free-service-restart",
    "A broker crash or SCM restart leaves no orphaned worker process.",
    EvidenceLevel.REAL_SINGLE_ACCOUNT, "M-E/M-G.3",
    "Real kill-on-job-close test; SCM-driven restart not exercised (service not registered).")
```

The statement asserts two things; the evidence string concedes the second was never tested;
the level claims real testing for both. Split into `worker-dies-with-broker`
(`REAL_SINGLE_ACCOUNT` — genuinely proven with a real child process) and
`scm-restart-orphan-free` (`IMPLEMENTED` — service deliberately not registered, §8 item 9
open). `assert_no_claim_exceeds_evidence()` cannot catch this class on its own, because it
compares a level against a *declared* level, not against prose; the audit note in the
source now records why the split exists.

### D8 (HARDENING) — two unknown identities compared as the same identity

`sids_equal("", "")` returned `True`. No current caller can reach it (the observed side
always comes from a live process token), so this is **not** an exploitable defect — it is a
trap for the next caller who compares two unset values and reads "equal" as "authorized".
Empty or missing SIDs are now never equal to anything, including each other.

### O1 (OBSERVATION, no action) — PID-reuse TOCTOU in peer-SID resolution

`PipeConnection.peer_sid()` calls `GetNamedPipeClientProcessId` and then opens that PID to
read its token. Between the two calls the client could exit and Windows could reuse the
PID. I examined this and concluded **no change is warranted**: to pass the check, the
reused PID would have to belong to a process already running as the *allowed* SID — an
attacker who can achieve that already holds the authorized identity. Every other outcome
is a false *rejection*, which is fail-closed. Recording the analysis here so the next
reviewer does not have to redo it, and so the choice is visible rather than accidental.

---

## 5. What the audit confirmed as sound

Not every probe found a defect. These were specifically attacked and held:

- **Handle inheritance.** `PROC_THREAD_ATTRIBUTE_HANDLE_LIST` with `bInheritHandles=TRUE`
  inherits exactly the three listed handles; a handle list with `bInheritHandles=FALSE`
  fails with ERROR 87 rather than inheriting everything.
- **Token-launch ordering.** Credential acquired → logon → buffer cleared → primary-token
  check → logon-token SID checked → suspended spawn → **child process-token SID verified
  before resume** → Job assignment before resume. A validation failure after spawn
  terminates and closes the suspended child. No path falls back to `CreateProcessW` or to
  same-account launch.
- **Credential handling.** Passwords live in a `create_unicode_buffer`, are zeroed with
  `memset`, reuse is blocked after clearing, and nothing reaches argv, environment, IPC
  payloads, logs or exception messages.
- **Peer authentication source.** `verify_peer_sid` reads the peer **process token**, not a
  payload field — M-G.1 §8 item 5's mechanism requirement.
- **Control-pipe DACL.** Built from the *configured parent SID* plus SYSTEM only. The
  broker account deliberately holds no ACE on its own control pipe, and the bounded
  shutdown path uses `CancelSynchronousIo` rather than widening the DACL to let the
  service wake itself. This was the right call and it survived the audit intact.
- **Single lifecycle authority.** The broker remains the sole worker lifecycle authority;
  `service_host.BrokerServiceConfig.validated()` delegates to
  `qualify_cross_account.assert_distinct_identities` instead of duplicating the rule. The
  new evidence module likewise delegates the verdict and is prevented from re-implementing
  it by `test_evidence_module_adds_no_verdict_authority`.
- **Fail-closed staging.** `staged_models` aborts on digest mismatch, inventory mismatch,
  identity mismatch, and now on any ACL finding.

---

## 6. Tests that pass without exercising the claimed property

Part of the brief was to look for tests that pass for the wrong reason. Two were found and
corrected while fixing the defects above:

1. `test_qualified_requires_every_identity_dependent_check` hard-coded the seven-id list,
   so it asserted the *buggy* set and could never have caught D1. It is now driven off
   `REQUIRED_IDENTITY_CHECKS` and additionally proves that dropping, downgrading or failing
   **any single** required check blocks the verdict.
2. `test_staged_private_rejects_unprotected_dacl` (found in the previous session) asserted
   a premise that is false on this OS — `create_private_directory` *always* yields a
   protected DACL. It had been replaced with a positive invariant plus mocked negatives.

A third pattern is worth naming as a standing limitation rather than a defect: the
`[MOCK]`-labelled identity tests synthesise SIDs. They prove the *predicate*, never
isolation. The labels in the test docstrings exist to stop that distinction being lost, and
the four-level evidence vocabulary exists for the same reason.

---

## 7. Regression results

| Suite | Before | After audit fixes | Final (incl. M-H prep) |
| --- | --- | --- | --- |
| Document Pilot + model integrity | 512 passed, 13 skipped | 534 passed, 13 skipped | **544 passed, 13 skipped** |
| Whole repository | 757 passed, 17 skipped, 1 deselected | 779 passed, 17 skipped, 1 deselected | **789 passed, 17 skipped, 1 deselected** |

Both deltas reconcile exactly: **+22** for the audit regression tests in
`tests/test_document_pilot_ocr_audit_fixes.py`, then **+10** for the M-H preparation tests
in `tests/test_document_pilot_ocr_acceptance_evidence.py` (32 total). Skips and the single
pre-existing deselection are unchanged. **Zero regressions.** No assertion was weakened and no test was deleted; five
pre-existing tests were updated to match the now-stricter behaviour (three to supply the
newly required live broker SID, one for the corrected `E5`→`E7` id, one for the renamed
staged-entry audit function), and each change makes its test stricter, not laxer.

---

## 8. Audit verdict

**PASS WITH LIMITATIONS, after fixes.**

The implemented architecture is sound and its hard parts — exact handle inheritance,
token-launch ordering, credential hygiene, single lifecycle authority, bounded shutdown
without DACL widening — are correct and genuinely tested. The defects found were
concentrated in the **verification and reporting layer**: the code whose job is to decide
whether the architecture's guarantees hold. Five of eight were fail-open.

That pattern deserves to be stated plainly in Abhi's package: before this audit, the
Document Pilot's own qualification harness could have reported cross-account isolation as
QUALIFIED on a run that disproved it. The architecture was not the weak point; the evidence
machinery was. It is now the component with the densest negative-test coverage in the
subsystem.

**Unchanged by this audit:** cross-account isolation remains **NOT QUALIFIED**. No
provisioned distinct identities exist on this machine, `APPROVED_MODELS` is still empty, no
real model or OCR run has occurred, and the service is still deliberately not registered.
Every identity-dependent §8 item remains open. The fixes make the harness trustworthy; they
do not and cannot substitute for the distinct-account qualification run.
