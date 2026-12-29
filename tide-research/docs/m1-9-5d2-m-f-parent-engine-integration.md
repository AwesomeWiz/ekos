# M1.9.5D.2 — M-F: Parent-Side Engine Integration

**Status: implemented and tested on this Windows 11 development machine as the current (non-elevated) user. The existing Document Pilot OCR seam now runs against a broker-managed, isolated worker over the three-channel architecture, with real channel-3 named-pipe IPC and a real broker-spawned worker child exercised end to end. The approved-model list is empty by design, so the worker backend used here is synthetic — no real OCR, no model download, no real model fingerprints. The broker remains the sole authority for worker lifecycle and termination. Cross-account isolation is NOT established here (M-G). Not a production-readiness claim.**

Module: `tide/document_pilot/ocr_worker/parent_engine.py`.
Tests: `tests/test_document_pilot_ocr_parent_engine.py`.
M-A…M-E are unchanged by M-F. (The M-D doc's superseded `bInheritHandles` note was corrected during M-E and is unchanged here.)

The integration implements the existing contracts; it invents no second worker-management architecture and bypasses nothing:
- **M-B** for every control and data message (envelope, bounds, strict JSON, nonce semantics, framing). No base64 image transport; image bytes are the frame's binary segment.
- **M-C** for transport (named-pipe client, framed send/recv, peer-SID verification, bounded `abort`).
- **M-D** worker runtime is the thing it talks to on channel 3; its request/response contract is unchanged.
- **M-E** broker owns the Job Object, supervises and terminates the worker; the parent only *asks* the broker to open/cancel/close.

---

## 1. Integration architecture — where it plugs in

The existing parent engine seam is `tide.document_pilot.ocr.OCREngine`:

```python
class OCREngine(Protocol):
    name: str; version: str; model_name: str | None; model_version: str | None
    def recognize(self, request: OCRRequest) -> OCRPageResult: ...
```

`OCRAdapter.run(request)` validates the registered inputs, calls `engine.recognize(request)`, runs `validate_result`, and registers the OCR derivative in the multimodal asset repository. **M-F adds one new engine, `BrokerOcrEngine`, that implements `OCREngine` by routing the request to an isolated worker.** Nothing in `ocr.py`, `OCRAdapter`, the result types, geometry mapping, provenance or citation contracts changed — the broker-backed engine is a drop-in that the existing adapter drives unmodified. When OCR is unavailable or fails, the engine raises `ParentEngineError`, which `OCRAdapter` maps to its existing `OCRExecutionError`; the document-processing fallback (OCR is a separate, optional derivative from native PDF text) is therefore preserved and observable, never a silent empty-OCR success.

```
Document Pilot engine            parent_engine (M-F)                 broker (M-E)         worker (M-D)
   OCRAdapter.run(req)
      -> engine.recognize(req) -> BrokerOcrEngine
                                   |-- control client --(ch1)------->  open/cancel/close
                                   |                                    (Job owner, kill)
                                   |-- OcrWorkerSession --(ch3 connect)=========================>  worker data pipe
                                   |     send OCR_REQUEST (+image bytes) ======================>  validate+run(synthetic)
                                   |     recv OCR_RESPONSE  <=====================================  one at a time
      <- OCRPageResult  <----------'
```

---

## 2. Parent → broker session flow (channel 1)

`BrokerControlClient` is the control interface (`open_session`, `cancel`, `close_session`, `ping`). Two implementations, same contract:

- **`InProcessBrokerControlClient(broker, parent_sid)`** — builds the M-B control messages and calls the real `Broker.handle_control(parent_sid, msg)`. This is a legitimate dev/test configuration (parent and broker share a process and account); it still goes through the broker's real parent-SID authorization, model re-validation and lifecycle, so no M-E guarantee is weakened. Being in-process it can also arm the broker's own request-deadline watchdog via `begin_request`/`end_request` (there is no M-B control message for that — see §9).
- **`PipeBrokerControlClient(expected_worker_sid, pipe_name=CONTROL_PIPE_NAME)`** — connects the broker control pipe and does framed request/reply correlated by `request_id`. Optionally verifies the broker's SID on connect. Proves the real cross-process wire path for `ping`/`open_session`/`cancel`/`close`.

`open_session` sends the model set (`{role:{name,fingerprint,version}}`); the broker re-validates it against its approved catalog (a name alone selects nothing) and returns `open_session_ack` carrying `session_id`, `nonce` and the worker's `data_pipe` name. The parent learns nothing else. A capacity rejection comes back as a retryable M-B error and surfaces as `ParentEngineError("broker refused the session (busy)")`.

---

## 3. Direct channel-3 data flow (parent ↔ worker)

`OcrWorkerSession` owns one session's channel-3 connection. On first request it connects to the worker's data pipe with `win32.connect_pipe_client(..., channel=DATA)` and **verifies the data-pipe peer SID** against the expected worker SID (fail closed if it does not match). Image bytes travel as the OCR_REQUEST frame's **binary segment** — never base64 inside JSON, and never through the broker.

Request contract (M-B `OCR_REQUEST`, DATA channel): `session_id` (the session), `request_id` (parent-chosen, unique), `nonce` (the session nonce), payload `{image_sha256, image_len, width, height}`, binary = the image whose length and SHA-256 must match the payload. Image pixel `width`/`height` come from `probe_image_dimensions`, a header-only reader (PNG/JPEG/BMP/GIF) that decodes no pixels and performs no OCR and fails closed on anything it cannot parse — so a request is never sent with fabricated dimensions.

Response contract (M-B `OCR_RESPONSE`, DATA channel): `session_id`, `request_id`, payload `{blocks, lines, diagnostics}` in exactly the shapes `ocr.py` expects. The engine adapts these to `OCRTextBlock`/`OCRLine`/`OCRWord`/`OCRDiagnostic` and returns an `OCRPageResult` stamped with the engine's own name/version, so `OCRAdapter`'s `result.request`/`engine_name`/`engine_version` checks and `validate_result` apply unchanged.

---

## 4. Correlation and validation (fail closed)

Every response is validated before it is exposed to the engine:

- **Session binding** — a frame whose `session_id` is not this session is a protocol violation; the session fails closed.
- **Request correlation** — an `OCR_RESPONSE` is accepted only if its `request_id` equals the single in-flight request. A response carrying a *previously issued* request id is a stale/duplicate result and is dropped (not accepted); a response carrying an *unknown* request id is a violation (fail closed).
- **One in-flight request** — a session refuses a second `submit` while one is active, preventing cross-request association.
- **Document/page association** — the OCR protocol deliberately does not carry document identity; the worker only echoes `session_id`+`request_id`. The parent binds each `request_id` to exactly one `OCRRequest` and, because a response is accepted only when `request_id` and `session_id` match the outstanding request, a result can never be associated with the wrong document, page or request. The worker never sees and cannot influence document identity.
- **Protocol/type/version** — framing, protocol version (`SUPPORTED_VERSIONS`), channel, bounds and JSON strictness are enforced by M-B `decode_message`/`FrameDecoder` on every frame; a bad magic, unsupported version, oversized, truncated or malformed frame raises and the request fails. An `ERROR` for the active request is surfaced as a failure, never as an empty success.

---

## 5. Cancellation and timeout behaviour

`submit` runs the blocking channel-3 read on a dedicated reader thread and waits for completion up to a wall-clock deadline. On deadline:

1. The parent asks the **broker** to cancel the request (`control.cancel`). The broker is the authority — it terminates the worker (M-E bounded teardown).
2. The request id is **abandoned** and the session marked failed, so a late or partial result cannot be accepted afterwards.
3. The terminated worker breaks the pipe, which unblocks the reader thread; the parent joins it (bounded) and closes the connection with `abort()` (no `FlushFileBuffers` against a dead peer).

A successful request leaves the session live for the next request; a timeout, cancellation, worker crash or protocol violation ends the session (the worker is gone), after which the session is closed and unusable and the engine opens a fresh session for the next request. There is no unbounded retry: a single failed request raises; it is not re-sent. Repeated cancel/close is idempotent.

---

## 6. Worker failure and recovery

- **Startup failure / readiness timeout** are the broker's (`open_session` raises → `ParentEngineError`).
- **Worker crash or mid-transfer channel closure** surfaces as `PipeEOF`/`PipeTruncated`/`BrokenPipe` on the reader → the request fails and the session ends.
- **Heartbeat/request-deadline** supervision is the broker's Job + watchdog (M-E); in-process the parent additionally arms `begin_request`/`end_request`.
- **Recovery** is a fresh session on the next `recognize`; no state is carried across a dead worker, and no partial result is ever exposed.

---

## 7. Resource ownership and cleanup

The parent owns only: its control connection and, per session, one channel-3 `PipeConnection`. It never owns the worker process, the Job Object, or any worker handle — those are the broker's. `OcrWorkerSession.close()` is idempotent and bounded: it asks the broker to retire the worker (`close_session`) and `abort()`s the data connection. `BrokerOcrEngine.close()` closes the current session. Because the broker owns the Job with kill-on-job-close, a parent that simply exits cannot orphan a worker — the broker (or the broker's own death) terminates it. No parent-side thread, handle or pipe endpoint is left open after `close`.

---

## 8. Security boundaries

- **Fail closed**: invalid/mismatched session or request ids, wrong data-pipe peer SID, unsupported protocol version, malformed/oversized/truncated frames, and worker-reported errors all raise; none degrade to an empty success.
- **No trust in worker output for paths or model selection**: the response carries only text/geometry/diagnostics; the parent reads no path from it and the worker cannot select a model file (model selection is the broker's validated catalog + M-A staging).
- **No weakening of lower layers**: M-B validation, M-C peer authentication, M-D handle validation and M-E Job supervision are all used as-is.
- **No sensitive detail in errors**: `ParentEngineError` text is generic — no paths, nonces, SIDs or upstream exception text.
- **No output after termination**: once the broker is asked to cancel/close, the request is abandoned and the connection dropped.

---

## 9. Test evidence

Labels: **[REAL-CHILD]** real broker spawns a real worker child; **[REAL-WIN]** real Windows channel-3 pipe IPC to an in-process fully-controllable fake worker (for adversarial frames); **[MOCK]** in-process fake control plane / fake launcher for session and capacity logic; **[DEFERRED]** skipped (needs M-G account).

New suite `tests/test_document_pilot_ocr_parent_engine.py`: **27 passed, 1 deferred-skipped** (`python -m pytest tests/test_document_pilot_ocr_parent_engine.py`, miniconda 3.13 / pytest 9.1.1).

- **Happy paths [REAL-WIN]/[REAL-CHILD]**: successful request/response; `recognize` → `OCRPageResult` that passes the existing `validate_result`; multiple sequential requests on one session; a real broker-spawned worker child round trip with correct correlation, then `close` tears the real worker down (`process.is_running()` → false, `active_sessions` → 0).
- **Data-channel correctness [REAL-WIN]**: wrong request id, wrong session id, truncated frame, bad magic, oversize header, mid-transfer close, worker `ERROR` — each rejected with the session failing closed; a frame split across two writes is reassembled and accepted; a duplicate response is accepted once and its stray replay dropped on the next request.
- **Failure/cancellation/timeout [REAL-WIN]**: bounded request timeout drives a broker cancel; a late result after timeout is rejected and the session is unusable; worker crash during processing fails; repeated cancel/close is idempotent.
- **Security [REAL-WIN]/[MOCK]**: data-pipe peer-SID mismatch rejected; invalid protocol version rejected; engine rejects a digest mismatch *before* sending anything to the worker; `busy` surfaced without a session; a worker error is not turned into an empty success.
- **Control pipe (channel 1)**: in-process control open + capacity BUSY; **[REAL-WIN]** a real control-pipe client round trip (`ping`/`open_session`/`close_session`) driven through the broker's own `serve_control_connection`.

### Real Windows vs mocked

Demonstrated on real Windows IPC: channel-3 framing and transport under truncation/oversize/bad-magic/partial/duplicate conditions; peer-SID verification; a real control-pipe client/server round trip; and a real broker-spawned worker child answering a real OCR_REQUEST with a real OCR_RESPONSE then being terminated by the broker. Mocked (clearly labelled): the fake control plane and fake launcher used to drive capacity/session logic and to inject adversarial data frames deterministically — these establish no OS isolation. The worker OCR backend is synthetic in every path (empty but well-formed geometry); **no real OCR ran and no model was loaded**.

Full regression (task section 8), all with `python -m pytest -q -p no:cacheprovider` on miniconda 3.13 / pytest 9.1.1:

| Suite | Command target | Result |
|---|---|---|
| M-F parent engine | `tests/test_document_pilot_ocr_parent_engine.py` | 27 passed, 1 skipped |
| M-E broker | `tests/test_document_pilot_ocr_broker.py` | 27 passed, 2 skipped |
| M-D worker runtime | `tests/test_document_pilot_ocr_worker_runtime.py` | 31 passed, 2 skipped |
| M-C transport | `tests/test_document_pilot_ocr_transport.py` | 29 passed, 2 skipped |
| M-B protocol | `tests/test_document_pilot_ocr_protocol.py` | 66 passed |
| M-A staging | `tests/test_document_pilot_ocr_worker.py` | 17 passed, 1 skipped |
| D.1 integrity | `tests/test_document_pilot_model_integrity.py` | 44 passed, 1 skipped |
| PaddleOCR adapter | `tests/test_document_pilot_paddleocr.py` | 64 passed |
| All document_pilot + integrity | `tests/ -k "document_pilot or model_integrity"` | **410 passed, 9 skipped** |

No regression in any OCR/document-pilot suite; the M-C/M-D/M-E source edits from earlier milestones remain green. The whole-repository run (`tests/`) reached **96% with zero failures** before the 600 s cap; the unfinished tail is a **pre-existing, unrelated** compute-heavy A2 test (`tests/test_maintenance_a2.py::test_differential_reused_evidence_always_equals_fresh_b0`, which exercises `tide/maintenance.py` and touches no OCR code — it alone did not finish in 300 s on this machine). It is covered by the A2 preservation rule and was not modified; this machine is currently several times slower than the earlier M-E baseline whole-repo run of **629 passed / 12 skipped in 191 s**, to which M-F adds 27 passed / 1 skipped (expected 656 / 13). Every OCR/document-pilot test, and every test the whole-repo run reached, passes.

---

## 10. Deferred (M-G / M-H) and remaining limitations

- **Cross-account isolation (M-G)**: all tests run same-account (dev). The data-channel peer-SID verification and the broker's parent-SID authorization are wired and tested, but they prove plumbing, not a cross-account security boundary. The worker must run as `NT SERVICE\EkosOcr` with distinct SIDs and pipe DACLs before any cross-account claim; the cross-account data-channel test is DEFERRED-skipped.
- **Broker request-deadline over the wire**: `begin_request`/`end_request` are Python methods on the broker, not M-B control messages, so only the in-process control client arms the broker's own request watchdog. The parent-side wall-clock deadline + broker cancel covers the cross-process case; adding a control-channel "request begin/end" message (an M-B change) is deferred.
- **Real OCR / approved models (M-G+)**: the approved-model list is empty and the production model-loading path stays fail-closed; `BrokerOcrEngine` carries synthetic model descriptors only. Real fingerprints, real PaddleOCR in the worker, and RTX 4050 vision qualification are out of scope.
- **Final acceptance (M-H)**: not started.
- **Control-pipe server runner**: M-E provides `serve_control_connection(conn)`; the accept loop that feeds it is deployment/runtime concern (shown as a thin test harness here). A production host/service wiring is M-G.
