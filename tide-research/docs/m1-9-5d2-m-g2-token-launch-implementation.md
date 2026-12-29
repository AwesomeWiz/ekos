# M1.9.5D.2 — M-G.2: Cross-Account Worker Token Launch (code-side)

**Implementation milestone. Code-side only.** This implements the launch mechanism decided in M-G.1 ([`docs/m1-9-5d2-m-g1-production-identity-decision.md`](m1-9-5d2-m-g1-production-identity-decision.md)) — minting a worker token and launching the worker under a *distinct* Windows identity via `CreateProcessAsUserW`, with fail-closed identity validation — **without** performing any privileged machine provisioning (no account creation, no privilege grant, no service install, no LSA-secret write, no ACL change).

**No cross-account isolation is demonstrated here.** Every distinct-SID test in this milestone uses mocked identity APIs; a genuine boundary is only proven by the M-G.5 acceptance tests on *live, separate* Windows token SIDs. Verified against code at HEAD `0a471858a76619783dbe658990379681cd4337d0`.

---

## 1. Pre-implementation inspection

- **HEAD** `0a471858a76619783dbe658990379681cd4337d0`, **branch** `feature/alen-document-pilot`, **worktree** `C:\Users\alena\EKOS-worktrees\pilot`.
- **Worktree before:** 21 status lines — 3 pre-existing modified tracked files (`tests/paddleocr_runtime_check.py`, `tests/test_document_pilot_paddleocr.py`, `tide/document_pilot/paddleocr_engine.py`) and 18 untracked (the M-A…M-G.1 docs, tests, `model_staging.py`, `ocr_worker/`). All preserved.
- **Confirmed in code (not from the reports):** the worker was created by `CreateProcessW` only ([`winspawn.py`](../tide/document_pilot/ocr_worker/winspawn.py)); `RealWorkerLauncher` builds pipes → spawn (suspended) → Job create → `assign` → `resume` → bootstrap over inherited pipe ([`broker.py`](../tide/document_pilot/ocr_worker/broker.py)); `BrokerIdentity` already models A/B/W and fails closed on non-`S-` SIDs; `win32` already does all token/SID work via the peer **process token** (`OpenProcessToken`→`GetTokenInformation(TokenUser)`), `build_pipe_sddl`, `account_sid`, `sids_equal`; `worker_handles` re-validates inherited handles under the worker's own identity.

### Contradiction flagged in M-G.1 (and how this milestone resolves it)
M-G.1 §4 lists the numbered launch steps as **own+contain (assign Job, `ResumeThread`) → then validate W's SID**, yet the same section says validation must happen "before treating the worker as live." The M-G.2 task is explicit: *reject a mismatch **before the worker is resumed***. **This implementation validates the child's process-token SID immediately after the suspended `CreateProcessAsUserW` and before any Job-assign/resume** — strictly safer (no worker code runs before its identity is confirmed) and matching the M-G.2 requirement. This is a deliberate deviation from the M-G.1 §4 step ordering; the end-state invariant ("validate before live, register only after validation + Job assignment") is unchanged.

---

## 2. Implementation design

Three additive changes plus one new module. Each Windows call is injectable so the logic is unit-testable without privilege; defaults are the real APIs.

### 2.1 New: `token_launch.py`
The single authority for *worker identity* on the launch path.

- **`WorkerCredentialProvider`** — narrow interface (`acquire() -> WorkerCredential`). Deliberately minimal so a future **Windows LSA-secret-backed** provider drops in unchanged: read the machine-managed secret at call time, return it in a wipeable buffer, never persist plaintext.
- **`FailClosedCredentialProvider`** — the **explicit production boundary** required by the task. Until a real LSA-backed provider exists, `acquire()` raises `CredentialUnavailable`, so the system can never silently launch the worker under the broker's own account. No insecure plaintext persistence is shipped as a shortcut.
- **`InMemoryCredentialProvider`** — dev/integration-test only (nothing written to disk); for elevated throwaway-account tests at M-G.5. Documented limitation: a Python `str` is immutable and cannot be wiped, so it is copied into a wipeable buffer at `acquire()`.
- **`WorkerCredential`** — holds the password in a `ctypes` unicode buffer; `clear()` zeroes it (idempotent) and blocks reuse. The password reaches only `LogonUserW` — never argv, env, JSON IPC, logs or exception text.
- **`WorkerTokenLauncher`** — same `launch(command_line, inherit_handles, *, suspended, env, cwd)` signature as `winspawn.spawn_with_handles`, returns a suspended `SpawnedProcess`. Orchestrates mint → validate → spawn → validate, fail-closed.

### 2.2 `winspawn.spawn_with_handles(..., token=None)`
Added an optional `token`. With `token is None` the path is **byte-for-byte the pre-M-G.2 `CreateProcessW` behavior**. With a token it calls **`CreateProcessAsUserW`** (advapi32, now bound) with the *identical* argument list plus the leading token. The STARTUPINFOEXW + `PROC_THREAD_ATTRIBUTE_HANDLE_LIST` + `bInheritHandles=TRUE` + `CREATE_SUSPENDED` + flags/env/cwd are shared code **before** the branch, so exact inheritance is preserved across the identity boundary.

### 2.3 `win32.py` token introspection (additive, reuses existing machinery)
- `process_token_sid(process_handle)` — SID of a process from an **already-open handle** (companion to the pid-based `_process_sid`); the broker owns the worker handle, so it validates directly, reusing the existing `_token_sid`.
- `token_user_sid(token_handle)` — public wrapper of `_token_sid`.
- `token_is_primary(token_handle)` — `GetTokenInformation(TokenType) == TokenPrimary`.

### 2.4 `broker.py` wiring (additive, default off)
`RealWorkerLauncher` and `Broker` accept an optional `token_launcher`. When set, `RealWorkerLauncher.launch` calls `token_launcher.launch(...)` in place of `self._spawn(...)`; **everything after (Job create → assign → resume → bootstrap) is unchanged**. When absent (dev / same-account plumbing, every existing test), the `CreateProcessW` path runs exactly as before. There is **no silent fallback**: a configured token launcher that fails raises and the worker is never created under the broker account.

---

## 3. Windows API behavior (as implemented)

- **`LogonUserW(user, domain, password, LOGON32_LOGON_BATCH, LOGON32_PROVIDER_DEFAULT, &hToken)`** mints a **primary** token for the worker account. Batch logon suits a non-interactive service-spawned worker and needs the worker to hold `SeBatchLogonRight`. A virtual service account cannot be logged on this way (no password) — hence W is a real local account (M-G.1 §2).
- **`CreateProcessAsUserW(hToken, …)`** creates the process **in the caller's context** (so the handle-list attribute and inherited handles are honored exactly as `CreateProcessW`). It requires the caller (broker) to hold `SeAssignPrimaryTokenPrivilege` + `SeIncreaseQuotaPrivilege`. This is why `CreateProcessWithTokenW`/`CreateProcessWithLogonW` (seclogon, different context, handle-list not honored the same way) were rejected in M-G.1 and are **not** used.
- **`OpenProcessToken(TOKEN_QUERY)` → `GetTokenInformation(TokenUser / TokenType)`** reads identity from the **OS-held token**, never any payload/attacker value — identical trust basis to the existing peer-SID check.

---

## 4. Token acquisition, validation and launch ordering

`WorkerTokenLauncher.launch`, in order:

1. `cred = provider.acquire()`.
2. `token = LogonUserW(BATCH)` → **`cred.clear()` immediately** (password wiped).
3. Reject if the token is not **primary**.
4. Read the **logon token's** user SID; reject unless well-formed, `!=` broker SID, `==` expected worker SID.
5. `CreateProcessAsUserW` **suspended** under the token (via `spawn_with_handles(..., token=token)`), preserving the exact handle allowlist.
6. Read the **child process-token** SID from the OS-held process handle; reject the same way — **before resume**.
7. Hand the suspended process to the broker; **close the token** (success path).

Cleanup guarantees (every path): the credential buffer is cleared; the logon token is closed on every success *and* failure; if a validation fails *after* the child was created, the suspended child is **terminated and closed** (it was never Job-assigned or resumed).

Then, back in `RealWorkerLauncher.launch` (unchanged): **Job create → `assign` → `resume`**. So the worker is: launched under W → child identity validated → Job-assigned → resumed. The broker registers the session in its lifecycle only after readiness, i.e. after identity validation *and* Job assignment, as required.

**Two independent identity checks, both against real OS tokens:** (a) the minted logon token (step 4) confirms the credential resolved to W; (b) the child process token (step 6) confirms the child actually runs as W. Neither uses a self-asserted or payload SID.

---

## 5. Credential-provider boundary

- Production ships `FailClosedCredentialProvider`: **fails closed** until an LSA-secret-backed provider is implemented and wired. The system never falls back to same-account launch.
- The real provider is a **provisioning-dependent follow-up** (blocker **B-SEC**, below), implementing the same narrow `acquire()`.
- Secrets live only in a wipeable buffer for the duration of the `LogonUserW` call; no plaintext persistence is implemented.

---

## 6. Security guarantees (this milestone)

- **No same-account fallback.** A configured token launcher either launches under a validated, distinct worker token or raises. Verified by test: `spawn` is never called with `token=None` on the token path, and every failure path raises without spawning (or tears the child down).
- **Distinct-identity enforcement in code.** Construction refuses `worker_sid == broker_sid`; both the logon token and the child token are rejected if their SID equals the broker SID or differs from the expected worker SID.
- **Exact handle inheritance preserved.** The handle-list / suspended / flags path is shared with `CreateProcessW`; the Job is still assigned before resume. (Re-proving exact inheritance *cross-account on a real child* is M-G.5.)
- **Broker remains sole lifecycle authority.** Unchanged: the broker owns the Job and the only worker process handle; `teardown`/kill-on-job-close are untouched.
- **No secret leakage.** Password never on argv/env/IPC/logs/exceptions (tested); buffer wiped after logon.

---

## 7. Test evidence

New suite [`tests/test_document_pilot_ocr_token_launch.py`](../tests/test_document_pilot_ocr_token_launch.py): **29 passed, 1 skipped** (the skip is the deferred genuine distinct-account launch, M-G.5).

| Requirement | Test(s) | Label |
|---|---|---|
| Token acquisition success | `test_launch_success_uses_token_closes_it_and_clears_credential` | MOCK |
| Credential-provider failure | `test_credential_provider_failure_fails_closed` | MOCK |
| Logon failure | `test_logon_failure_fails_closed_and_clears_credential` | MOCK |
| Wrong token type | `test_wrong_token_type_rejected_before_spawn` | MOCK |
| Wrong worker SID | `test_wrong_worker_sid_rejected_before_spawn` | MOCK |
| Broker/worker same SID | `..._logon_token_equal_to_broker_sid`, `..._child_token_equal_to_broker_sid`, `test_construction_rejects_same_broker_worker_sid` | MOCK |
| Malformed SID | `test_malformed_logon_sid_rejected`, `test_construction_rejects_malformed_sids` | MOCK |
| No plaintext in args/logs | `test_no_plaintext_password_in_spawn_arguments`, `..._in_error_messages`, `test_credential_clear_zeroes_buffer_and_blocks_reuse` | MOCK |
| `CreateProcessAsUserW` arg construction | `test_spawn_with_token_routes_to_createprocessasuser` | MOCK |
| Exact inherited-handle allowlist | `test_launch_success...` (handles unchanged), `test_real_launcher_routes...` (3 handles) | MOCK |
| Suspended creation | arg-construction test (`CREATE_SUSPENDED`), launcher `suspended is True` | MOCK |
| Job assignment before resume | `test_real_launcher_routes_through_token_launcher_and_assigns_before_resume` | MOCK |
| Identity-mismatch cleanup | `test_child_token_mismatch_terminates_suspended_child` | MOCK |
| Token-handle cleanup | every failure test asserts `closed == [token]` | MOCK |
| Process-handle cleanup | `test_child_token_mismatch...` (terminate+close) | MOCK |
| Startup (spawn) failure cleanup | `test_spawn_failure_closes_token_and_clears_credential` | MOCK |
| No same-account fallback | `test_launch_never_passes_token_none_to_spawn`, `test_spawn_without_token_still_uses_createprocessw` | MOCK |
| Non-privileged real API | `test_real_process_token_sid_matches_current_user`, `test_real_token_is_primary_for_current_process`, `test_real_logon_user_with_bad_credentials_fails_closed` | REAL-WIN |

**Regression (OCR-relevant suites, all green):** token_launch 29/1 · broker 27/2 · parent_engine 27/1 · transport 29/2 · worker 17/1 · worker_runtime 31/2 · protocol 66/0 · model_integrity 44/1 · paddleocr 64/0. Broker/parent/transport counts are **identical to the M-F baseline** — the additive changes broke nothing. (The whole-repo run remains time-dominated by a pre-existing compute-heavy A2 test unrelated to this work, per M-F.)

**Real-API verification performed (non-privileged):** `process_token_sid(GetCurrentProcess())` equals `current_user_sid()`; `token_is_primary` is true for a real primary token; a real `LogonUserW` with bogus credentials fails closed (no token, no account created). These prove the ctypes bindings and the fail-closed path **only** — they are explicitly **not** cross-account evidence.

---

## 8. Remaining provisioning requirements (contract — none performed here)

For a genuine cross-account launch at M-G.5, an elevated installer (never runtime) must ensure:
- **Worker account `EkosOcrWorker` exists** (dedicated, low-privilege, member of `Users` only).
- **`SeBatchLogonRight` granted** to the worker; interactive / network / RDP logon **denied** where deployment-compatible.
- **Broker holds `SeAssignPrimaryTokenPrivilege` + `SeIncreaseQuotaPrivilege`** (present in LocalSystem; grantable to `NT SERVICE\EkosOcrBroker`). Blocker **B-BROKER**.
- **Worker credential retrievable through the approved provider** — a machine-generated random password in a Windows **LSA secret**, rotated by the installer/service (gMSA only if domain-joined). Blocker **B-SEC**: until the LSA-backed provider exists, `FailClosedCredentialProvider` keeps production fail-closed.
- **Worker and broker have distinct, verified SIDs** (resolved at install via `LookupAccountNameW`, recorded in config).

Fail-closed behavior when absent: no credential → `CredentialUnavailable`; missing broker privilege → `CreateProcessAsUserW` fails → `SpawnError`; wrong/collapsed SIDs → `IdentityValidationError`. None launches a worker under the broker account.

---

## 9. Explicitly UNPROVEN cross-account claims

Not demonstrated by this milestone (deferred to M-G.5 live-SID acceptance tests):
- That the worker actually runs under a **different** Windows account than the broker/parent (all distinct-SID tests here are mocked).
- That the parent **cannot** `OpenProcess(PROCESS_TERMINATE)` the worker; that the worker **cannot** reach parent resources; that model/staged-file ACLs exclude other users.
- That exact handle inheritance holds for a **real child across the identity boundary** (proven same-account in M-E; must be re-proven cross-account).
- Anything about `APPROVED_MODELS` / real OCR (remains empty/disabled; downstream of proven isolation).

Per M-G.0 §10: a resolved SID, a built DACL, an interface, or a mocked SID is **not** a demonstrated boundary.

---

## 10. Final report

- **Branch** `feature/alen-document-pilot` · **HEAD** `0a471858a76619783dbe658990379681cd4337d0` (unchanged).
- **Files modified (3, additive):** `tide/document_pilot/ocr_worker/winspawn.py` (optional `token` → `CreateProcessAsUserW`, advapi32 bound), `tide/document_pilot/ocr_worker/win32.py` (`process_token_sid`, `token_user_sid`, `token_is_primary` + two constants), `tide/document_pilot/ocr_worker/broker.py` (optional `token_launcher` on `RealWorkerLauncher`/`Broker`, branch in `launch`). Default behavior unchanged on all three.
- **Files created (2):** `tide/document_pilot/ocr_worker/token_launch.py`, `tests/test_document_pilot_ocr_token_launch.py`, and this document.
- **Tests executed:** the new suite (29 passed / 1 skipped) and the OCR-relevant regression suites (all green; see §7). No whole-repo run (pre-existing A2 time sink, unrelated).
- **Windows API verification:** non-privileged real calls only (§7). No privileged call was made.
- **Real distinct-account launch demonstrated:** **No.** Code-side only; genuine boundary is M-G.5.
- **Remaining blockers:** **B-SEC** (LSA-secret-backed worker credential provider + rotation), **B-BROKER** (confirm broker privilege grant vs. LocalSystem fallback). Both bounded to provisioning; neither invalidates the design.
- **Deviations from M-G.1:** child-token SID validation is performed **before** Job-assign/resume (M-G.1 §4 listed it after resume); flagged in §1 and implemented per the M-G.2 requirement.
- **Preservation:** no commit, push, reset, clean, stash or branch switch; no account/service/ACL/privilege/LSA-secret change; no model change; `APPROVED_MODELS` untouched; `JOB_OBJECT_LIMIT_ACTIVE_PROCESS` still disabled. All pre-existing tracked/untracked files preserved.

---

## Verdict: **PASS WITH LIMITATIONS**

The code-side cross-account token launch is complete and fail-closed: the worker can be launched under a distinct, validated worker identity via `LogonUserW(BATCH)` → `CreateProcessAsUserW`, preserving every M-A…M-F guarantee, with no same-account fallback and no secret leakage. It is **PASS WITH LIMITATIONS** because the remaining behavior is provisioning-dependent (B-SEC, B-BROKER) and **no cross-account isolation is demonstrated** — that requires the M-G.5 acceptance tests on live, distinct Windows token SIDs. Cross-account isolation must not be claimed until then.
