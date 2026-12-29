# Review Package — Abhishikth: Application Integration Review of M1.9.5D.2 (Document Pilot)

**Requested of:** Abhishikth
**Prepared by:** Alen
**Status: AWAITING REVIEW — Abhishikth has not reviewed or approved any part of this.**
**Branch:** `feature/alen-document-pilot`, base HEAD `0a471858a76619783dbe658990379681cd4337d0`

---

## 1. What you are integrating, and what you are not

The Document Pilot runs PaddleOCR in a **separate, low-privilege Windows process**, brokered
by a service, so the application never hosts the OCR runtime. The parent (your application)
talks to a broker over a control pipe; the broker launches and owns the worker; image bytes
flow on a *separate* data pipe directly between parent and worker, so **the broker never sees
document content**.

**What is ready to integrate now:** the parent-side API, session lifecycle, protocol,
cancellation, resource limits, model staging and the error surface — all working against real
Windows pipes and real child processes, single-account.

**What is NOT ready, and must not be designed around as if it were:**

| Not ready | Consequence for you |
| --- | --- |
| **Real OCR is disabled.** `APPROVED_MODELS` is empty; no model fingerprint is approved | `submit()` cannot return real OCR results yet. Integrate against the protocol, not against output quality |
| **Cross-account isolation is NOT QUALIFIED** | The production deployment shape (distinct broker/worker accounts) has never run. A dev same-account path exists for plumbing only |
| **The broker service is not registered** | There is no `sc`-managed broker yet; the host runs in-process |
| **GPU/RTX 4050 is unqualified** | Abhi has confirmed this is **not mandatory** for core Phase 2. Do not block integration on it, and do not advertise GPU-accelerated OCR |

## 2. The integration surface

```python
from tide.document_pilot.ocr_worker.parent_engine import (
    PipeBrokerControlClient,      # production: speaks the broker control pipe (channel 1)
    InProcessBrokerControlClient, # dev/test: same interface, no pipe
    BrokerControlClient,          # typing.Protocol - code against THIS, not a concrete class
    OcrWorkerSession,
    ParentEngineError,
)
```

### Control client (`BrokerControlClient` protocol)

| Method | Purpose |
| --- | --- |
| `open_session(models) -> BrokerSessionHandle` | Starts a worker session; returns the session id and data-pipe name |
| `close_session(session_id)` | Ends the session; the broker tears the worker down |
| `cancel(session_id, target_request_id)` | Cancels one in-flight request |
| `ping() -> bool` | Liveness |

Two implementations share that interface: `PipeBrokerControlClient` (production) and
`InProcessBrokerControlClient` (tests). **Depend on the protocol**, so the dev path never
leaks into application code.

### Session

`OcrWorkerSession.submit(image_bytes, *, width, height, ...)` performs one OCR request over
the data pipe. `cancel_active()` cancels the in-flight request. `probe_image_dimensions(data)`
reads dimensions without decoding the whole image.

### Error surface

Everything raises `ParentEngineError` (a `ValueError`) or a typed `win32` pipe error
(`BrokenPipe`, `PipeEOF`, `PipeTruncated`). **Messages never contain credentials, SIDs or
document content.** Please review that contract: if your layer needs a machine-readable
reason code rather than a message, say so now — adding one later is a protocol change.

## 3. Lifecycle, and who owns what

```
Parent (A)                Broker (B, service)              Worker (W, own account)
    |-- ch1 control ---------->|
    |   open_session           |-- CreateProcessAsUserW --->|  (suspended)
    |                          |   assign Job Object        |
    |                          |   verify child token SID   |
    |                          |   resume ------------------>|
    |                          |<-- WORKER_READY (ch2) -----|
    |<-- session handle --------|                            |
    |                                                        |
    |=== ch3 data: image bytes and OCR results ==============>|   (broker sees none of this)
    |                                                        |
    |-- close_session --------->|-- Job teardown ----------->| (worker dies)
```

**Invariants your code must not try to work around:**

1. **The broker is the only authority that may start or stop a worker.** The parent has no
   worker termination path and must not acquire one.
2. **The worker's identity is verified before it is resumed.** A mismatch terminates the
   suspended child.
3. **Exactly three handles are inherited.** Do not add a fourth "convenience" handle; the
   allowlist is a security boundary.
4. **The worker dies with the broker** (Job Object kill-on-close), so a crashed broker cannot
   orphan a worker. Note the verified nuance: job lifetime is **explicit**, not GC-driven —
   see `test_job_handle_lifetime_is_explicit_not_garbage_collected`.

## 4. Integration compatibility evidence

| Property | Status | Evidence |
| --- | --- | --- |
| Protocol stability | **IMPLEMENTED AND TESTED** | `tests/test_document_pilot_ocr_protocol.py` (66 tests) |
| Real pipe round trip (parent↔broker) | **REAL SINGLE-ACCOUNT** | `test_document_pilot_ocr_parent_engine.py`, `..._transport.py` |
| Session open/close/reconnect | **REAL** | `test_sequential_client_reconnect`, `test_host_stop_then_restart_cycle_serves_again` |
| Cancellation | IMPLEMENTED AND TESTED | parent-engine suite |
| Resource limits (memory, timeout) | IMPLEMENTED AND TESTED | broker suite |
| Model staging + integrity | **REAL (NTFS)** | `test_document_pilot_model_integrity.py` (44), `..._mh_acceptance.py` |
| Staging cleanup on failure | **REAL (NTFS)** | `test_staging_leaves_no_tree_behind_when_verification_fails` |
| Orphan-freedom over 10 cycles | **REAL child processes** | `test_repeated_launch_teardown_cycles_leave_no_surviving_process` |
| **Linux CI collectability** | **FIXED this session (D9)** | `tests/test_document_pilot_ci_linux_collection.py` |
| Dev same-account path for plumbing | IMPLEMENTED | `test_dev_broker_identity_is_still_allowed_for_plumbing` |

### D9 — the one that would have hit you first

The hosted CI job runs on **ubuntu-latest**. Five Document Pilot suites imported Windows-only
modules (`_winapi`, `win_fs`) or subclassed Windows-only types at module scope, which breaks
pytest **collection** — not just execution — on Linux. All five were untracked, so CI had
never seen them; the first publish would have failed the whole job. Fixed with import-time
`pytest.skip(..., allow_module_level=True)` guards, plus a test that simulates Linux imports
in a subprocess so this cannot regress.

**What this means for you:** on Linux the Document Pilot suites *skip*; they do not run. Any
CI gate you rely on for OCR behaviour must run on Windows.

### D10 — a restart-path defect that would have bitten a real deployment

`request_stop()` cancelled pending I/O using a **stale thread id**. Windows recycles thread
ids, so after the accept thread had exited the cancellation could hit an unrelated thread in
the broker process — aborting the interpreter in ~1 of 6 rapid start→stop→start cycles. That
is precisely what a service restart does, so it would have surfaced in deployment, not just in
tests. Fixed by pinning each thread's identity with a self-opened handle (0 crashes in 15 runs).

**Relevance to you:** if your integration restarts the broker (config reload, recovery, update),
that path is now exercised by `test_host_stop_then_restart_cycle_serves_again` and
`test_rapid_start_stop_cycles_do_not_cancel_io_on_a_recycled_thread_id`. Please tell me whether
your layer needs a supported "restart the broker" operation as part of the public surface — it
is currently an internal lifecycle detail.

## 5. Remaining integration dependencies

| Dependency | Owner | Blocks |
| --- | --- | --- |
| Approved model fingerprints (`APPROVED_MODELS` is empty) | Abhi / named reviewer | Any real OCR result |
| Real OCR authorization | Abhi | H4 |
| Distinct-identity provisioning (H1) | Abhi + machine owner | Production deployment shape |
| Broker service registration | Abhi + machine owner | `sc`-managed broker |
| Windows-based CI (or an accepted Linux-skip policy) | You + Abhi | OCR behaviour gating in CI |
| Error reason codes, if your layer needs them | **You** | Protocol shape |

## 6. Questions requiring your explicit integration approval

1. **Is the `BrokerControlClient` protocol the right seam** for the application, or do you need
   a higher-level facade?
2. **Is the error surface sufficient** (`ParentEngineError` + typed pipe errors), or do you
   require machine-readable reason codes? *This is a protocol decision and is cheaper now.*
3. **How should the application behave while real OCR is disabled** — fail closed, or degrade
   to the existing text-extraction path?
4. **Do you accept that Document Pilot tests skip on Linux CI**, or should a Windows runner be
   added to the workflow?
5. **Which M-H items do you consider mandatory for GitHub-to-V3 integration readiness?** My
   proposal is H1–H4 mandatory, H5 split, H6 (GPU) explicitly out of core scope per Abhi, H7
   governance — all **PROPOSED — REQUIRES ABHI APPROVAL**.
6. **Is the three-channel split (control / lifecycle / data) compatible** with how V3 expects to
   move document bytes?

## 7. How to run it

```bash
cd tide-research
PYTHONPATH="$(pwd)" python -m pytest $(ls tests/test_document_pilot*.py) -q   # 556 passed, 13 skipped (Windows)
python verify_team.py                                                         # the hosted CI gate
```

Operational qualification steps: `docs/m1-9-5d2-h1-qualification-runbook.md`.

**Nothing in this package should be read as claiming your approval.** Every item above is
awaiting your independent judgement.
