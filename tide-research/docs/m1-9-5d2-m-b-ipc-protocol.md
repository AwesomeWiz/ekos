# M1.9.5D.2 — M-B: IPC Protocol Contract and Framing

**Status: implemented and tested cross-platform (pure Python; no Windows pipes, no admin, no models, no network, no OCR). This defines the message contract only — no transport, process management, SID authentication, Job Objects or OCR are implemented here. Not a production-readiness claim.**

Module: `tide/document_pilot/ocr_worker/protocol.py`. Tests: `tests/test_document_pilot_ocr_protocol.py` (66 passed). M-A staging (`win_fs.py`, `model_staging.py`) is unchanged.

The protocol is the single source of truth later milestones implement against: M-C (Win32 transport), M-D (worker), M-E (broker), M-F (parent engine). They must not invent incompatible formats.

## 1. Versions

- **Protocol (semantic) version** `PROTOCOL_VERSION = 1`, carried in the envelope `v` field. `SUPPORTED_VERSIONS = {1}`. Negotiation rule: a decoder rejects any envelope whose `v` is not in `SUPPORTED_VERSIONS` with `unsupported_version`; future versions extend the set.
- **Wire (framing) version** `WIRE_VERSION = 1`, carried in the binary frame header, independent of the semantic version so the framing can evolve separately. Mismatch → `unsupported_version`.

## 2. Channels and message matrix

| Channel | Endpoints | Transport (later milestone) |
| --- | --- | --- |
| 1 CONTROL | parent ↔ broker | fixed named pipe `\\.\pipe\ekos-ocr-control` |
| 2 LIFECYCLE | broker ↔ worker | broker-created anonymous pipes |
| 3 DATA | parent ↔ worker | worker-created named pipe `\\.\pipe\ekos-ocr-data-<rand>` |

A message type is accepted only on its listed channel(s); anything else is rejected with `wrong_channel`.

| Type | Channel(s) | Direction | session | request id | nonce | binary |
| --- | --- | --- | --- | --- | --- | --- |
| `open_session` | 1 | parent→broker | – | required | – | – |
| `open_session_ack` | 1 | broker→parent | required | required | required | – |
| `cancel` | 1 | parent→broker | required | required | – | – |
| `close` | 1 | parent→broker | required | – | – | – |
| `ping` | 1 | parent→broker | – | required | – | – |
| `pong` | 1 | broker→parent | – | required | – | – |
| `worker_config` | 2 | broker→worker | required | – | required | – |
| `worker_ready` | 2 | worker→broker | required | – | – | – |
| `worker_heartbeat` | 2 | worker→broker | required | – | – | – |
| `worker_fatal` | 2 | worker→broker | required | – | – | – |
| `ocr_request` | 3 | parent→worker | required | required | required | required |
| `ocr_response` | 3 | worker→parent | required | required | – | – |
| `error` | 1, 3 | broker→parent / worker→parent | – | optional (correlation) | – | – |

Direction is documented here and enforced operationally by the transport (which side is server/client on each channel); the protocol layer enforces the channel set and the field requirements above. `worker_fatal` is the channel-2 fatal signal; `error` is the structured error delivered to the parent on channels 1 and 3.

## 3. Envelope schema

JSON object with exactly these keys (unknown keys → `unexpected_field`):

| Key | Type | Presence |
| --- | --- | --- |
| `v` | int (not bool) | required; must be in `SUPPORTED_VERSIONS` |
| `type` | string | required; must be a known `MessageType` |
| `payload` | object | required (may be `{}`) |
| `session` | string | present iff the type needs a session |
| `id` | string | present iff the type needs/allows a request (or correlation) id |
| `nonce` | string | present iff the type needs a nonce |

### Payload field requirements

- `open_session` / `worker_config`: `models` = object mapping role (`detection`/`recognition`/`textline_orientation`) → `{name:str, fingerprint:64-hex, version:str}`. `worker_config` also `data_pipe`.
- `open_session_ack` / `worker_config`: `data_pipe` = `\\.\pipe\ekos-ocr-data-<32-hex>`.
- `cancel`: `target_request_id` (128-bit hex).
- `worker_heartbeat`: `seq` = non-negative int (not bool).
- `worker_fatal`: `code:str`, `message:str`.
- `ocr_request`: `image_sha256` (64-hex), `image_len` (int > 0, equals the binary length), `width`/`height` (int > 0).
- `ocr_response`: `blocks` / `lines` / `diagnostics`. Each block `{text, box:[x0,y0,x1,y1] finite floats, confidence: float|null}`; each line adds `words` (list of blocks). Diagnostics `{code, message, severity∈{info,warning,error}}`. The protocol enforces **structure and types**; semantic bounds (coordinates in [0,1], counts under `OCRLimits`) are re-validated by the parent engine in M-F (see §9).
- `error`: `code:str`, `message:str` (safe), `retryable:bool`.

Strictness everywhere: missing required field → `missing_field`; extra field → `unexpected_field`; wrong type → `invalid_type`; a Python `bool` where an int is required → `invalid_type`. No value is silently coerced.

## 4. Framing format and limits

One frame = fixed 14-byte header + JSON segment + optional binary segment. Byte order is **big-endian (network order)**; header layout `>4sBBII`:

| Field | Bytes | Meaning |
| --- | --- | --- |
| magic | 4 | `EKO1` (desync detection) |
| wire_version | 1 | `WIRE_VERSION` |
| flags | 1 | bit0 = has-binary; other bits must be 0 |
| json_len | 4 (u32) | JSON segment length, ≥ 1 |
| bin_len | 4 (u32) | binary segment length, 0 if none |

Limits (`Limits`, configurable but bounded): `max_json_bytes` 4 MiB, `max_binary_bytes` 20,000,000 (aligned with `OCRLimits.max_input_bytes`), `max_depth` 32, `max_text_chars` 200,000. `max_frame_bytes = 14 + max_json + max_binary`.

Framing rules, all fail-closed:
- Declared `json_len`/`bin_len` are validated against the limits **from the 14-byte header, before any payload is buffered** — an oversized frame is rejected without allocating it.
- `json_len == 0` → `zero_length`. `flags` bit0 must match `bin_len > 0`; unknown flag bits → `invalid_type`. Bad magic → `bad_magic`; wrong wire version → `unsupported_version`.
- `FrameDecoder.feed(chunk)` accepts arbitrary byte chunks and returns completed `(json_bytes, binary)` tuples. **One pipe read is never assumed to be one frame**: partial headers/payloads are buffered (bounded by one frame), multiple frames in one chunk are all drained, and `pending_bytes` exposes an incomplete (possibly truncated) tail. Truncation is observed by the caller as `pending_bytes > 0` at EOF.
- Writing: `encode_frame` returns one `bytes`; a writer may send it in slices (partial writes are inherently supported).
- Image bytes travel in the **binary segment, never base64'd into JSON**.

## 5. Serialization rules

UTF-8 JSON, strict:
- Invalid UTF-8 → `invalid_utf8`.
- Duplicate object keys → `duplicate_key` (via `object_pairs_hook`).
- `NaN`, `Infinity`, `-Infinity` (literals) and overflow such as `1e999` → `non_finite_number` (checked both at parse via `parse_constant` and by a post-parse finite-float walk).
- Nesting deeper than `max_depth` → `too_deep` (iterative check; `RecursionError` from the parser is also mapped to `malformed_json`).
- Non-object top level → `malformed_json`. No `pickle`/`eval`/executable deserialization is used.
- Encoding is **canonical**: `sort_keys=True`, compact separators, `ensure_ascii=False`, `allow_nan=False`. Equal objects encode to identical bytes; decode→encode is stable.

## 6. Session and nonce lifecycle

- **Session id**: 128-bit, 32 lowercase hex (`new_session_id`). Minted by the broker on `open_session`; unique per session.
- **Request id**: 128-bit, 32 lowercase hex (`new_request_id`). Minted by the sender per request; used for correlation (e.g. `pong` echoes `ping`'s id; `error` may carry the offending id; `ocr_response` echoes `ocr_request`'s id). The protocol validates id **format**; it does not itself track which ids are outstanding (that state belongs to the broker/worker/parent).
- **Nonce**: 256-bit, 64 lowercase hex (`new_nonce`), minimum entropy 256 bits. Minted by the broker per session and delivered to the parent on channel 1 (`open_session_ack`) and to the worker on channel 2 (`worker_config`). The parent includes it in every channel-3 `ocr_request`; the worker checks it with `nonce_matches`, which is **constant-time** (`hmac.compare_digest`) and rejects malformed values.
- **Rejection**: missing/invalid nonce format → `invalid_nonce`; a value that does not match the session's expected nonce → `nonce_mismatch` (comparison via `nonce_matches`). Reuse/staleness across sessions is enforced by the broker/worker lifecycle (a nonce is bound to exactly one session id); the protocol provides the format gate and the constant-time comparison.
- **Version negotiation**: reject-if-unsupported, as in §1.

## 7. Error codes

Stable `ErrorCode` values (strings on the wire): `unsupported_version`, `unknown_type`, `wrong_channel`, `missing_field`, `unexpected_field`, `invalid_type`, `invalid_identifier`, `invalid_nonce`, `nonce_mismatch`, `malformed_json`, `invalid_utf8`, `duplicate_key`, `non_finite_number`, `too_deep`, `frame_too_large`, `frame_truncated`, `bad_magic`, `zero_length`, `payload_mismatch`, `invalid_state`, `internal`.

`ProtocolError` carries `code`, `public_message`, `retryable`, optional `correlation_id`, and a separate internal-only `detail`. `to_message()` builds a safe `error` envelope containing only code, public message, retryability and (if valid) the correlation id. An **unknown** code string received over the wire is structurally valid and must be mapped by the receiver to a generic class; a **non-string** code is rejected (`invalid_type`).

## 8. Security properties and limitations

- **Provided:** a strict, versioned, bounded contract; exhaustive rejection of malformed/oversized/mis-channeled/wrong-typed input; canonical deterministic encoding; constant-time nonce comparison; no secret/path/nonce/traceback leakage in public errors (internal `detail` is never serialized; verified by tests).
- **Not provided here (later milestones):** OS-level peer authentication — Windows named-pipe DACLs, `FILE_FLAG_FIRST_PIPE_INSTANCE`, and `GetNamedPipe{Server,Client}ProcessId` SID checks — belongs to M-C/M-E. **Nonce validation does not replace SID authentication**: the nonce binds a session to channel 3 at the protocol layer, but a peer still must pass the OS-level pipe ACL and SID check. Transport reliability, retransmission, liveness timeouts, and request-id outstanding-tracking are also out of scope here.

## 9. Compatibility expectations for later milestones

- **M-C (transport):** read/write raw bytes to/from the pipes and hand chunks to `FrameDecoder.feed` / send `encode_frame` output; enforce pipe DACLs and SID checks; apply the per-channel server/client roles. Must not re-frame or re-serialize.
- **M-D (worker):** on channel 2 consume `worker_config` (models + nonce + data pipe), create channel 3, emit `worker_ready`/`worker_heartbeat`/`worker_fatal`; on channel 3 validate `ocr_request` (including `nonce_matches` against the session nonce and `image_sha256`/`image_len` vs the binary) and emit `ocr_response`/`error`. Runs the M-A staging internally.
- **M-E (broker):** own channel 1; mint session id + nonce + data-pipe name; relay the nonce to the worker on channel 2 and to the parent on `open_session_ack`; map `cancel`/`close`/control EOF to worker termination (broker-owned, per rev-2 §1). Image bytes never traverse the broker.
- **M-F (parent engine):** build `ocr_request` frames, consume `ocr_response`, and **re-validate output semantically** (coordinates in [0,1], `x1>x0`, `y1>y0`, confidence in [0,1], counts under `OCRLimits`) before constructing an `OCRPageResult` — the worker is untrusted. Provenance (`engine_name`/`model_name`) stays parent-authoritative.

## 10. Design decisions and unresolved questions

Decisions (rationale):
- **JSON + separate binary segment** over a binary-only codec: human-auditable control plane, strict stdlib parser, and image bytes kept out of JSON for size/no-base64. (Open to CBOR later behind the same envelope if profiling demands it.)
- **Two version numbers** (semantic + wire): lets framing and message schema evolve independently.
- **Required-or-forbidden fields, with `id` optionally a correlation id on `error`**: maximizes strictness while letting errors reference an operation.
- **`ocr_response` structural-only validation at the protocol layer**, with semantic bounds deferred to M-F: avoids duplicating `OCRLimits`/geometry policy in two places and keeps the parent the authority over the untrusted worker's output.

Unresolved (to settle when the implementing milestone needs them, not guessed here):
- Whether `worker_heartbeat` should also carry liveness detail (e.g. current `request_id`), or stay a bare monotonic `seq`.
- Whether a future `models` spec needs per-model options beyond name/fingerprint/version.
- Exact `max_json_bytes` for very large `ocr_response` payloads under `OCRLimits.max_blocks` (4 MiB is provisional; confirm against real worst-case responses in M-D/M-F).
- Whether cancellation should also be expressible on channel 3 (currently control-only via the broker).
