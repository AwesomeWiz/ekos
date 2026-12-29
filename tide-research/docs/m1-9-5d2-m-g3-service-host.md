# M1.9.5D.2 — M-G.3: Production Service Host & Control-Pipe Implementation

**Implementation milestone. Code-side only; no privileged machine change.** This closes M-G.0 blocker **B3** ("no production control-pipe server / service host") by productionizing the control plane that previously existed only inside an M-F test harness. It implements the SCM-shaped host lifecycle, a secure control pipe whose DACL is built from the *configured parent SID*, per-connection serving via the existing `Broker.serve_control_connection`, and correct **bounded** startup / shutdown / failure handling. Verified against code at HEAD `0a471858a76619783dbe658990379681cd4337d0`.

It does **not** install or register a Windows service, create accounts, grant privileges, or change LSA secrets / ACLs / policy, and it demonstrates **no** cross-account isolation — that is M-G.5 with live, distinct SIDs.

---

## 1. Pre-implementation inspection

- **HEAD** `0a471858a76619783dbe658990379681cd4337d0` · **branch** `feature/alen-document-pilot` · **worktree** `C:\Users\alena\EKOS-worktrees\pilot`.
- **Worktree before:** 23 status lines (3 pre-existing modified `paddleocr*` tracked files + 20 untracked: M-A…M-G.2 docs, tests, `model_staging.py`, `ocr_worker/`). All preserved.
- **Reviewed:** M-G.0/G.1/G.2 reports and the code they describe — `broker.serve_control_connection` (verifies peer SID == `expected_parent_sid`, loops, tears down the parent's sessions on disconnect, `abort()`s the connection), `win32.NamedPipeListener` (first-instance, `wait_listening`, synchronous `accept`), `win32.build_pipe_sddl` (`D:P`+ per-SID `FRFW` + SYSTEM), `BrokerIdentity` (fail-closed on non-`S-` SIDs), the M-F `PipeBrokerControlClient` (real parent client), and the M-G.2 `token_launcher` seam on `Broker`.

### Two load-bearing facts verified empirically on this machine (not assumed)
1. **`CancelSynchronousIo` unblocks a pending `ConnectNamedPipe`/`ReadFile`** on the owning thread, returning `ERROR_OPERATION_ABORTED` (995); the listener's `accept()` then closes the pipe-instance handle in its `except`, so **no first-instance handle leaks on restart**. This is the bounded-shutdown primitive (same idiom M-F used for a pending read).
2. **`NT SERVICE\EkosOcrBroker` does NOT resolve** via `LookupAccountNameW` before the service is registered (`SYSTEM` resolves to `S-1-5-18`; the virtual broker name raises). **Consequence:** the host must take the broker SID from provisioning config; it must not — and does not — auto-resolve it. (A design issue I flagged rather than inventing a resolution path.)

No contradiction with M-G.1 was found; M-G.1 §7 M-G.3 (service host + accept-loop creating the pipe with DACL `[A]`+SYSTEM from config + `shutdown()` on stop) is implemented as written.

---

## 2. Implementation

New module **[`service_host.py`](../tide/document_pilot/ocr_worker/service_host.py)**; no other source file changed.

### 2.1 `BrokerServiceConfig`
The identities the host runs with — `parent_sid` (A), `broker_sid` (B), `worker_sid` (W), `service_name`. `validated()` fails closed on any non-`S-` SID and enforces the M-G.1 §3 invariant **A ≠ B ≠ W pairwise** (collapsing any two is refused, so "same identity" can never masquerade as isolation). The broker SID is supplied here (recorded at install), never auto-resolved (see §1 fact 2).

### 2.2 `BrokerServiceHost` — SCM-shaped lifecycle
- **`start()`** (non-blocking): creates the control-pipe listener via a factory whose DACL grants **only the configured parent SID** (+SYSTEM through `build_pipe_sddl`); starts the accept thread; waits for `wait_listening`. If the pipe name can't be claimed it **fails closed** (`request_stop()` + `ServiceHostError`).
- **`run()`** (blocking, SvcDoRun equivalent): `start()` then wait on the stop event.
- **`request_stop()`** (SvcStop equivalent) — **bounded, idempotent**: set stopping → `CancelSynchronousIo` the accept thread → close the listener → join the accept thread → `broker.shutdown()` (authoritative session/Job termination) → `CancelSynchronousIo` + join each control-connection server thread within a deadline.
- **Accept loop:** `accept()` → dispatch to a per-connection daemon thread running `broker.serve_control_connection(conn)`. Persistent accept failures stop the loop after `max_accept_errors` (no spin); concurrent connections above `max_connections` are **aborted** (bounded). Broker stays the sole worker lifecycle authority; the host governs only the control plane.
- **`scm_create_command(binary_path)`**: returns the exact idempotent `sc.exe create … obj= "NT SERVICE\EkosOcrBroker" start= auto` string **for the installer** — it is built, never executed.

### 2.3 Reuse (no duplication, no weakening)
Broker, `BrokerIdentity`, `NamedPipeListener`, `serve_control_connection`, `build_pipe_sddl`, peer process-token SID verification, and the optional M-G.2 `token_launcher` (passed straight through to the `Broker` the host constructs) are all reused unchanged. The only behavioral change vs. the M-F harness: the pipe DACL is built from the **configured parent SID** (not `current_user_sid()` / the broker SID), and shutdown is bounded via `CancelSynchronousIo` instead of an ad-hoc self-connect (which is impossible here by design — the broker account is deliberately not in the control-pipe DACL).

---

## 3. Windows behavior relied upon

- **Control-pipe DACL = `[parent A]` + SYSTEM**, protected (`D:P`, no inheritance). The OS refuses a connect from any account not in the DACL — demonstrated real (a non-granted account's `CreateFileW` is denied). The broker (server) uses the creation handle and needs no ACE of its own.
- **Parent authentication** is two independent layers: the DACL (OS-enforced at connect) and `serve_control_connection`'s `verify_peer_sid([A])` reading the peer **process token** (SQOS-independent). Both are wired; neither trusts a payload field.
- **Bounded shutdown** via `CancelSynchronousIo` (verified, §1). No cross-thread `CloseHandle`-during-pending-I/O (the M-E hazard) and no `FlushFileBuffers` against a stalled client (`abort()` is used on teardown).

---

## 4. Tests and results

New suite **[`tests/test_document_pilot_ocr_service_host.py`](../tests/test_document_pilot_ocr_service_host.py): 14 passed, 1 skipped** (the skip is the deferred distinct-account peer-SID rejection, M-G.5).

| Area | Test | Label |
|---|---|---|
| Config fail-closed (pairwise-distinct, malformed) | `test_config_requires_pairwise_distinct_sids`, `test_config_rejects_malformed_sid` | MOCK |
| Service lifecycle: start → serve → bounded stop | `test_host_start_serve_roundtrip_and_bounded_stop` | REAL-WIN |
| Idempotent stop; double-start rejected | `test_request_stop_is_idempotent`, `test_start_twice_is_rejected` | REAL-WIN |
| **Control-pipe authenticates by configured parent SID** (DACL refuses a non-parent account) | `test_control_pipe_dacl_refuses_non_parent_account` | REAL-WIN |
| Bounded shutdown unblocks an idle connected client (CancelSynchronousIo) | `test_stop_unblocks_idle_connected_client` | REAL-WIN |
| Reconnect handling | `test_sequential_client_reconnect` | REAL-WIN |
| Startup fail-closed when pipe unavailable (stub) | `test_start_fails_closed_when_pipe_cannot_be_created` | MOCK |
| Startup fail-closed on real first-instance collision | `test_start_fails_closed_on_real_first_instance_collision` | REAL-WIN |
| Connection cap refuses excess (bounded) | `test_connection_cap_refuses_excess` | MOCK |
| SCM command built, never executed | `test_scm_create_command_is_built_not_run` | MOCK |
| Distinct-account peer-SID rejection | `test_distinct_account_peer_sid_rejection_is_deferred` | DEFERRED |

**Regression (all green, at prior baselines):** service_host 14/1 · token_launch 29/1 · broker 27/2 · parent_engine 27/1 · transport 29/2 · worker 17/1 · worker_runtime 31/2 · protocol 66/0 · model_integrity 44/1 · paddleocr 64/0. No source file outside this milestone was modified.

**Mocked vs. real:** REAL-WIN tests use real named pipes, a real control client, real DACL enforcement and real `CancelSynchronousIo`. MOCK tests cover deterministic lifecycle/failure logic with injected broker/listener/connection and never establish OS isolation. The single DEFERRED skip is explicit.

---

## 5. Security properties — demonstrated vs. still unproven

**Demonstrated (this milestone, real):**
- The control pipe is created with a protected DACL granting only the **configured parent SID** (+SYSTEM); a local account not in that DACL is **refused by the OS** at connect.
- Startup **fails closed** when the pipe name is already claimed (first-instance collision) — no silent re-use of a squatted name.
- Shutdown is **bounded and idempotent**: a pending accept and idle connected readers are unblocked and joined within a deadline; the broker's sessions/Jobs are terminated; no first-instance handle leaks (restart-safe).
- The broker remains the **sole worker lifecycle authority**; the host adds no second path to spawn or kill workers.

**Still UNPROVEN (deferred to M-G.5 live-SID acceptance tests):**
- That the parent authenticating on the control pipe is a **genuinely different account** than the broker — all REAL tests here run single-account (the parent SID is the dev user; a different parent is shown only via DACL *denial*). The secondary peer-SID rejection of a *connected* wrong account needs a second real account.
- That the broker runs as `NT SERVICE\EkosOcrBroker` with the launch privileges — requires registration/provisioning (not performed).
- Anything cross-account about worker launch, model ACLs, or orphan-free SCM restart (M-G.2/G.4/G.5).
- `APPROVED_MODELS` remains empty; no real OCR executed.

Per M-G.0 §10: a DACL, a resolved SID, or a mocked SID is **not** a demonstrated boundary.

---

## 6. Unresolved blockers & exact manual qualification steps

**Blockers carried forward:** **B-SEC** (LSA-secret-backed worker credential provider, from M-G.2), **B-BROKER** (confirm the virtual broker account can hold `SeAssignPrimaryTokenPrivilege`+`SeIncreaseQuotaPrivilege`, else LocalSystem). New: the broker SID cannot be resolved pre-registration (§1), so provisioning must **record it into config after `sc create`**.

**Manual qualification (elevated installer; none executed here):**
1. `New-LocalUser EkosOcrWorker` (or domain gMSA); grant `SeBatchLogonRight`; deny interactive/network/RDP logon; store the password in an LSA secret.
2. Build the broker binary/host entry; register: `host.scm_create_command(binPath)` → run that `sc.exe create … obj= "NT SERVICE\EkosOcrBroker" start= auto`; set failure actions (restart).
3. Grant the broker service `SeAssignPrimaryTokenPrivilege`+`SeIncreaseQuotaPrivilege` (or run LocalSystem).
4. Resolve A/B/W SIDs with `LookupAccountNameW` **after** registration; write them to the broker config `BrokerServiceConfig`.
5. ACL the model source dir (W read+execute, non-admins no write) — M-G.4.
6. Run the M-G.5 distinct-identity acceptance tests (live token SIDs). Only then may cross-account isolation be claimed and `APPROVED_MODELS` be revisited.

---

## 7. Final report

1. **Verdict:** **PASS WITH LIMITATIONS** — the production control-plane host and secure control pipe are implemented, fail-closed, and verified on real pipes; remaining behavior is provisioning-dependent and cross-account isolation is **not** demonstrated (M-G.5).
2. **Files created (3):** `tide/document_pilot/ocr_worker/service_host.py`, `tests/test_document_pilot_ocr_service_host.py`, this document. **Modified:** none.
3. **Tests:** new suite 14 passed / 1 skipped; full OCR regression green at prior baselines (§4). No whole-repo run (pre-existing A2 compute-heavy time sink, unrelated — per M-F).
4. **Security — demonstrated vs. unproven:** §5.
5. **HEAD / branch / worktree:** HEAD `0a471858a76619783dbe658990379681cd4337d0` (unchanged); branch `feature/alen-document-pilot`; status **before 23 → after 25** lines, the two new top-level entries being `tests/test_document_pilot_ocr_service_host.py` and `docs/m1-9-5d2-m-g3-service-host.md` (`service_host.py` rolls up under the already-untracked `ocr_worker/`). No commit, push, reset, clean, stash or branch switch; no account/service/privilege/LSA/ACL/model change; `APPROVED_MODELS` untouched; `JOB_OBJECT_LIMIT_ACTIVE_PROCESS` still disabled.
6. **Recommended next milestone:** **M-G.4** (filesystem & model-source ACL qualification: W read+execute on source, non-admins no write, staged copies owner=W), then **M-G.5** (genuine distinct-identity acceptance tests on live token SIDs — the first milestone permitted to claim cross-account isolation). M-G.5 depends on provisioning (B-SEC/B-BROKER) and on M-G.2+M-G.3+M-G.4.
