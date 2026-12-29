# M1.9.5D.2 — M-C: Windows IPC Transport Primitives

**Status: implemented and tested on this Windows 11 development machine as the current (non-elevated) interactive user. This is the transport layer only — it creates no processes, no Job Objects, loads no models and runs no OCR. It does not install a service, provision the `NT SERVICE\EkosOcr` account, or configure a firewall. Not a production-readiness claim.**

Module: `tide/document_pilot/ocr_worker/win32.py`. Tests: `tests/test_document_pilot_ocr_transport.py` (29 passed, 2 deferred-and-skipped). It implements the M-B protocol (`protocol.py`) over Windows pipes; M-A staging (`win_fs.py`, `model_staging.py`) and the M-B contract are unchanged.

M-C is the plumbing that later milestones build on: M-D (worker) and M-E (broker) use these primitives to run the three channels; M-F (parent engine) connects as the control and data client. They must not bypass the SID check described in §5.

## 1. Scope

Implemented:

- Named-pipe **server** (`NamedPipeListener`) and **client** (`connect_pipe_client`), one `PipeConnection` per accepted client.
- **Anonymous-pipe** pair creation and inheritance preparation (`create_anonymous_pipe`, `AnonymousPipe`) for the future broker↔worker channel.
- **Peer identity**: peer PID → peer *process* token → `TokenUser` SID (`PipeConnection.peer_sid`, `verify_peer_sid`), plus **impersonation** with guaranteed revert (`impersonate_client`).
- **DACL** construction from a SID set (`build_pipe_sddl`) and account→SID resolution (`account_sid`).
- **Framed send/recv** (`FramedTransport`) driving M-B encode/decode, with partial-read/partial-write handling, multi-frame queueing, and explicit EOF / truncation / broken-pipe signalling.
- Channel-3 **data-pipe name** generation that matches the M-B name contract (`generate_data_pipe_name`).

Explicitly **not** implemented in M-C (later milestones): process creation, handle inheritance into a spawned child, Job Objects, worker/broker lifecycle, service installation or account provisioning, firewall rules, parent-engine integration, model loading, OCR.

## 2. Channel mapping to Windows objects

| Channel | M-B transport | M-C primitive |
| --- | --- | --- |
| 1 CONTROL (parent↔broker) | fixed named pipe `\\.\pipe\ekos-ocr-control` | `NamedPipeListener(CONTROL_PIPE_NAME, …)` server; `connect_pipe_client` client |
| 2 LIFECYCLE (broker↔worker) | broker-created anonymous pipes | `create_anonymous_pipe()` + `set_inheritable` (handle-inheritance prep only; spawning is M-E) |
| 3 DATA (parent↔worker) | worker-created named pipe `\\.\pipe\ekos-ocr-data-<rand>` | `generate_data_pipe_name()` + `NamedPipeListener` on the worker side; parent is the client |

The protocol `Channel` enum is carried into each `PipeConnection`/`FramedTransport`, so a connection only ever decodes messages valid for its channel (M-B `wrong_channel` enforcement is inherited, not re-implemented).

## 3. Named pipes

- Created with `CreateNamedPipeW`, open mode `PIPE_ACCESS_DUPLEX` (`0x3`); the **first** instance of a name adds `FILE_FLAG_FIRST_PIPE_INSTANCE` (`0x00080000`) so a pre-squatted name fails closed (Win32 error 5 / 183 → `Win32Error("pipe name already in use")`).
- Pipe mode is **byte mode** (`PIPE_TYPE_BYTE | PIPE_READMODE_BYTE`, both `0`) with `PIPE_WAIT` and `PIPE_REJECT_REMOTE_CLIENTS` (`0x8`). **Design decision:** message boundaries come from the M-B length-prefixed frame header, not from Windows message-mode pipes; byte mode avoids `ERROR_MORE_DATA` partial-message semantics and keeps framing identical to any future non-pipe transport. This does not change the M-B contract.
- `ConnectNamedPipe` returns success, or `ERROR_PIPE_CONNECTED` (535) when a client connected in the race between create and connect; both are treated as connected.
- The client opens with `CreateFileW` and `SECURITY_SQOS_PRESENT` plus an explicit impersonation level (default `SECURITY_IDENTIFICATION`); this bounds what the server may do *if* it impersonates, and is independent of the §5 identity check.

## 4. Anonymous pipes (channel-2 preparation)

`CreatePipe` with a `SECURITY_ATTRIBUTES` whose `bInheritHandle` is TRUE and whose security descriptor is **NULL**. Anonymous pipes carry no name and no restrictive DACL; their confinement comes from inheriting **exactly one** end into **exactly one** intended child. M-C only creates the pair and sets per-end inheritance (`SetHandleInformation` / `GetHandleInformation` with `HANDLE_FLAG_INHERIT`); choosing which end a child inherits and spawning that child is M-E. An earlier attempt to lock anonymous pipes down with a SYSTEM-only DACL was rejected because it denied the creator its own handles — inheritance, not an ACL, is the correct control here.

## 5. Peer identity — the authoritative check

**Primary (SQOS-independent): the peer process token.** `GetNamedPipeClientProcessId` / `GetNamedPipeServerProcessId` → `OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION=0x1000)` → `OpenProcessToken(TOKEN_QUERY=0x8)` → `GetTokenInformation(TokenUser=1)` → `ConvertSidToStringSidW`. This reads the peer's real process identity and does **not** depend on the impersonation level the client chose, so a client cannot evade identification by connecting at anonymous level (proven by `test_peer_sid_is_independent_of_client_sqos_level`, which connects with `SECURITY_ANONYMOUS` and is still identified).

**Secondary: impersonation.** `impersonate_client` calls `ImpersonateNamedPipeClient`, then `OpenThreadToken` to read the impersonated SID, and **always** `RevertToSelf` in a `finally` — on normal exit and on exception (both proven). If the client granted only an anonymous-level token, `OpenThreadToken` fails with `ERROR_NO_TOKEN` (1008) or 1347 and the context manager yields `None` rather than raising. Impersonation must be attempted only **after** the client has sent data; impersonating before the first client write fails with `ERROR_CANNOT_IMPERSONATE` and is not relied upon.

**Rules carried forward for M-D/M-E:**

- A pipe DACL restricts *who can open* the pipe; it does **not** prove which process is on the other end. The SID check in this section is the identity gate.
- M-B nonce validation authenticates *message freshness within a session*; it is **not** a substitute for OS SID authentication. Both are required.

## 6. DACL construction

`build_pipe_sddl(sids)` → `D:P` (protected, no inheritance) + one `(A;;FRFW;;;<sid>)` ACE per allowed SID + `(A;;FA;;;SY)` for SYSTEM. It rejects an empty set and anything not shaped like a SID. `account_sid(name)` resolves an account (e.g. the future `NT SERVICE\EkosOcr`) to a string SID via `LookupAccountNameW`. In production the control/data pipes are created with the explicit `{parent-engine SID, worker/broker SID}` set; the default fallback grants only owner-equivalent SIDs plus SYSTEM.

## 7. Framing and reliability (`FramedTransport`)

- **Send** loops over `WriteFile` until the whole frame is written; a zero-byte write or `ERROR_BROKEN_PIPE`/`ERROR_NO_DATA`/`ERROR_PIPE_NOT_CONNECTED` becomes `BrokenPipe`.
- **Recv** reads chunks into the M-B `FrameDecoder`; frames decoded from one read are queued in a `deque` and returned one per `recv()` call, so a single read carrying several frames is never lost and a frame split across reads is reassembled. Clean EOF with nothing buffered → `PipeEOF`; EOF with a partial frame buffered → `PipeTruncated`. There is no silent reconnect or replay.
- **Teardown ordering:** `DisconnectNamedPipe` discards data the client has not yet read, so `PipeConnection.disconnect` calls `FlushFileBuffers` first (it blocks until the client drains the buffer; no deadlock because the client reads concurrently). This is why the final `ocr_response` reaches the client before the server tears the connection down.
- Each `PipeConnection` owns its handle and its own decoder/queue, so concurrent sessions never share framing state.

## 8. Verification basis

Native constants and structure layouts were verified empirically on this machine during bring-up and are re-asserted by the test suite rather than taken on faith:

- Structure sizes/offsets (`SECURITY_ATTRIBUTES`, `SID_AND_ATTRIBUTES`, `TOKEN_USER`) and that `_load()` sets 64-bit-safe `restype`s on `HANDLE`-returning calls.
- `FILE_FLAG_FIRST_PIPE_INSTANCE` collision → error 5/183; `PIPE_REJECT_REMOTE_CLIENTS` present in the pipe mode.
- Generated SDDL actually parses (a pipe is created with it).
- Real round-trip peer-SID agreement in both directions; `verify_peer_sid` rejects a non-peer (Null SID) and accepts the real peer; identification works at anonymous SQOS.
- Impersonation yields the peer SID and reverts, including when the block raises.
- Framing: multi-frame single read, split frame, clean EOF, mid-frame truncation, write-to-closed-pipe.
- Full `ocr_request` → `ocr_response` round trip over a real named pipe preserving type, binary segment, session id, request id and nonce.

## 9. Deferred (NOT tested as passing)

| Check | Why deferred | How it will be verified |
| --- | --- | --- |
| Remote-client rejection over SMB | Needs a second host; not reproducible on one machine. The `PIPE_REJECT_REMOTE_CLIENTS` flag is asserted present, but an actual remote refusal is not exercised. | Two-host lab test, or a loopback-as-remote harness, in a later hardening pass. |
| Impersonating a genuinely distinct service identity (`NT SERVICE\EkosOcr`) | That account is not provisioned and no service host exists yet; only self-to-self impersonation can be proven here. | M-E/deployment, once the virtual service account and broker service exist. |
| Behaviour under a least-privileged / different-SID peer, and admin-only paths | This session runs as one non-elevated interactive user. | Multi-account integration test once broker/worker run under their own accounts. |

These are listed so they are not mistaken for covered. The two deferred items have explicit `skip` markers in the test file with the same reasons.

## 10. Interfaces for later milestones

- `NamedPipeListener(name, allowed_sids, channel).accept() -> PipeConnection`
- `connect_pipe_client(name, channel, impersonation_level=…) -> PipeConnection`
- `PipeConnection.peer_sid()`, `.verify_peer_sid(allowed)`, `.transport.send(msg)`, `.transport.recv()`, `.close()`
- `impersonate_client(conn)` (context manager, always reverts), `is_impersonating()`
- `create_anonymous_pipe() -> AnonymousPipe`; `AnonymousPipe.set_inheritable(read=, write=)`, `.is_inheritable(h)`, `.close_read()/.close_write()/.close()`
- `build_pipe_sddl(sids)`, `account_sid(name)`, `current_user_sid()`, `sids_equal(a, b)`
- `generate_data_pipe_name()`, `CONTROL_PIPE_NAME`
- Errors: `Win32Error`, `PipeEOF`, `PipeTruncated`, `BrokenPipe`
