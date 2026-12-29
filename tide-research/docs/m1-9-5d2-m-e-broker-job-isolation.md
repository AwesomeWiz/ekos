# M1.9.5D.2 — M-E: Broker, Job Objects and Worker Lifecycle

**Status: implemented and tested on this Windows 11 development machine as the current (non-elevated) user. The broker demonstrably spawns real child workers with restricted handle inheritance, owns a Windows Job Object per worker, assigns the worker to it, and can terminate the worker on demand and via kill-on-job-close. All cross-account identity enforcement is implemented as an interface and validated same-account only; same-account tests prove plumbing, NOT cross-account isolation. The broker installs no service, provisions no `NT SERVICE\EkosOcr` account, changes no system-wide ACLs, downloads no model and runs no real OCR. Not a production-readiness claim; the production identity wiring (M-G) is a documented prerequisite below.**

Modules: `tide/document_pilot/ocr_worker/broker.py` (main), `winjob.py`, `winspawn.py`, `worker_bootstrap.py`, `worker_entry.py`.
Narrow corrections to earlier milestones (additive, defaults unchanged): `win32.py` (M-C), `worker_main.py` (M-D) — see §10.
Tests: `tests/test_document_pilot_ocr_broker.py` (27 passed, 2 deferred-skipped).
M-A (`win_fs.py`, `model_staging.py`) and M-B (`protocol.py`) are unchanged.

The broker implements the existing contracts; it invents no second IPC protocol, staging path or transport:
- **M-B** for every lifecycle/control message (envelope, bounds, strict JSON, nonce semantics).
- **M-C** for transport (named/anonymous pipes, peer-SID verification, framed send/recv).
- **M-D** worker runtime is the thing the broker launches and supervises; `WorkerStartupConfig` is the M-D contract delivered out of band.

---

## 1. Architecture and trust boundaries

The broker is the **sole authority that terminates workers** and the **owner of each worker's Job Object**. It never sees OCR requests: image bytes travel parent↔worker on the data channel only.

```
parent (TIDE, M-F)            broker (M-E, this doc)                 worker (M-D)
   |                               |                                     |
   | == control pipe (ch1) ======> | authorize parent SID (peer token)   |
   | --OPEN_SESSION-------------->  | create pipes w/ restricted inherit  |
   |                               | spawn worker SUSPENDED              |
   |                               | create+configure+assign Job Object  |
   |                               | resume worker                       |
   |                               | --WORKER_CONFIG (ch2)------------->  | validate, load (M-A), open ch3
   |                               | <--WORKER_READY (ch2)-------------   |
   | <--OPEN_SESSION_ACK----------  | (returns data_pipe name)            |
   | ==================== data pipe (ch3) connect parent<->worker ======> |
   | --OCR_REQUEST (ch3) =========================================>       | one request at a time
   | <========================================= OCR_RESPONSE (ch3) ----   |
   |                               | <--WORKER_HEARTBEAT (ch2)---------   | watchdog tracks liveness
   | --CANCEL / CLOSE (ch1)------>  | bounded grace -> terminate Job      |
   |                               | <--WORKER_FATAL (ch2) on failure     |
```

Three channels (M-B `Channel`): **ch1 CONTROL** parent↔broker (`\\.\pipe\ekos-ocr-control`); **ch2 LIFECYCLE** broker↔worker (anonymous pipes, inherited); **ch3 DATA** parent↔worker (worker-created named pipe `\\.\pipe\ekos-ocr-data-<rand>`). The broker holds neither end of ch3.

Key invariant: **the broker's possession of the Job handle, plus kill-on-job-close, means a worker cannot outlive the broker.** If the broker process dies for any reason, the OS closes its Job handle and terminates the worker subtree.

---

## 2. Session registry and capacity

`Broker` holds `_sessions: {session_id -> Session}` and `_by_parent: {parent_sid -> {session_id}}` under a single `RLock`. Caps (`BrokerLimits`):

| limit | default | meaning |
|---|---|---|
| `max_sessions_global` | 8 | total live workers |
| `max_sessions_per_parent` | 2 | live workers for one parent SID |
| `readiness_timeout_s` | 30 | spawn → WORKER_READY |
| `heartbeat_timeout_s` | 10 | max silence once READY/SERVE |
| `request_deadline_s` | 120 | wall-clock per OCR request (M-F hook) |
| `cancel_grace_s` | 2 | voluntary-exit grace before forced kill |
| `watchdog_interval_s` | 0.25 | supervision poll period |
| `shutdown_timeout_s` | 10 | watchdog join on shutdown |
| `process_memory_bytes` | 2 GiB | per-process commit cap (Job) |
| `job_memory_bytes` | 3 GiB | whole-Job commit cap (Job) |
| `cpu_rate_percent` | 80 | CPU rate hard cap (Job), or `None` |

Exceeding a cap raises `BrokerBusy`, which `_on_open_session` surfaces as a **retryable** M-B `INVALID_STATE` error ("broker is at capacity (BUSY)"). A session is registered in both maps only *after* it reaches READY without a fatal; a session that fails during bring-up is never visible to capacity accounting.

`SessionState` transitions: `CREATE → START → (ASSIGN_JOB/CONNECT) → LOAD → READY → SERVE → RETIRING → RETIRED` (or `→ FAILED` when a fatal was recorded). States are advisory labels for diagnostics; the authoritative gates are `ready_event`, `fatal`, `_torn` and the Job.

---

## 3. Process creation and handle inheritance (`winspawn.py`)

`spawn_with_handles(command_line, inherit_handles, *, suspended, env, cwd) -> SpawnedProcess` creates the worker with **exact** handle inheritance:

- `STARTUPINFOEXW` (112 bytes) carrying a `PROC_THREAD_ATTRIBUTE_LIST` built by `InitializeProcThreadAttributeList` / `UpdateProcThreadAttribute` / `DeleteProcThreadAttributeList`.
- Attribute `PROC_THREAD_ATTRIBUTE_HANDLE_LIST = 0x00020002` holds the exact array of handles the child may inherit.
- `dwCreationFlags = EXTENDED_STARTUPINFO_PRESENT (0x00080000) | CREATE_SUSPENDED (0x4) | CREATE_NO_WINDOW (0x08000000)`.
- **`bInheritHandles = TRUE`.**

### Correction to the M-D document (authoritative)

The M-D doc (`m1-9-5d2-m-d-isolated-worker.md`, §4 and §9 step 1) states the broker will spawn with **`bInheritHandles = FALSE`** plus a handle list. **That is wrong and is superseded here.** Empirically on this machine:

- `bInheritHandles = TRUE` + a `PROC_THREAD_ATTRIBUTE_HANDLE_LIST` inherits **exactly** the listed handles and nothing else — verified by a real child enumerating its handles (listed handles valid; a deliberately-excluded *sentinel* handle invalid in the child).
- `bInheritHandles = FALSE` + a handle list makes `CreateProcessW` fail with **ERROR 87 (ERROR_INVALID_PARAMETER)**. The handle-list attribute is only honoured when inheritance is enabled; `TRUE` + the list is precisely what *restricts* inheritance to the list (it does not open inheritance up).

So the exact-inheritance proof obligation the M-D doc deferred to M-E is discharged by `TRUE` + handle list, not by `FALSE`. The M-D worker-side `validate_inherited_handles` interface is unchanged and complementary: the broker guarantees exactness at spawn; the worker fails closed if an expected handle is missing or of the wrong kind.

`SpawnedProcess` exposes `resume`, `is_running`, `exit_code`, `wait(ms)`, `terminate(code)`, `close`, and `pid`. `set_inheritable(handle, inheritable)` toggles `HANDLE_FLAG_INHERIT` on a specific end.

### Per-session handle plumbing (`RealWorkerLauncher.launch`)

Three anonymous pipes, each with exactly one inheritable end:

| pipe | inheritable end (child) | broker keeps | purpose |
|---|---|---|---|
| `b2w` | **read** | write | broker → worker lifecycle (ch2 send) |
| `w2b` | **write** | read | worker → broker lifecycle (ch2 recv) |
| `bootp` | **read** | write | one-shot startup-config delivery |

The handle list passed to `CreateProcessW` is exactly `[b2w.read, w2b.write, bootp.read]`. Immediately after `resume()`, the broker **closes its copies of the child-side ends** (`b2w.close_read()`, `w2b.close_write()`, and `bootp.close_write()` after the config is written) so that (a) the broker holds only the ends it will use, and (b) EOF semantics are correct — when the worker dies, the broker's `recv` sees EOF because no stray write handle to `w2b` remains open.

---

## 4. Startup config delivered out of band (`worker_bootstrap.py`)

The `WorkerStartupConfig` (M-D) — which carries the session nonce, expected parent/broker SIDs, data-pipe name, inherited-handle specs and model set — is delivered over the inherited **bootstrap pipe**, never via argv, environment or disk. Rationale: the nonce is a shared secret; the process command line and environment are observable by other processes on the machine, and a temp file would persist it. The command line carries only `--bootstrap <handle>`.

`encode_config(config, *, mode, sentinel_handle=None) -> bytes` / `decode_config(bytes) -> (WorkerStartupConfig, extras)` serialize as bounded (256 KiB) JSON. `write_bootstrap(handle, payload)` / `read_bootstrap(handle) -> bytes` use a 4-byte big-endian length prefix over raw `WriteFile`/`ReadFile`.

`worker_entry.py` is the child `main()`: it inserts the repo root (`parents[3]`) on `sys.path`, reads its config from the bootstrap handle, and runs one of two **dev/test-only** modes — `probe` (reports handle/sentinel/role validity then blocks until the broker or the Job ends it) and `serve-dev` (runs the real M-D `OcrWorker` with a synthetic backend returning empty geometry; no real OCR). Exit codes: 2 bad args, 3 serve failure, 4 bootstrap error, 5 unknown mode.

---

## 5. Job Objects and resource enforcement (`winjob.py`)

Each session gets a fresh `JobObject`, created by the broker, configured, then assigned the suspended worker's process handle *before* resume so the worker can never run un-contained.

Verified struct layouts (this machine, 64-bit): `JOBOBJECT_EXTENDED_LIMIT_INFORMATION` = 144 bytes, `JOBOBJECT_BASIC_LIMIT_INFORMATION` = 64, `JOBOBJECT_BASIC_ACCOUNTING_INFORMATION` = 48. Info classes: `JobObjectExtendedLimitInformation` = 9, `JobObjectBasicAccountingInformation` = 1, `JobObjectCpuRateControlInformation` = 15.

`set_limits(kill_on_close, process_memory_bytes, job_memory_bytes, cpu_rate_percent, active_process=None)`:

- `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE (0x2000)` — closing the last Job handle kills the whole subtree. **This is the backstop that ties worker lifetime to broker lifetime.**
- `JOB_OBJECT_LIMIT_PROCESS_MEMORY (0x100)` / `JOB_OBJECT_LIMIT_JOB_MEMORY (0x200)` — commit caps.
- CPU rate control: `JOB_OBJECT_CPU_RATE_CONTROL_ENABLE (0x1) | JOB_OBJECT_CPU_RATE_CONTROL_HARD_CAP (0x4)`, rate in 0.01% units (80% → 8000).
- **`active_process` is refused**: passing anything non-`None` raises `JobError`. `JOB_OBJECT_LIMIT_ACTIVE_PROCESS (0x8)` is never set — see §11.

`accounting() -> (active, total, terminated)` reads `BasicAccounting`. `terminate(exit_code)` calls `TerminateJobObject` (the authoritative, immediate, pipe-independent kill). `close()` closes the handle (and, with kill-on-close set, kills the subtree). `limit_flags` / `active_process_limit_enabled` are introspection helpers used by tests.

**Resource-limit honesty:** the CPU rate cap is a *scheduling* cap, not a wall-clock deadline. Wall-clock bounds (readiness, heartbeat, request deadline) are enforced separately by the broker watchdog (§6). The Job's memory limits are OS-enforced; the request deadline is broker-enforced. The M-D `ResourceConfig` values the worker reads are advisory to the worker; the Job is where OS enforcement actually happens.

---

## 6. Supervision: readiness, heartbeat, deadlines (watchdog)

A daemon watchdog thread polls every `watchdog_interval_s`. For each live session (`_watchdog_check`):

1. **Unexpected exit** — `process.is_running()` is false → `teardown(reason="unexpected worker exit")`.
2. **Heartbeat timeout** — once READY/SERVE, `now - last_heartbeat > heartbeat_timeout_s` → teardown.
3. **Request deadline** — if a request is active and `now > request_deadline` → teardown (wall-clock, not CPU time).

Readiness is enforced inline in `start_session`: after bring-up it waits `ready_event` up to `readiness_timeout_s`; a timeout or a `fatal` recorded during startup tears the session down and raises `BrokerError`. The lifecycle reader thread (`_start_reader` → `_on_lifecycle`) updates `ready_event`, `last_heartbeat` and `fatal` from WORKER_READY / WORKER_HEARTBEAT / WORKER_FATAL. A WORKER_FATAL triggers teardown directly from the reader thread (§10 covers the self-join guard).

### Request hooks for M-F

`begin_request(session_id, request_id, deadline_s=None)` / `end_request(...)` are the hooks M-F's dispatch wires to the data channel. `begin_request` enforces **one active request per worker** (a second concurrent request raises `BrokerError`) and arms the wall-clock deadline. The broker does not read request/response bodies; it only tracks that a request is outstanding and when it must be declared overdue.

---

## 7. Cancellation and crash handling

`cancel_request(session_id, target)` gives the worker a bounded voluntary-exit grace (`cancel_grace_s`): it polls `process.is_running()` and returns early if the worker exits, then unconditionally calls `teardown`. There is no unbounded wait on a cooperative worker — the forced kill always follows the grace.

**Partial results are impossible after termination.** OCR responses flow parent↔worker on ch3; the broker never forwards a half-built response. Teardown terminates the Job, which kills the worker mid-flight; the parent sees its ch3 connection drop, not a truncated/der partial OCR_RESPONSE from the broker. A regression test asserts the broker produces no response payload across a termination.

A worker crash is just "unexpected exit" to the watchdog (case 1 above) and is torn down identically; a worker that reports WORKER_FATAL during startup fails `start_session` with the session never registered.

---

## 8. Teardown and shutdown (bounded, idempotent)

`teardown(session)` is idempotent (guarded by `_torn` under the session lock) and strictly bounded. Order matters:

1. **`job.terminate(1)`** first — the authoritative kill. It does not wait on any pipe draining, so a stalled worker or parent cannot block teardown. Terminating the Job closes the worker's write end, which unblocks any pending `ReadFile` on the broker's lifecycle reader.
2. `process.wait(cancel_grace_s)` — reap.
3. `reader.join(timeout=2)` — **skipped if teardown runs on the reader thread itself** (§10).
4. Close lifecycle transports, then the anonymous pipes.
5. `job.close()` — kill-on-close backstop.
6. `process.close()`, unregister from `_sessions`/`_by_parent`.

`teardown_parent(parent_sid)` tears down every session for a parent. `serve_control_connection(conn)` verifies the peer SID, loops `recv`/dispatch, and in its `finally` tears down the parent's sessions and calls **`conn.abort()`** (bounded close that skips `FlushFileBuffers`, never blocking on a stalled parent — see §10). `shutdown()` sets `_shutting_down` (new sessions refused), stops and joins the watchdog, and tears down all remaining sessions.

---

## 9. Identity boundary (`BrokerIdentity`) — fail closed

```
BrokerIdentity(broker_sid, expected_parent_sid, worker_sid, dev_mode=False)
```

- Construction validates all three SIDs (`startswith("S-")`); a missing/invalid SID raises `BrokerError` — **fail closed**. There is no implicit "allow anyone".
- `authorize_parent(parent_sid)` is called on **every** control message and at `start_session`; a mismatch (M-C `sids_equal`) rejects with M-B `INVALID_STATE` and no session is created.
- The control server verifies the connecting peer's SID (M-C `verify_peer_sid`) against `expected_parent_sid` *before* dispatching anything; an unauthorized peer gets `conn.abort()` and no dialogue.
- `worker_sid` is the identity workers are expected to run as in production (resolved from the dedicated virtual service account `NT SERVICE\EkosOcr`, provisioned in M-G).

**Dev mode is explicitly separate.** `BrokerIdentity.dev_same_account()` sets all three SIDs to the current interactive user and `dev_mode=True`. This exercises the authorization *plumbing* and the full spawn/Job/lifecycle path, but it runs broker, parent and worker as the **same account** and therefore **proves no cross-account isolation property** — no token restriction, no separate-desktop, no ACL boundary is demonstrated. The interactive user's SID is **never** hardcoded as a production identity. The cross-account test is present but marked DEFERRED (requires the M-G service account), not passed.

---

## 10. Narrow corrections to M-C and M-D (demonstrated defects only)

Both changes are additive; existing default behaviour is unchanged, and each has a regression test.

**M-C `win32.py` — bounded teardown and a listening race.**
- *Defect:* `PipeConnection` teardown always called `FlushFileBuffers` before `DisconnectNamedPipe`. `FlushFileBuffers` **blocks until the peer drains the pipe**, so tearing down a connection to a *stalled* parent/worker could hang the broker's teardown — exactly the thing teardown must never do. *Fix:* `disconnect`/`close` take `flush: bool = True` (default unchanged, graceful close still flushes), and a new `abort()` = `close(flush=False)` gives a bounded teardown. The broker uses `conn.abort()` in all control teardown paths. Regression tests: abort returns promptly against a stalled client; graceful close still flushes buffered bytes.
- *Defect:* a parent could be told a worker was READY and try to connect before the worker's data-pipe *instance* existed ("pipe server is not listening"), a race between the acceptor thread and the READY announcement. *Fix:* `NamedPipeListener` gained a `_listening` event + `wait_listening(timeout)`, set the instant the pending instance exists.

**M-D `worker_main.py` — READY must follow the data pipe existing.**
- *Defect (demonstrated in the real end-to-end smoke):* the worker announced WORKER_READY before `NamedPipeListener.accept()` had created the first data-pipe instance, so a prompt parent `connect` raized "pipe server is not listening". *Fix:* `run()` now calls `_wait_data_listening()` between opening the data pipe and announcing READY; it waits on `listener.wait_listening(heartbeat_interval + 5)` (guarded by `hasattr`, so fake listeners without the method are unaffected) and raises `_FatalWorkerError` if the acceptor already errored.

**M-E `broker.py` — reader-thread self-join.**
- *Defect:* a WORKER_FATAL drives `teardown` from inside the lifecycle reader thread; `reader.join()` then raised `RuntimeError: cannot join current thread` (caught by the thread wrapper, so benign, but it aborted the rest of that thread's unwind and emitted a warning). *Fix:* teardown skips the join when `session.reader is threading.current_thread()`; the Job terminate earlier in teardown has already unblocked that thread's `ReadFile`, and the thread unwinds cleanly on return.

---

## 11. PaddleX active-process count: UNQUALIFIED (and why `ACTIVE_PROCESS` stays off)

M-D reported PaddleX's process count as **UNQUALIFIED** — it could not be established that a loaded PaddleOCR worker is exactly one process. M-E does **not** re-qualify it (inferring a count from import tests is not a qualification) and therefore **does not** set `JOB_OBJECT_LIMIT_ACTIVE_PROCESS`.

This is reinforced by direct evidence on this machine: a spawned worker subtree is already **more than one process** independent of PaddleX, because Windows attaches a **`conhost.exe`** console host to the worker. A probe (`who.py`) confirmed the Job's `active` accounting was 2 (worker python + conhost) for a trivial child. So capping active processes at 1 would be *actively wrong* — it would kill a correct worker. `winjob.set_limits` refuses an `active_process` argument outright. Containment of the subtree is still total via the Job + kill-on-close/terminate, which act on **all** processes in the Job regardless of count.

---

## 12. Real-Windows test evidence (not mocked)

The suite separates mocked session-logic tests from tests that spawn a **real child** and create a **real Job Object** on this machine:

- **Restricted inheritance:** a real child reports the intended lifecycle/bootstrap handles valid and a deliberately-excluded sentinel handle invalid — exact inheritance, demonstrated end to end.
- **Fail-closed on missing handle:** a worker launched without an expected handle fails closed.
- **Broker-side cleanup:** after launch the broker no longer holds the child-side handle copies (correct EOF semantics).
- **Job kill-on-close:** closing the only Job handle terminates a real child; **`terminate`** kills it immediately; **active-process limit is refused** by `set_limits`.
- **End-to-end round trip:** a real broker spawns a real worker, assigns it to a Job, reaches READY, the parent connects to the real ch3 data pipe, an OCR_REQUEST is answered with a correlated OCR_RESPONSE (synthetic backend, no real OCR), and teardown kills the worker (verified `is_running()` → false, session count → 0). Kill-on-job-close independently verified.

A green **mocked** suite alone was explicitly treated as insufficient; the above are the demonstrable-isolation tests.

Two tests are **DEFERRED-skipped**, not passed: cross-account isolation (needs the M-G `NT SERVICE\EkosOcr` account) and admin-only memory-limit kill (needs elevation).

---

## 13. M-G integration prerequisites (handoff)

For production isolation the following must be supplied by M-G and are *not* claimed here:
1. The dedicated virtual service account `NT SERVICE\EkosOcr`, its SID resolved into `BrokerIdentity.worker_sid`, and the worker actually launched **as that account** (token / `CreateProcessAsUser`-class mechanism) — the current launcher spawns as the broker's own account.
2. Real `expected_parent_sid` (TIDE) and `broker_sid` wiring, replacing `dev_same_account()`.
3. ACLs on the control and data pipes scoped to those SIDs.
4. Re-run of the DEFERRED cross-account inheritance/isolation tests under the real accounts.

Until then, `dev_mode` is the only tested identity configuration and proves plumbing only.

---

## 14. Outstanding risks / known limitations

- Cross-account isolation is **unproven** (deferred to M-G). Same-account dev mode must not be read as a security result.
- PaddleX process count remains **UNQUALIFIED**; `ACTIVE_PROCESS` deliberately unused.
- Memory-limit *kill* behaviour under real pressure is not exercised in CI (admin/elevation-dependent); the limits are set and readable, the kill path is OS-provided.
- The data channel (ch3) correctness beyond the synthetic round trip is M-F's responsibility; the broker's deadline/one-request-at-a-time hooks are present but wired by M-F.
- No service installation, firewall, or system-ACL change is performed by M-E (by scope).
