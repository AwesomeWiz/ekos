# M1.9.5D.2 — M-D: Isolated OCR Worker

**Status: implemented and tested on this Windows 11 development machine as the current (non-elevated) user. This is the worker runtime only. It spawns no process, owns no Job Object, installs no service, provisions no account and configures no firewall. It never downloads a model or runs real OCR. Resource limits here are advisory; OS enforcement is the broker's job (M-E). Not a production-readiness claim.**

Modules: `tide/document_pilot/ocr_worker/worker_config.py`, `worker_handles.py`, `worker_main.py`.
Tests: `tests/test_document_pilot_ocr_worker_runtime.py` (31 passed, 2 deferred-skipped).
M-A (`win_fs.py`, `model_staging.py`), M-B (`protocol.py`) and M-C (`win32.py`) are unchanged.

The worker implements the existing contracts; it invents no second IPC protocol and bypasses no security mechanism:
- **M-B** for every message (envelope, bounds, strict JSON, nonce semantics).
- **M-C** for transport (named/anonymous pipes, peer-SID verification, framed send/recv).
- **M-A** for model loading (atomic held staging, handle/path identity, locked verify).

## 1. Architecture

One worker serves exactly one session. It is a thin OCR executor, never a broker or parent engine.

```
broker (M-E)                         worker (M-D)                        parent (M-F)
   | --inherit lifecycle handles-->    |                                    |
   | --WORKER_CONFIG (ch2)-------->     | validate config + handles          |
   |                                    | load models via M-A staging        |
   |                                    | create ch3 data pipe (M-C)         |
   | <--WORKER_READY (ch2)---------     | announce ready                     |
   |                                    |          <----connect ch3 data-----|
   | <--WORKER_HEARTBEAT (ch2)-----     |          <----OCR_REQUEST (ch3)-----|
   |                                    | one request at a time              |
   |                                    |          -----OCR_RESPONSE (ch3)-->|
   | <--WORKER_FATAL (ch2) on failure   |                                    |
```

The image bytes travel only on the parent↔worker data channel (channel 3); they never pass through the lifecycle channel or the broker.

## 2. State machine

`STARTING → CONNECTING → LOADING → READY ⇄ PROCESSING → STOPPING → STOPPED`, with any non-terminal state able to go to `FAILED`. Transitions are table-driven (`_TRANSITIONS`); an illegal transition raises `WorkerStateError`. `STOPPED` and `FAILED` are terminal. `WORKER_READY` is sent only on entering `READY`, i.e. after configuration, handle validation, model loading and data-pipe creation all succeed (test: `test_worker_ready_only_after_init`, `test_no_ready_when_init_fails`).

## 3. Startup configuration (`worker_config.py`)

`WorkerStartupConfig` is the out-of-band contract the broker hands the worker at spawn; it is kept strictly separate from untrusted `ocr_request` payloads. It validates and fails closed on any bad field:

| Field | Rule |
| --- | --- |
| `protocol_version` | ∈ `SUPPORTED_VERSIONS` |
| `session_id` | 128-bit lowercase hex (`_SESSION_RE`) |
| `session_nonce` | 256-bit lowercase hex (`_NONCE_RE`) |
| `expected_parent_sid`, `expected_broker_sid` | `S-1-…` SID form |
| `data_pipe_name` | matches the M-B `ekos-ocr-data-<32hex>` pattern |
| `inherited_handles` | exactly the lifecycle read and write ends; no duplicate role or handle value |
| `models` | detection + recognition required, orientation optional; roles ∈ `{detection,recognition,textline_orientation}`; no duplicate role; each a shape-valid `ModelArtifactConfig` |
| `resources` | heartbeat 0.1–300 s; input/dimension/output bounds within OCR/M-B ceilings; exactly one concurrent request |

Model **approval** is a separate explicit step (`assert_models_approved`) so the approval table can be injected. With the shipped (empty) `APPROVED_MODELS`, every real model is refused until an artifact is reviewed (test: `test_unapproved_fingerprint_rejected`). The config never carries an executable path or a model path from IPC; model dirs come only from the startup contract. The module never logs; nonces, SIDs and paths live only in the returned objects.

`validate_worker_config_message` additionally cross-checks the broker's in-band `WORKER_CONFIG` (channel 2) against the startup contract: session id must equal, nonce must bind (constant-time), and `{models, data_pipe}` must be bit-for-bit identical. Any divergence fails closed.

## 4. Inherited-handle discipline (`worker_handles.py`)

The worker accepts only the exact handles the config authorizes and adopts nothing else. For each it checks: the value matches an authorized spec (no stray adoption), the handle is valid (`GetHandleInformation`), and it names a pipe (`GetFileType == FILE_TYPE_PIPE`); it rejects missing, extra, duplicate or mistyped handles (tests: `test_inherited_handles_*`). `HandleRegistry` tracks ownership; `close_all` is idempotent and total, and runs on every exit path (tests: `test_handle_cleanup_on_success`, `test_handle_cleanup_on_failure_path`).

**Proof obligation (deferred to M-E):** a worker-side check cannot prove a handle was inherited *exactly* from the broker and nowhere else, nor prove its granted access by introspection alone. Exact inheritance must be established by the broker spawning with `STARTUPINFOEX` + `PROC_THREAD_ATTRIBUTE_HANDLE_LIST` and `bInheritHandles = FALSE`. The worker exposes the narrow `validate_inherited_handles` interface and this document records the obligation; it does not pretend the check proves inheritance. (Test `test_exact_inheritance_proof` is marked DEFERRED, not passed.)

> **Superseded by M-E:** `bInheritHandles = FALSE` is wrong. Empirically, `FALSE` + a handle list makes `CreateProcessW` fail with ERROR 87; the handle-list attribute is honoured only with **`bInheritHandles = TRUE`**, which then restricts inheritance to exactly the listed handles. See `m1-9-5d2-m-e-broker-job-isolation.md` §3, where the proof obligation is discharged with `TRUE` + the handle list.

## 5. Model loading via M-A staging

Loading goes through an injected `loader(config) -> OcrBackend`. The reference `staged_model_loader` drives the real M-A `staged_models`: it asserts approval, builds `{role: (dir, runtime-file checksums)}`, and constructs the backend **inside** the staging context, while the private copies are verified and write-locked, so the bytes loaded are the bytes verified; the copies are deleted on return. `test_staged_model_loader_uses_real_staging` exercises this over synthetic files (the staged copies are confirmed present during `construct`). The production `construct` wires the existing `paddleocr_engine` adapter to real approved artifacts — an M-E/parent obligation, not exercised here (no approved models; real OCR forbidden). The worker never loads a model by any other route and preserves every D.1/M-A integrity check (fingerprints, role allowlists, exact inventory, locks, atomic held directories, handle/path identity).

## 6. Request / response lifecycle

On channel 3 the worker accepts only `ocr_request` (and ignores a parent-sent `error`); `decode_message` already rejects wrong-channel or malformed frames, which the worker answers with a safe `error` and keeps serving (tests: `test_wrong_channel_message_rejected_by_decode`, `test_serve_loop_answers_protocol_error_with_error_message`). For each request it binds the session id and nonce (constant-time), checks `image_len == len(binary)`, the SHA-256 of the bytes, and the dimension/size bounds, then runs the backend once and returns an `ocr_response` correlated by `request_id`. One request is processed at a time. Malformed, oversized and nonce-mismatched requests are rejected without running the backend (tests 13/14/16). Output is bounded (`_bounded_response`): too many blocks/lines or over-long text yields a safe `error`, never an unbounded response.

## 7. Cancellation semantics

The protocol routes `cancel` to the broker on channel 1; the worker has no in-band cancel message. Cancellation is modelled as a cooperative `CancellationToken` the broker/parent can set:
- **Idle / pre-inference:** observed at the top of the serve loop and before starting inference; the worker stops taking new work or rejects the request without running OCR (tests: `test_cancellation_while_idle_stops_serving`, pre-inference path).
- **During inference:** a PaddleOCR call cannot be interrupted safely, so the worker does **not** claim to interrupt it. It records `cancellation_pending` and still returns the completed response; **broker-side Job termination remains the only hard cancellation of an active inference** (test: `test_cancellation_during_inference_is_pending_not_interrupting`).

## 8. Heartbeat and failure

A dedicated thread sends `worker_heartbeat{seq}` on channel 2 at the configured bounded interval (0.1–300 s), serialized with other lifecycle writes; it stops immediately on shutdown (test: `test_heartbeats_emitted_at_bounded_interval`). On an unrecoverable startup/integrity failure the worker transitions to `FAILED` and emits a safe structured `worker_fatal` (or `error` on the data channel). Error text is free of nonces, SIDs, model paths and tracebacks (test: `test_fatal_message_is_safe_and_leaks_nothing`). It does not continue after an unrecoverable failure and has no unbounded retry or reconnect loop.

## 9. Shutdown

`_shutdown` is idempotent and runs in `finally` on every path: it stops accepting work, stops the heartbeat, joins the acceptor (closing the listener if the parent never arrived), closes the data connection and listener, releases the backend, closes the lifecycle transports, and closes every owned inherited handle. New work is never accepted once stop is requested (tests: `test_graceful_shutdown_is_idempotent_and_releases`, `test_no_new_work_after_stop_requested`, `test_end_to_end_over_real_named_pipe`).

## 10. Resource limits — advisory vs enforced

| Limit | Where |
| --- | --- |
| input bytes, image dimensions, output chars/blocks, heartbeat interval, one-request-at-a-time | **advisory, worker-enforced** (this milestone) |
| JSON/binary frame bounds, depth, strict JSON | **enforced by the M-B protocol** on decode |
| CPU, memory, wall-clock, hard inference cancellation | **M-E only** — broker Job Object + wall-clock supervision; the worker claims no OS boundary |

## 11. PaddleX process-count experiment and evidence

**Why:** before any future Job Object `JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 1`, the broker (M-E) needs evidence of whether PaddleX spawns helper processes. The worker starting as one process proves nothing.

**Environment (exact):** Windows 11 Home 10.0.26300; OCR venv Python 3.11.9; `paddlepaddle` 3.2.2, `paddleocr` 3.8.0, `paddlex` 3.8.0, `psutil` 7.2.2, `numpy` 2.3.5, `opencv-contrib-python` 4.10.0.84.

**Method:** `scratchpad/md/paddlex_proc_probe.py`, run with the venv Python, `-I`, no network, no downloads, no inference. Child processes were counted two independent ways: `psutil.Process().children(recursive=True)` and an independent `ctypes` `CreateToolhelp32Snapshot` walk over `th32ParentProcessID` descendants. Threads via `psutil.num_threads()`.

**Measurements (synthetic, import/symbol phases only):**

| Phase | child procs (psutil) | child procs (toolhelp) | threads |
| --- | --- | --- | --- |
| baseline | 0 | 0 | 8 |
| after `import paddle` | 0 | 0 | 23 |
| after `import paddleocr` | 0 | 0 | 25 |
| `PaddleOCR` symbol present (NOT constructed) | — | — | — |
| **max observed** | **0** | **0** | **25** |

Both enumeration methods agree: **no child process** appeared through import. Thread count rose 8 → 25 — i.e. PaddleX is heavily multi-threaded but, in the phases observable here, single-process. Thread count is not process count.

**NOT measured:** model construction, detection, recognition, orientation classification, text-line orientation and teardown with real inference. These require real approved models and real OCR execution, both forbidden by this milestone, so the phases where PaddleX is most likely to fork dataloader/predictor helpers were not observed.

## 12. Active-process-limit qualification decision

**Verdict: UNQUALIFIED.** The decision rule says that if evidence is incomplete or unavailable the limit is UNQUALIFIED, and that `ACTIVE_PROCESS = 1` must never be set merely because the worker starts as one process. Import/symbol phases show zero helper processes, but construction and inference — the phases that most plausibly spawn helpers — could not be measured here. M-E must not configure `JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 1` on this evidence alone. Qualification requires a controlled run with real approved models that measures process count across construction, every inference variant and teardown, cross-checked by two enumeration mechanisms, in the actual service account.

## 13. M-E integration requirements

1. Spawn the worker with `STARTUPINFOEX` + `PROC_THREAD_ATTRIBUTE_HANDLE_LIST`, **`bInheritHandles = TRUE`** (corrected — see §4 superseded note; `FALSE` fails with ERROR 87), passing exactly the lifecycle (and bootstrap) anonymous-pipe ends, and deliver the `WorkerStartupConfig` out of band. This is what discharges the §4 inheritance proof obligation. (Done in M-E: `winspawn.spawn_with_handles`.)
2. Own the Job Object and perform hard cancellation and wall-clock/CPU/memory enforcement; only then may any inference be “cancelled”.
3. Qualify the active-process limit (§12) before enabling it.
4. Send `WORKER_CONFIG` whose `{models, data_pipe}` matches the startup contract; send `OPEN_SESSION_ACK` to the parent only after receiving `WORKER_READY`, so the parent connects strictly after the worker is accepting.
5. Provision the `NT SERVICE\EkosOcr` account and build the control/data pipe DACLs from the real `{parent, worker}` SIDs.
6. Wire the production `construct` that builds the PaddleOCR-backed `OcrBackend` with real approved artifacts.

## 14. Deferred / outstanding proof obligations

| Item | Why | Verified by |
| --- | --- | --- |
| Exact handle inheritance from the broker | Not provable worker-side | M-E STARTUPINFOEX handle-list spawn |
| Real distinct-parent-SID rejection on the data pipe | Needs a second account; self-SID path is covered by M-C peer-SID tests | Multi-account integration |
| PaddleX helper-process count during construction/inference/teardown | Needs real models + real OCR (forbidden here) | Qualified run under the service account (§12) |
| Hard cancellation of a running inference | Worker cannot interrupt PaddleOCR | M-E Job termination |
| CPU/memory/wall-clock enforcement | OS boundary, not worker-side | M-E Job Object + supervision |

The two deferred tests (`test_exact_inheritance_proof`, `test_real_cross_identity_parent_rejection`) are marked skipped with these reasons and are not reported as passing.
