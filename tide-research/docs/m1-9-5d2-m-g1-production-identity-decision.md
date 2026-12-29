# M1.9.5D.2 — M-G.1: Production Identity Architecture Decision

**Design only. No source, test, account, service, ACL, privilege or model change was made.** This resolves the open identity questions from M-G.0 ([`docs/m1-9-5d2-m-g0-cross-account-readiness.md`](m1-9-5d2-m-g0-cross-account-readiness.md)) and fixes a concrete, implementation-ready production identity architecture for M-G. It does not implement M-G and demonstrates no isolation; a design is not evidence of a boundary.

Verified against code at HEAD `0a471858a76619783dbe658990379681cd4337d0` (not the M-G.0 report alone): the worker is created by `CreateProcessW` with a `STARTUPINFOEXW` + `PROC_THREAD_ATTRIBUTE_HANDLE_LIST` and `bInheritHandles=TRUE` ([`winspawn.py:145-192`](../tide/document_pilot/ocr_worker/winspawn.py)); `lpProcessAttributes`/`lpThreadAttributes` are `None`; there is still no `CreateProcessAsUser`/`WithToken`/`LogonUser` anywhere. The `CreateProcessW` argument list used here is **identical in shape** to `CreateProcessAsUserW` with one extra leading token argument — this is the crux that makes the recommended design a small, additive change.

---

## 1. Recommended architecture and rationale

**Decision: a dedicated low-privilege local Windows account for the worker, launched by the broker service via `LogonUserW(LOGON32_LOGON_BATCH)` → `CreateProcessAsUserW`, with the broker running as a scoped service identity.** (M-G.0 option A, launched by M-G.0 option D's only inheritance-safe mechanism.)

| Principal | Identity | Why |
|---|---|---|
| **A — Parent / TIDE app** | the application's own account (interactive user or app service account) | distinct from W; asserted by config, proven by peer-SID |
| **B — Broker service** | Windows service as **`NT SERVICE\EkosOcrBroker`** (virtual service account), granted `SeAssignPrimaryTokenPrivilege` + `SeIncreaseQuotaPrivilege` (services already hold `SeImpersonatePrivilege`). **LocalSystem is the acceptable fallback** if granting those rights to a virtual account proves awkward at M-G.2. | needs the privilege to launch W as another identity and to own Jobs; a scoped service account is more least-privilege than LocalSystem; this is the correct, intended use of an `NT SERVICE\Ekos*` account |
| **W — OCR worker** | dedicated low-privilege **local account `EkosOcrWorker`** (member of `Users` only; `SeBatchLogonRight` granted; interactive/network/RDP logon denied; random machine-managed password in LSA secrets) | a **real, distinct SID** that DACLs and peer-SID checks can enforce; no profile/seclogon surprises; does not constrain the future native OCR runtime the way AppContainer would |
| **I — Installer / admin** | a local administrator, one-time only | provisioning (service registration, account creation, rights, ACLs, SID recording) |

**Rationale (against the stated priority — demonstrable, least-privilege, maintainable — not maximal sophistication):**
- **Demonstrable.** `EkosOcrWorker` has a distinct token SID, so every M-G.0 threat test (T1–T10) becomes a real, observable cross-account check, with live token SIDs as evidence.
- **Least privilege.** W is an ordinary `Users`-only account with no interactive logon; the broker holds exactly two extra privileges, both only usable to launch/quota a child.
- **Maintainable / low-risk.** `CreateProcessAsUserW` preserves the *entire* existing launch path — `STARTUPINFOEXW`, the handle-list attribute, `CREATE_SUSPENDED`, Job-assign-before-resume — so M-A…M-F guarantees carry over unchanged. The winspawn change is one extra argument plus a token helper.
- **Forward-compatible.** When real OCR arrives, a normal low-priv account runs native PaddleOCR with far less friction than an AppContainer; AppContainer remains a documented hardening follow-up once the boundary is proven and runtime compatibility is assessed.

This explicitly does **not** run broker and worker as the same identity: B = `NT SERVICE\EkosOcrBroker` (or LocalSystem), W = `EkosOcrWorker`. Distinct SIDs, enforceable boundary.

---

## 2. Alternatives considered and rejected

Precise mechanism differences (these are **not** interchangeable):

- **`CreateProcessAsUserW`** — needs `SeAssignPrimaryTokenPrivilege` + `SeIncreaseQuotaPrivilege`; creates the process **in the caller's context**, so it honors `STARTUPINFOEXW` + `PROC_THREAD_ATTRIBUTE_HANDLE_LIST` and inherits the caller's handles exactly as `CreateProcessW` does. **Chosen.**
- **`CreateProcessWithTokenW`** — needs only `SeImpersonatePrivilege`, but creates the process via the **secondary-logon service (seclogon)** in a different context; it does **not** reliably inherit the caller's handles and the handle-list attribute is not honored the same way. **Rejected: breaks M-E exact inherited-handle control.**
- **`CreateProcessWithLogonW`** — credential-based, also via seclogon, loads the user profile; same handle-inheritance limitation. **Rejected for the same reason.**
- **`LogonUserW`** — not a process launcher; it mints a primary token from credentials (`LOGON32_LOGON_BATCH` + `LOGON32_PROVIDER_DEFAULT`). **Used** as the token source feeding `CreateProcessAsUserW`. Note: it **cannot** log on a virtual service account (no password), which is why W must be a real account with a managed password.
- **Restricted tokens (`CreateRestrictedToken`)** — lower privilege / deny-only SIDs, but the **user SID is unchanged**. A restricted token of the broker's own identity is *not* a distinct account: peer-SID checks would still see the broker SID. **Rejected as the identity boundary** (kept as optional defense-in-depth layered on top of W's token).

Architecture alternatives:
- **(B) Separate virtual service accounts for broker *and* worker.** A virtual service account's token is materialized by the SCM for *its own service*; spawning an arbitrary child *as* `NT SERVICE\EkosOcrWorker` from another process is not a supported first-class operation (no password for `LogonUser`; S4U yields an identification/network token unsuitable for `CreateProcessAsUserW`). **Rejected: not viable for this spawned-child launch architecture.**
- **(C) AppContainer / restricted-token worker.** AppContainer gives a distinct package SID with no password and preserves the handle-list; genuinely strong least-privilege. **Rejected for the first qualification** because it complicates pipe DACLs (package SID) and, more importantly, the future native OCR runtime (filesystem/DLL/temp access under AppContainer is heavily restricted). **Kept as the hardening follow-up.**
- **(D) "Broker uses a token-launch mechanism"** — this is the *how*, resolved above to `CreateProcessAsUserW`; `WithTokenW`/`WithLogonW` are rejected (handle inheritance).

---

## 3. Exact principal and SID relationship

- SIDs are resolved at install with `LookupAccountNameW` (already wrapped as [`win32.account_sid`](../tide/document_pilot/ocr_worker/win32.py)) and recorded in broker config; `NT SERVICE\*` SIDs are deterministic.
- `BrokerIdentity(broker_sid=B, expected_parent_sid=A, worker_sid=W)` ([`broker.py`](../tide/document_pilot/ocr_worker/broker.py)) already models exactly these three and fails closed on non-`S-` SIDs. `dev_same_account()` stays dev-only.
- **Invariant to assert at runtime (new):** `A ≠ B ≠ W` as live token SIDs. Config that collapses any two refuses to start.

| Capability | A | B | W |
|---|---|---|---|
| Own the Job Object | — | ✓ | — |
| Create control pipe | — | ✓ | — |
| Connect control pipe | ✓ | — | — |
| Create data pipe | — | — | ✓ |
| Connect data pipe | ✓ | — | — |
| Read model source | — | — | ✓ (read+execute) |
| Modify model source | — | — | ✗ (admins only) |
| Own/modify staged copies | — | — | ✓ (owner) |
| Terminate the worker | ✗ | ✓ | (self) |

---

## 4. Token-launch design and required privileges

Per session, inside the broker's `RealWorkerLauncher` (the existing shape, with a token added):

1. **Mint W's token:** `LogonUserW("EkosOcrWorker", ".", <secret>, LOGON32_LOGON_BATCH, LOGON32_PROVIDER_DEFAULT) → hToken` (primary token). Optional hardening: `CreateRestrictedToken(hToken, …)` to drop unneeded privileges / add restricting SIDs (W SID preserved).
2. **Create suspended as W:** `CreateProcessAsUserW(hToken, NULL, cmd, NULL, NULL, TRUE, EXTENDED_STARTUPINFO_PRESENT|CREATE_SUSPENDED|CREATE_NO_WINDOW, env, cwd, &STARTUPINFOEXW, &pi)` — **identical** to the current `CreateProcessW` call plus `hToken`; the handle-list attribute and suspended-start are unchanged.
3. **Own + contain:** broker holds `pi.hProcess` (full access as creator) → `AssignProcessToJobObject` (Job created by B) → `ResumeThread`.
4. **Validate W's SID (new):** `OpenProcessToken(pi.hProcess, TOKEN_QUERY)` → `GetTokenInformation(TokenUser)` → assert equals the configured W SID **before** treating the worker as live. Fail closed otherwise.
5. **Clean up:** close `hToken` and the broker's child-side handle copies after `CreateProcessAsUserW` returns (as today).

**Required privileges:** the broker holds `SeAssignPrimaryTokenPrivilege` + `SeIncreaseQuotaPrivilege` (for `CreateProcessAsUserW`) — present in LocalSystem, grantable to the `EkosOcrBroker` service via its service required-privileges / `LsaAddAccountRights`. `SeImpersonatePrivilege` (held by services) covers token handling. W needs `SeBatchLogonRight` and must be denied interactive/network logon.

**Worker-SID verification is threefold and all against real tokens:** (a) broker checks the child process token SID == W at launch (step 4); (b) the parent verifies the data-pipe peer SID == W ([`parent_engine.OcrWorkerSession._ensure_connected`](../tide/document_pilot/ocr_worker/parent_engine.py)); (c) the worker verifies the data-pipe client SID == A and the control peer == A ([`worker_main`](../tide/document_pilot/ocr_worker/worker_main.py) / [`broker.serve_control_connection`](../tide/document_pilot/ocr_worker/broker.py)). None uses a mocked or self-asserted SID.

---

## 5. IPC, DACL and handle-inheritance design under this architecture

- **Lifecycle IPC (ch2, anonymous pipes, broker↔worker):** unchanged. Anonymous-pipe handles are confined by **inheritance, not DACL**, and inheritance is **independent of the child's token identity** — `CreateProcessAsUserW` inherits the broker's handles per the handle list regardless of W's SID. **No DuplicateHandle is required**; the three handles (`lifecycle_read`, `lifecycle_write`, `bootstrap_read`) inherit exactly as today and the worker re-validates them under its own identity ([`worker_handles`](../tide/document_pilot/ocr_worker/worker_handles.py)). The bootstrap nonce/SIDs still travel over the inherited pipe, never argv/env/disk.
- **Data pipe (ch3, worker-created):** unchanged mechanism; W creates it with `allowed_sids=[A]` (+SYSTEM) via `build_pipe_sddl` and verifies the client SID == A. Cross-account this now actually excludes everyone but A.
- **Control pipe (ch1, broker-created):** B creates it with `allowed_sids=[A]` (+SYSTEM) and verifies peer == A. **New:** the production host must create it with the real A SID (not `current_user_sid()`); server-side operations use the creation handle, so B needs no ACE of its own.
- **Peer process-token verification:** unchanged and now meaningful — `GetNamedPipe{Client,Server}ProcessId` → `OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION)` → `OpenProcessToken(TOKEN_QUERY)` → `TokenUser` ([`win32.verify_peer_sid`](../tide/document_pilot/ocr_worker/win32.py)); SQOS-independent, so a client cannot evade it by connecting anonymously.
- **Named-pipe DACLs:** reuse [`build_pipe_sddl`](../tide/document_pilot/ocr_worker/win32.py) (`D:P` + `(A;;FRFW;;;sid)` + `(A;;FA;;;SY)`) unchanged; only the SID *values* become the real A SID.
- **Broker remains the sole lifecycle authority:** it owns the Job and the only worker process handle; cross-account, A has no handle to W and (as a different, non-admin account) cannot `OpenProcess(PROCESS_TERMINATE)` on W. Kill-on-job-close still binds W's lifetime to B's process.

**No M-A…M-F guarantee is weakened:** the three-channel separation, M-B validation, M-C peer auth, M-D handle validation, and M-E Job supervision are all reused as-is; the only additions are a token on the launch call and the real SID values.

---

## 6. Filesystem and model-access policy

- **Source model directory:** provisioning grants **W read+execute**, denies write to all non-admins (protected ACEs, no inheritance surprises). W can stage; neither W nor other non-admins can tamper.
- **Staged copies:** created by the worker process (so owner = W) under W's `%TEMP%`, with the existing protected `_PRIVATE_SDDL = D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;OW)` ([`model_staging.py:44`](../tide/document_pilot/model_staging.py)) → SYSTEM, Administrators, Owner(W) only. W may modify its own ephemeral copies (it must, to load); no other non-admin can read or modify them. Base must be local NTFS (`win_fs.assert_supported_staging_base`).
- **Who reads models:** W only. **Who modifies source:** admins only. **Who modifies staged copies:** W (ephemeral, deleted on exit). A never touches model files.
- Share-mode locks in staging are not a permission boundary (the module says so); cross-user protection is the DACL.

---

## 7. Ordered implementation milestones

**M-G.2 — Identity & token-launch.**
- Files: [`winspawn.py`](../tide/document_pilot/ocr_worker/winspawn.py) (add optional `token` → `CreateProcessAsUserW`), [`broker.py`](../tide/document_pilot/ocr_worker/broker.py) `RealWorkerLauncher` (mint/validate/close token), new token helper (`LogonUserW`, optional `CreateRestrictedToken`), config plumbing of real A/B/W SIDs + W credential handle.
- New: secret retrieval for W (LSA secret read); worker-SID post-launch check.
- Tests: real-child **cross-account** exact-inheritance (sentinel excluded) printing distinct A/B/W token SIDs; launch-as-W success; SID-mismatch fail-closed.
- Elevated: provision `EkosOcrWorker` + secret to run the real cross-account tests.
- Acceptance: a real worker runs as W (token SID == configured W, ≠ B, ≠ A); handles inherited exactly; Job assignment/termination still work.
- Failure: `CreateProcessAsUserW` error; W SID ≠ expected; any extra inherited handle.
- Depends on: **secret-management decision** (blocker B-SEC below).

**M-G.3 — Production service host & control-pipe security.**
- Files: new service-host module; reuse [`broker.serve_control_connection`](../tide/document_pilot/ocr_worker/broker.py).
- New: SCM service host; control accept-loop creating the pipe with DACL `[A]`+SYSTEM from config; clean `shutdown()` on stop.
- Tests: Group-N (no elevation) DACL-shape + config fail-closed; service start/stop smoke.
- Elevated: register the broker service as `EkosOcrBroker` (or LocalSystem).
- Acceptance: control pipe rejects non-A by DACL and SID; bounded shutdown kills workers.
- Depends on: M-G.2.

**M-G.4 — Filesystem & model ACL qualification.**
- Files: provisioning scripts (new, out of the Python package); no runtime source change expected beyond config.
- Tests: non-admin user denied read/modify on source and staged trees; W can stage+load (synthetic).
- Elevated: set source ACLs; confirm W temp is local NTFS.
- Acceptance: §6 policy holds under effective-access audit.
- Depends on: M-G.2.

**M-G.5 — Genuine distinct-identity integration tests.**
- Files: new elevated test module (clearly `REQUIRES-ADMIN`).
- Tests: the full §8 matrix with live token SIDs.
- Elevated: all three accounts provisioned.
- Acceptance: every §8 test passes on distinct identities.
- Depends on: M-G.2–M-G.4.

**M-G.6 — Security review & closure.**
- Files: M-G implementation report; update the M-E/M-F "deferred cross-account" notes to cite proven results.
- Acceptance: independent review signs off; no claim exceeds proven evidence.
- Depends on: M-G.5.

**Prerequisite for real OCR:** M-G.5 must pass before `APPROVED_MODELS` is populated or real OCR enabled — a real native model runs only inside a proven, separately-identified, confined worker.

---

## 8. Acceptance tests and required evidence

Each test prints the live token SIDs of the processes it exercises; same-account or mocked-SID runs are not accepted.

1. **Distinct identities:** `A ≠ B ≠ W` from live tokens (`GetTokenInformation`).
2. **Authorized IPC:** A opens a session and completes a synthetic OCR round trip to W.
3. **Unauthorized control:** account X≠A refused on the control pipe by DACL **and** peer-SID.
4. **Unauthorized data:** X≠A refused on the data pipe by DACL **and** peer-SID.
5. **Peer verification source:** the rejecting check reads the peer **process-token** SID (not a payload field).
6. **Worker cannot reach parent:** as W, opening an A-owned file and the A↔broker pipe is denied; inherited handles are exactly the three.
7. **Parent cannot control worker:** as A, `OpenProcess(PROCESS_TERMINATE, worker_pid)` is denied.
8. **Broker can terminate:** broker `TerminateJobObject`/teardown kills W.
9. **No orphans:** kill the broker → W dies bounded; SCM restart → zero orphan workers.
10. **Model policy:** non-admin denied read/modify of source and staged trees; W stages+loads.

---

## 9. Unresolved blockers

- **B-SEC (must resolve at M-G.2 start):** W credential management on a **standalone** (non-domain) Windows box. gMSA/sMSA need a domain, so the realistic choice is a **local `EkosOcrWorker` account with a machine-generated random password stored in an LSA secret** and rotated by the installer/service. Decision + rotation policy required. (If the deployment is domain-joined, a gMSA becomes the preferred, password-less option.)
- **B-BROKER:** confirm a virtual service account (`EkosOcrBroker`) can be granted `SeAssignPrimaryTokenPrivilege`+`SeIncreaseQuotaPrivilege` and launch as W; if awkward, fall back to **LocalSystem** (documented trade-off: simpler, but maximal privilege).
- **Open (non-blocking):** exact `CreateRestrictedToken` scope for W (defense-in-depth); native OCR runtime compatibility with a low-priv account (profile/temp/DLL paths) — to validate before real OCR, downstream of M-G.5.

None of these invalidate the architecture; they are provisioning decisions bounded to M-G.2/M-G.4.

---

## 10. HEAD, branch, worktree changes

- **HEAD:** `0a471858a76619783dbe658990379681cd4337d0`  **Branch:** `feature/alen-document-pilot`  **Worktree:** `C:\Users\alena\EKOS-worktrees\pilot`.
- **Status before:** 20 entries (3 modified tracked files predating M-G — `tests/paddleocr_runtime_check.py`, `tests/test_document_pilot_paddleocr.py`, `tide/document_pilot/paddleocr_engine.py` — plus 17 untracked, incl. the M-A…M-G.0 docs, tests, `model_staging.py`, `ocr_worker/`).
- **Status after:** unchanged except one **new** untracked file: `tide-research/docs/m1-9-5d2-m-g1-production-identity-decision.md`.
- **Files inspected this milestone:** `winspawn.py`, `broker.py`, `win32.py`, `worker_bootstrap.py`, `worker_entry.py`, `worker_handles.py`, `worker_config.py`, `model_staging.py`, `parent_engine.py`, `worker_main.py` (named-pipe creation, peer-SID verification, Job ownership, handle inheritance, control server/client), and the M-G.0 report.
- **Files created:** this document only. **Modified:** none. **Tests executed:** none. **Machine/security changes:** none. No commit, push, reset, clean, stash, or branch switch.

---

## Verdict: **READY FOR M-G.2 IMPLEMENTATION**

The identity architecture is decided and implementable with the existing broker design via a small additive `CreateProcessAsUserW` change that preserves every M-A…M-F guarantee. The one item to settle at the start of M-G.2 is W's credential management (blocker B-SEC); the broker-identity choice has a safe fallback (LocalSystem). **This is a design decision only — it demonstrates no isolation. Cross-account isolation may be claimed only after the §8 distinct-identity tests pass on live, separate Windows token SIDs (M-G.5).**
