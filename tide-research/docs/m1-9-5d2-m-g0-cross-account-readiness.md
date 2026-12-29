# M1.9.5D.2 — M-G.0: Cross-Account Isolation Readiness Review

**Review only. No source, test, account, ACL, service or model change was made. This document is a design and implementation-readiness assessment for M-G; it implements nothing and demonstrates no new security property.** All findings below were verified against the actual code at HEAD `0a471858a76619783dbe658990379681cd4337d0`, not against the milestone documents alone.

---

## 1. Executive verdict: **READY WITH BLOCKERS**

The M-A…M-F primitives needed for cross-account isolation exist and are sound *as primitives*: SID verification via the peer process token, a protected pipe-DACL builder, broker-owned Job Objects with kill-on-job-close, exact restricted handle inheritance, out-of-band bootstrap config, and a fail-closed identity object. **But the one thing that actually creates a cross-account boundary — launching the worker under a different Windows identity than the broker and the parent — is not implemented at all.** The worker today is created with `CreateProcessW` and therefore runs as the broker's own account (verified: [`winspawn.py:187`](../tide/document_pilot/ocr_worker/winspawn.py), no `CreateProcessAsUser`/`CreateProcessWithTokenW`/`LogonUser` anywhere in the tree). Every "isolation" test to date is same-account and proves plumbing only, exactly as the M-E/M-F docs state.

M-G is feasible without weakening M-A…M-F, and most new work is additive. It is blocked on:

- **B1 (decision).** The worker identity mechanism is unresolved: virtual service account (`NT SERVICE\EkosOcr`), a dedicated low-privilege local account, or an AppContainer. Each has different provisioning, token-acquisition and privilege consequences (§2, §9).
- **B2 (privilege).** Launching a process as another identity requires the broker to hold privileges a normal user does not have (`SE_ASSIGNPRIMARYTOKEN`/`SE_INCREASE_QUOTA` for `CreateProcessAsUser`, or `SE_IMPERSONATE` for `CreateProcessWithTokenW`). This forces the broker to be a service (LocalSystem or a privileged service account) and requires elevated provisioning not yet designed.
- **B3 (no production host).** There is no production control-pipe server / service host; the control accept-loop exists only as an M-F test harness around `Broker.serve_control_connection`.
- **B4 (source-ACL + token-acquisition).** Model-source ACLs, staging-base ownership under the worker identity, and the exact token-acquisition path for the chosen worker identity are unspecified.

Until B1–B4 are resolved and the §5 elevated acceptance tests pass on real distinct identities, **no cross-account claim may be made** (§10).

---

## 2. Production identity architecture

Four principals; today **all four collapse to one** (the interactive dev user).

| Principal | Role | Today | Target (recommended) |
|---|---|---|---|
| **A — Parent/app (TIDE)** | Opens sessions on the control pipe; connects to the data pipe; sends images, receives OCR. | interactive user | the TIDE application's own account (interactive user or app service account). **Must be distinct from W.** |
| **B — Broker service** | Owns the Job Object; spawns, supervises and terminates the worker; serves the control pipe. | interactive user | a **service** identity with the privilege to spawn as W and to own Jobs. LocalSystem is simplest and already holds the needed privileges; a dedicated managed service account is the least-privilege alternative but must be granted `SE_ASSIGNPRIMARYTOKEN`/`SE_INCREASE_QUOTA` (or `SE_IMPERSONATE`). |
| **W — OCR worker** | Runs the (future) OCR; reads staged models; creates the data pipe; holds no parent resources. | interactive user | a **distinct low-privilege identity** isolated from both A and B. See options below. |
| **I — Installer/admin** | One-time provisioning: register the service, create/grant W, set source-model ACLs. | n/a | a local administrator, used only at install/upgrade, never at runtime. |

**On `NT SERVICE\EkosOcr`.** A virtual service account is an appropriate, password-less, least-privilege identity **for the principal that is actually registered as a Windows service** — i.e. for the broker **B** if the broker is the service. It is *not* automatically available as the worker **W**'s identity, because a virtual service account's token is normally materialised by the SCM for its own service; spawning an arbitrary child *as* `NT SERVICE\EkosOcr` from a different service is not a supported first-class operation. Using one `NT SERVICE\EkosOcr` for **both** broker and worker would give **no B↔W separation** — the task's explicit warning. Therefore:

- If the broker is the service, `NT SERVICE\EkosOcr` (or `NT SERVICE\<BrokerSvc>`) names **B**, and **W must be a different identity**.
- The worker identity **W** should be one of (decision **B1**):
  1. **Dedicated low-privilege local account** (e.g. `EkosOcrWorker`), launched via `LogonUser(LOGON32_LOGON_BATCH)` + `CreateProcessAsUser`, or `CreateProcessWithLogonW`. Pros: simplest DACL story (a real SID to grant). Cons: password/secret management (mitigate with a machine-generated random password stored in LSA secrets, or a gMSA).
  2. **AppContainer** (`CreateProcessW` + `PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES`). Pros: strongest least-privilege, capability-scoped, no password, per-package SID; isolates W from A and B. Cons: pipe DACLs must grant the package SID; staged-model reads need an explicit grant to the package SID or a capability; more moving parts.
  3. **Its own virtual service account** only if the worker is itself run as a service — rejected: the worker is a broker-spawned child, not a service.

**Recommendation:** broker **B** = service (start with LocalSystem to unblock, move to a managed service account later); worker **W** = dedicated low-privilege local account (option 1) for the first demonstrable cross-account milestone, with AppContainer (option 2) as the hardening follow-up. Parent **A** = the app/user account, asserted by config, verified by SID.

**Least-privilege access matrix (target):**

| Resource | A (parent) | B (broker) | W (worker) | Everyone else |
|---|---|---|---|---|
| Control pipe (`\\.\pipe\ekos-ocr-control`) | connect (FRFW) | create/own | — | deny |
| Data pipe (`\\.\pipe\ekos-ocr-data-<rand>`) | connect (FRFW) | — | create/own | deny |
| Worker process / Job termination | — | terminate (owns handle + Job) | — | deny |
| Staged model copies (worker temp) | — | — | full (owner) | deny (SYSTEM/Admins only) |
| Source model directory | — | — | read+execute | deny write to non-admins |
| Broker logs/temp | B only | own | — | deny |
| Worker logs/temp | — | — | own | deny |

Service SIDs are resolved dynamically with `LookupAccountNameW` (already wrapped as [`win32.account_sid`](../tide/document_pilot/ocr_worker/win32.py)); `NT SERVICE\*` SIDs are deterministic and resolvable before/after service registration. Unauthorized identities are rejected two ways that already exist: pipe DACL (connection refused by the OS) **and** peer-SID verification via the peer process token ([`win32.PipeConnection.verify_peer_sid`](../tide/document_pilot/ocr_worker/win32.py)), which does not depend on the peer's impersonation level.

---

## 3. Windows security and ACL design

### 3.1 Service identity and configuration
- Register the broker as a Windows service (SCM). Identity per B1/B2. Auto-start, failure actions, and a clean stop that calls `Broker.shutdown()` (already implemented, bounded). **New code**: a service host wrapping the existing broker + a control accept-loop (B3).
- The service must enable only the privileges it needs and drop the rest; if run as a managed/dedicated account, grant `SeAssignPrimaryTokenPrivilege` + `SeIncreaseQuotaPrivilege` (for `CreateProcessAsUser`) at install time via `LsaAddAccountRights`.

### 3.2 Named-pipe security descriptors
- **Reuse** [`win32.build_pipe_sddl`](../tide/document_pilot/ocr_worker/win32.py): `D:P` (protected, no inheritance) + `(A;;FRFW;;;<sid>)` per allowed SID + `(A;;FA;;;SY)`. This is already the right shape.
- **Control pipe** created by **B** with `allowed_sids = [A]` (+SYSTEM). Server operations use the creation handle, so B needs no ACE of its own; if B is not SYSTEM, confirm B's ownership gives the needed control (it does). **Change needed**: the production host must create the control pipe with the *real* parent SID from config, not `current_user_sid()`.
- **Data pipe** created by **W** with `allowed_sids = [A]` (+SYSTEM) — already how [`worker_main._open_data_pipe`](../tide/document_pilot/ocr_worker/worker_main.py) calls `NamedPipeListener`, fed by `config.expected_parent_sid`. No code change to the mechanism; the value must be the real A SID.
- **Consideration**: the hardcoded `(A;;FA;;;SY)` SYSTEM ACE is benign but means SYSTEM can always connect; acceptable. If W is an AppContainer, the DACL builder must also accept and emit an AppContainer/package SID ACE — a small, well-scoped change to `build_pipe_sddl` (it currently requires `sid.startswith("S-")`, which AppContainer SIDs satisfy).

### 3.3 Token inspection and impersonation boundaries
- Primary authZ stays the peer **process-token** SID check (SQOS-independent) — do not regress to impersonation-only. **Reuse as-is.**
- [`win32.impersonate_client`](../tide/document_pilot/ocr_worker/win32.py) already reverts in `finally`; keep impersonation strictly secondary and never use an impersonation token to widen access. No change.
- The worker must **not** impersonate the parent to read models or anything else; models load under W's own identity.

### 3.4 Filesystem ACLs
- Staging already writes a protected private tree: `_PRIVATE_SDDL = D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;OW)` ([`model_staging.py:44`](../tide/document_pilot/model_staging.py)) — SYSTEM, Administrators, Owner only, inheritable. When staging runs **under W**, "Owner" = W, so the staged copies are private to W, SYSTEM and Admins. **This is correct for M-G and needs no change**, provided staging actually runs in the worker process (it does: the worker's loader calls `staged_models`).
- **Gap (B4)**: the **source** model directory ACLs are not set by any code. Provisioning must grant **W read+execute** and deny write to non-admins, so W can stage but neither W nor other non-admins can tamper. The staging base (`%TEMP%` of the worker) must resolve to a local NTFS path owned by W (`win_fs.assert_supported_staging_base` already rejects FAT/exFAT/UNC/reparse/ReFS).
- Share-mode locks in staging are **not** a permission boundary (the module says so). Cross-user protection comes from the directory DACL, not the locks.

### 3.5 Job Object lifecycle (cross-account)
- Broker creates the Job, assigns the worker **before resume**, holds the only Job handle, kill-on-job-close + `TerminateJobObject` ([`winjob.py`](../tide/document_pilot/ocr_worker/winjob.py), [`broker.RealWorkerLauncher`](../tide/document_pilot/ocr_worker/broker.py)). Cross-account changes nothing here *provided the broker obtains the worker process handle*, which it does when it is the creator via `CreateProcessAsUser`. `AssignProcessToJobObject`/`TerminateJobObject` need `PROCESS_SET_QUOTA`/`PROCESS_TERMINATE`, which the creator's handle has. **Reuse.**
- `JOB_OBJECT_LIMIT_ACTIVE_PROCESS` stays disabled/unqualified (conhost evidence, M-E). No change.

### 3.6 Secure startup/shutdown/recovery
- Start suspended → assign Job → resume is preserved and is exactly what prevents an un-contained worker. **Reuse.**
- Recovery: on broker (service) crash, kill-on-job-close terminates W — no orphan. On worker crash, the broker watchdog tears down. These hold cross-account because the Job handle lives in the broker process. **Acceptance test required** (§5).

### 3.7 Install / upgrade / rollback
- Installer (I, elevated): create/secure W, grant B its privileges, register the service, set source-model ACLs, resolve and record the A/B/W SIDs into config. Upgrade: stop service (bounded shutdown kills workers), replace binaries, restart. Rollback: re-register prior binaries; identities/ACLs are idempotent. **All new, all elevated, none implemented.**

### 3.8 Launch mechanism — the central new component
`winspawn.spawn_with_handles` must gain a cross-account path. Options mapping to B1:
- `CreateProcessAsUserW` with a token from `LogonUserW(..., LOGON32_LOGON_BATCH, ...)` for a dedicated W account — needs B2 privileges; keeps the existing `STARTUPINFOEXW` + `PROC_THREAD_ATTRIBUTE_HANDLE_LIST` + `CREATE_SUSPENDED` path.
- `CreateProcessWithLogonW` (needs only the W credentials, runs with `SE_IMPERSONATE`) — simpler privileges but **does not accept a handle-list attribute list cleanly** and loads the user profile; must be validated against the exact-inheritance guarantee before use.
- `CreateProcessW` + security-capabilities (AppContainer) — keeps the handle list; pipe/file DACLs must grant the package SID.

Whichever is chosen, the **exact restricted handle inheritance** proven in M-E must be re-verified under the new launch call (a real-child inheritance test, now cross-account).

---

## 4. Threat model

For each: **precondition → existing protection → remaining vulnerability → required mitigation → acceptance test.**

**T1 Unauthorized parent connects to the control pipe.** Pre: a local process opens `\\.\pipe\ekos-ocr-control`. Existing: `serve_control_connection` verifies peer SID against `expected_parent_sid`; same-account only today. Remaining: control pipe currently created with the dev user's SID; any same-account process passes. Mitigation: production host creates the pipe with DACL = [A]+SYSTEM and verifies peer SID = A. Test: a process running as a **different** account fails both the DACL (connect denied) and the SID check.

**T2 Unauthorized process connects to the worker data pipe.** Pre: attacker learns/guesses the random pipe name. Existing: 128-bit random name, `FILE_FLAG_FIRST_PIPE_INSTANCE`, DACL `[expected_parent_sid]`, worker `verify_peer_sid([A])`. Remaining: same-account bypass today. Mitigation: DACL + SID check under distinct identities. Test: a non-A account is refused by DACL and by SID check; A succeeds.

**T3 Parent bypasses broker to terminate the worker.** Pre: parent calls `OpenProcess(PROCESS_TERMINATE)` on W. Existing: broker owns the process/Job handle; parent has no handle. Remaining: **same account today → any same-user process can terminate W.** Mitigation: W runs as a distinct account so A lacks `PROCESS_TERMINATE` access to W's process. Test: as A, `OpenProcess(PROCESS_TERMINATE, worker_pid)` is **denied**; broker terminate still works.

**T4 Worker accesses parent-owned resources.** Pre: compromised W reads A's files/handles/pipes. Existing: W inherits **exactly** the lifecycle + bootstrap handles (M-E, re-proven), holds no A handles; bootstrap config over an inherited pipe (no secrets on argv/disk). Remaining: same account today → W can open A's objects. Mitigation: distinct low-priv W; AppContainer for strongest. Test: as W, attempts to open an A-owned file and the A→broker control pipe are **denied**; the only inherited handles are the three expected.

**T5 Another local user reads/modifies staged models.** Pre: user U on the box. Existing: `_PRIVATE_SDDL` (SYSTEM/Admins/Owner) on staged copies. Remaining: **source** model dir ACLs unset; staging owner is the dev user today. Mitigation: staging runs as W (owner=W); provisioning sets source ACLs (W read, non-admins no write). Test: as U (non-admin), read/modify of both source and staged trees is **denied**; W can read source, stage, and load.

**T6 Pipe squatting / name pre-creation.** Pre: attacker pre-creates the pipe name. Existing: `FILE_FLAG_FIRST_PIPE_INSTANCE` → worker create fails closed if taken; random data-pipe name; control name is well-known but DACL-protected. Remaining: a same-account squatter today; a cross-account squatter cannot create under the protected name once the DACL is enforced at first-instance. Mitigation: keep first-instance; for the control pipe, the service creates it at startup before any client. Test: pre-create the control pipe as a non-B account → broker create still succeeds as owner / the squatter cannot pre-empt a DACL it cannot satisfy; worker data pipe first-instance collision fails closed.

**T7 SID spoofing / wrong identity assumption.** Pre: attacker tries to present a false SID. Existing: SID read from the peer **process token** via the OS, not from any attacker-supplied value; string-SID compared case-insensitively. Remaining: none in the mechanism; risk is **misconfiguration** (wrong expected SID). Mitigation: resolve A/B/W SIDs at install via `LookupAccountNameW`, record them, and fail closed on absence (`BrokerIdentity.__post_init__` already requires `S-` SIDs). Test: a process whose token SID ≠ expected is rejected even if it claims otherwise; absent/blank config refuses to start.

**T8 Privilege escalation via inherited handles.** Pre: W uses an inherited handle to gain more than intended. Existing: handle list is exactly `[lifecycle_read, lifecycle_write, bootstrap_read]`; a sentinel handle is provably excluded (M-E real-child test); bootstrap handle closed after config. Remaining: must re-verify under the new launch API; ensure no extra inheritable handles leak when `bInheritHandles=TRUE` (the launch must keep the handle-list attribute). Mitigation: re-run the exact-inheritance real-child test cross-account; audit that no other handle in the broker is marked inheritable at spawn. Test: cross-account child enumerates handles → exactly the three; sentinel invalid.

**T9 Service restart / orphaned worker.** Pre: broker service crashes or restarts. Existing: kill-on-job-close kills W when the broker process (Job handle holder) dies. Remaining: verify under distinct identities and under SCM-driven restart (new process does not adopt old Jobs). Mitigation: confirm kill-on-job-close across identities; on start, the service adopts no pre-existing workers (none can exist). Test: kill the broker → W dies within a bounded time; restart → zero orphan workers.

**T10 ACL inheritance mistakes.** Pre: a non-protected DACL inherits unintended ACEs. Existing: both pipe (`D:P`) and staging (`D:P...`) DACLs are **protected** (no inheritance). Remaining: new install-time filesystem ACLs (source dir, service dirs) could be mis-set with inheritance. Mitigation: use protected DACLs and explicit ACEs in provisioning; verify effective permissions post-install. Test: effective-access check (e.g. `icacls`/`GetEffectiveRightsFromAcl`) on every provisioned object matches the intended matrix; no stray inherited ACE.

---

## 5. M-G acceptance test plan (real Windows)

Tests must run under **genuinely distinct Windows identities** and never assert isolation from mocked SIDs or same-account runs.

**Group N — no elevation (run as the dev user, assert boundaries that do not need W provisioned):**
- N1: control-pipe and data-pipe DACL **shape** tests — build the SDDL for A/B/W SIDs and assert the ACE set with `ConvertSecurityDescriptorToStringSecurityDescriptorW` round-trips (string compare).
- N2: peer-SID verification unit tests — a connection whose process-token SID ≠ expected is rejected (can be shown same-account by pointing the expected SID at a non-matching well-known SID).
- N3: first-instance squat → worker data-pipe create fails closed (same-account is sufficient to prove the OS behavior).
- N4: config fail-closed — blank/absent A/B/W SIDs refuse to start (`BrokerIdentity`).

**Group E — requires administrative provisioning (distinct accounts/service):**
- E1: **distinct identities** — assert `broker_token_sid ≠ parent_sid ≠ worker_token_sid` from live process tokens.
- E2: **authorized succeeds** — A opens a session and completes a (synthetic) OCR round trip to W.
- E3: **unauthorized control** — a process as account X≠A is refused by the control-pipe DACL and by the SID check (T1).
- E4: **unauthorized data** — X≠A refused on the data pipe by DACL and SID check (T2).
- E5: **no out-of-band kill** — as A, `OpenProcess(PROCESS_TERMINATE, worker_pid)` denied; broker terminate works (T3).
- E6: **worker cannot reach parent** — as W, opening an A-owned file and the A↔broker pipe denied (T4).
- E7: **model ACLs** — as a non-admin U, read/modify of source and staged trees denied; W can stage+load (T5).
- E8: **exact inheritance cross-account** — W enumerates inherited handles → exactly three; sentinel excluded (T8).
- E9: **orphan-free restart** — kill broker → W dies bounded; restart → no orphans (T9).
- E10: **effective-ACL audit** — every provisioned object matches the §2 matrix (T10).

Each E-test must print the three live token SIDs it ran under, so evidence cannot be confused with a same-account run. E-tests are skipped (clearly `DEFERRED`/`REQUIRES-ADMIN`) when provisioning is absent, never silently passed.

---

## 6. Implementation sequence (dependency-ordered)

1. **Decide B1** (worker identity) and **B2** (broker privilege/identity). Blocks everything.
2. **Code — launch**: add a cross-account path to `winspawn` (`CreateProcessAsUserW`/token, or security-capabilities), preserving the handle-list + suspended + Job-before-resume invariants. Add a token-acquisition helper (`LogonUserW` or AppContainer profile/capabilities).
3. **Code — identity wiring**: `BrokerIdentity` already models A/B/W; wire real SIDs from config; replace `dev_same_account()` usage in any production path. Extend `build_pipe_sddl` only if W is an AppContainer.
4. **Code — production host (B3)**: a service host that constructs the broker, creates the control pipe with the real A DACL, runs the accept-loop around `serve_control_connection`, and stops via `shutdown()`.
5. **Automated tests — Group N** (no elevation): land first; keep green.
6. **Provisioning (I, elevated)**: service registration; create/secure W; grant B privileges; set source-model and staging-base ACLs; record SIDs. Scripted + idempotent; rollback path.
7. **Automated tests — Group E** (elevated CI or documented manual): must pass on distinct identities.
8. **Manual verification**: effective-ACL audit; orphan-free restart under SCM.
9. **Documentation**: M-G implementation report with live-SID evidence; update the M-E/M-F "deferred cross-account" notes to point at the proven result.
10. **Only after E1–E10 pass**: revisit real models — `APPROVED_MODELS` population, artifact review (D.1 procedure), and real-OCR enablement are **downstream of** proven isolation, not before it.

**Prerequisite for real OCR:** cross-account isolation (E-group) and source-model ACLs (E7) must be demonstrably in place before any real model is approved or executed, so that a real (potentially large, native-code) model runs only inside a genuinely confined, separately-identified worker.

---

## 7. Privilege and environment prerequisites

- Local administrator for one-time provisioning (service registration, account creation/rights, ACLs).
- Broker service identity holding `SeAssignPrimaryTokenPrivilege` + `SeIncreaseQuotaPrivilege` (CreateProcessAsUser) **or** `SeImpersonatePrivilege` (CreateProcessWithTokenW); LocalSystem has these.
- Local NTFS volume for staging (enforced); worker profile/temp resolvable under W.
- If W is a dedicated account: a managed secret (random machine password in LSA, or a gMSA). If AppContainer: capability/profile setup.
- A test environment where CI (or a tester) can run **elevated** and create throwaway accounts; otherwise E-tests are manual.

---

## 8. Existing implementation findings (source-referenced)

- **No cross-account launch**: [`winspawn.py`](../tide/document_pilot/ocr_worker/winspawn.py) uses `CreateProcessW` (line ~187); grep confirms no `CreateProcessAsUser`/`WithToken`/`LogonUser`/`WithLogon` in `ocr_worker/`. **The isolation gap.**
- **SID verification is sound**: [`win32.PipeConnection.peer_sid`/`verify_peer_sid`](../tide/document_pilot/ocr_worker/win32.py) via `GetNamedPipe{Client,Server}ProcessId` → `OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION)` → `OpenProcessToken(TOKEN_QUERY)` → `TokenUser`; SQOS-independent. Reusable unchanged.
- **DACL builder is the right shape**: [`win32.build_pipe_sddl`](../tide/document_pilot/ocr_worker/win32.py) → `D:P` + `(A;;FRFW;;;sid)`… + `(A;;FA;;;SY)`. Reusable; extend only for AppContainer SIDs.
- **Identity object fails closed**: [`broker.BrokerIdentity`](../tide/document_pilot/ocr_worker/broker.py) requires `S-` SIDs, authorizes the parent on every control message; `dev_same_account()` is explicitly dev-only. Reusable; must be fed real SIDs.
- **Job ownership / kill is correct and account-independent**: [`winjob.JobObject`](../tide/document_pilot/ocr_worker/winjob.py), [`broker.RealWorkerLauncher.launch`](../tide/document_pilot/ocr_worker/broker.py) (create → set limits → assign suspended → resume), `ACTIVE_PROCESS` refused. Reusable.
- **Exact handle inheritance proven (same-account)**: [`broker.RealWorkerLauncher`](../tide/document_pilot/ocr_worker/broker.py) + `winspawn` handle list; M-E real-child sentinel test. Must be **re-proven cross-account** under the new launch call.
- **Bootstrap config off argv/disk**: [`worker_bootstrap.py`](../tide/document_pilot/ocr_worker/worker_bootstrap.py), [`worker_entry.py`](../tide/document_pilot/ocr_worker/worker_entry.py) — nonce/SIDs delivered over an inherited pipe. Reusable.
- **Data pipe created by the worker with the parent SID**: [`worker_main._open_data_pipe`](../tide/document_pilot/ocr_worker/worker_main.py) → `NamedPipeListener(..., allowed_sids=[expected_parent_sid])` + `verify_peer_sid([expected_parent_sid])`. Mechanism reusable; value must be the real A SID.
- **No production control-pipe server**: the accept-loop exists only as an M-F test harness around [`broker.serve_control_connection`](../tide/document_pilot/ocr_worker/broker.py) (see [`tests/test_document_pilot_ocr_parent_engine.py`](../tests/test_document_pilot_ocr_parent_engine.py) `_serve`). **New host required (B3).**
- **Staging DACL is private and protected**: [`model_staging.py:44`](../tide/document_pilot/model_staging.py) `_PRIVATE_SDDL` = SYSTEM/Admins/Owner; share-mode locks are not a permission boundary; base must be local NTFS ([`win_fs.assert_supported_staging_base`](../tide/document_pilot/ocr_worker/win_fs.py)). Correct once staging runs as W; **source-dir ACLs unset (B4)**.
- **Parent integration already fail-closed on peer SID**: [`parent_engine.OcrWorkerSession._ensure_connected`](../tide/document_pilot/ocr_worker/parent_engine.py) verifies the data-pipe peer against the expected worker SID. Reusable; value must be the real W SID.

---

## 9. Unresolved decisions and blockers

- **B1** Worker identity: dedicated local account vs AppContainer vs other. *Recommendation: dedicated low-priv local account first, AppContainer as hardening.* **Owner decision required.**
- **B2** Broker identity/privilege: LocalSystem (fast) vs managed service account (least-priv, needs rights grants). **Owner decision required.**
- **B3** Production service host + control accept-loop: unimplemented.
- **B4** Source-model ACLs, staging-base ownership under W, and the exact token-acquisition path for the chosen W.
- **Open**: whether `CreateProcessWithLogonW` can preserve the exact handle-list inheritance guarantee (needs empirical verification before it is an option).
- **Open**: AppContainer interaction with the fixed `(A;;FA;;;SY)` ACE and with staged-model reads (package SID grant/capability).
- **Open**: secret/credential management for a dedicated W account (LSA secret vs gMSA).

---

## 10. Claims M-G must NOT make until proven

Until the §5 Group-E tests pass on **live, distinct** token SIDs:
- **Do not** claim cross-account isolation, worker sandboxing, or "the parent cannot kill the worker" — same-account tests prove none of these.
- **Do not** claim model files are protected from other local users until E7 (source + staged ACLs) passes as a non-admin.
- **Do not** claim the worker cannot reach parent resources until E6 passes under distinct identities.
- **Do not** claim orphan-free operation across identities until E9 passes under SCM restart.
- **Do not** populate `APPROVED_MODELS` or enable real OCR before isolation (E-group) and source-model ACLs are demonstrably in place.
- **Do not** present a resolved `NT SERVICE\EkosOcr` SID, a built DACL, or a mocked SID as evidence of a boundary — an interface or a string is not a demonstrated boundary.
- **Do not** enable `JOB_OBJECT_LIMIT_ACTIVE_PROCESS` (still unqualified; conhost evidence from M-E).

---

## Review trailer

- **HEAD:** `0a471858a76619783dbe658990379681cd4337d0`  **Branch:** `feature/alen-document-pilot`  **Worktree:** `C:\Users\alena\EKOS-worktrees\pilot`.
- **Worktree status before:** 3 modified tracked files predating this review (`tests/paddleocr_runtime_check.py`, `tests/test_document_pilot_paddleocr.py`, `tide/document_pilot/paddleocr_engine.py`) + 16 untracked entries (M-A…M-F docs/tests/`model_staging.py`/`ocr_worker/`). 19 status lines total.
- **Worktree status after:** unchanged except this one **new** untracked file: `tide-research/docs/m1-9-5d2-m-g0-cross-account-readiness.md`.
- **Files inspected:** `tide/document_pilot/ocr_worker/{broker.py, win32.py, winspawn.py, winjob.py, worker_main.py, worker_config.py, worker_bootstrap.py, worker_entry.py, parent_engine.py, protocol.py, worker_handles.py, win_fs.py}` (directly or via targeted search), `tide/document_pilot/{model_staging.py, ocr.py, paddleocr_engine.py}`, `tests/test_document_pilot_ocr_{broker,parent_engine}.py`, and the M-A…M-F docs.
- **Files created:** this document only. **Files modified:** none.
- **Tests executed:** none (review only).
- **Machine/security changes:** none. No service, account, ACL, model, commit, push, reset, clean, stash or branch change.
- **Environmental limitations:** cross-account behavior could not be observed because no second identity is provisioned and provisioning is out of scope here; all conclusions about distinct-identity behavior are design assertions to be proven by the §5 Group-E tests. (Separately noted from M-F: the whole-repo test run is currently time-dominated by a pre-existing compute-heavy A2 test, unrelated to this review.)
