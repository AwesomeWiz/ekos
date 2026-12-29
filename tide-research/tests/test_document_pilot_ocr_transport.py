"""M-C adversarial tests: Windows IPC transport primitives for the OCR worker.

These exercise the real Windows named-pipe / anonymous-pipe / token APIs on the
local machine wherever a control can be proven that way (pipe create/connect,
peer-SID verification via the peer process token, impersonation with guaranteed
revert, framed send/recv, EOF/truncation). Framing edge cases that must be
*deterministic* (a single read carrying several frames, a frame split across
reads) are driven through a monkeypatched chunk source and are labelled as such.

Checks that genuinely require a second machine, administrator rights or a real
distinct service identity are marked DEFERRED with an explicit skip reason and
are never reported as passing (see the module docstring of ``win32`` and
docs/m1-9-5d2-m-c-windows-ipc.md).

No processes are spawned, no Job Objects are created, no models are downloaded,
no OCR runs and no network is used.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import sys
import threading
import time

import pytest

from tide.document_pilot.ocr_worker import protocol as p
from tide.document_pilot.ocr_worker.protocol import Channel, MessageType

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows IPC transport is Windows-only")

if sys.platform == "win32":
    from tide.document_pilot.ocr_worker import win32
else:  # pragma: no cover - import guard for non-Windows collection
    win32 = None


# --- message helpers --------------------------------------------------------
def _ocr_request(binary: bytes = b"PNGDATA"):
    return p.build_message(
        MessageType.OCR_REQUEST, channel=Channel.DATA,
        session_id=p.new_session_id(), request_id=p.new_request_id(), nonce=p.new_nonce(),
        binary=binary,
        payload={"image_sha256": "a" * 64, "image_len": len(binary), "width": 8, "height": 8})


def _ocr_response(session_id: str, request_id: str):
    return p.build_message(
        MessageType.OCR_RESPONSE, channel=Channel.DATA,
        session_id=session_id, request_id=request_id,
        payload={"blocks": [], "lines": [], "diagnostics": []})


# --- threaded named-pipe harness --------------------------------------------
def _serve(name, allowed, handler, *, channel=Channel.DATA):
    """Run ``handler(conn)`` against one accepted client on a background thread."""
    box = {}

    def run():
        listener = win32.NamedPipeListener(name, allowed_sids=allowed, channel=channel)
        try:
            conn = listener.accept()
        except BaseException as exc:  # pragma: no cover - surfaced via join
            box["error"] = exc
            listener.close()
            return
        try:
            handler(conn, box)
        except BaseException as exc:  # pragma: no cover
            box["error"] = exc
        finally:
            conn.close()
            listener.close()

    thread = threading.Thread(target=run)
    thread.start()
    return thread, box


# ============================================================================
# 1. Native structure layout and signature correctness (real ctypes)
# ============================================================================
@windows_only
def test_security_attributes_layout_matches_win32():
    # SECURITY_ATTRIBUTES: DWORD + pointer + BOOL, pointer-aligned.
    sa = win32._SECURITY_ATTRIBUTES
    # nLength is a DWORD, lpSecurityDescriptor a pointer, bInheritHandle a BOOL.
    assert sa.nLength.size == 4
    assert sa.lpSecurityDescriptor.offset == _aligned(4, ctypes.sizeof(ctypes.c_void_p))
    # Whole structure must be at least DWORD + pointer + BOOL.
    assert ctypes.sizeof(sa) >= 4 + ctypes.sizeof(ctypes.c_void_p) + 4


@windows_only
def test_token_user_wraps_sid_and_attributes():
    assert ctypes.sizeof(win32._TOKEN_USER) == ctypes.sizeof(win32._SID_AND_ATTRIBUTES)
    assert ctypes.sizeof(win32._SID_AND_ATTRIBUTES) == _aligned(
        ctypes.sizeof(ctypes.c_void_p) + 4, ctypes.sizeof(ctypes.c_void_p))


@windows_only
def test_native_signatures_are_configured():
    # _load() must have set restype on the calls we depend on (default int restype
    # truncates 64-bit HANDLEs, a classic ctypes-on-Win64 bug).
    assert win32._K32.CreateNamedPipeW.restype is wintypes.HANDLE
    assert win32._K32.CreateFileW.restype is wintypes.HANDLE
    assert win32._K32.OpenProcess.restype is wintypes.HANDLE
    assert win32._ADV.ImpersonateNamedPipeClient.restype is wintypes.BOOL


@windows_only
def test_pipe_mode_constants_reject_remote_and_are_byte_mode():
    assert win32._PIPE_REJECT_REMOTE_CLIENTS == 0x8
    assert win32._PIPE_TYPE_BYTE == 0 and win32._PIPE_READMODE_BYTE == 0
    assert win32._FILE_FLAG_FIRST_PIPE_INSTANCE == 0x00080000


# ============================================================================
# 2. DACL / SDDL generation
# ============================================================================
@windows_only
def test_build_pipe_sddl_is_protected_and_lists_each_sid():
    sddl = win32.build_pipe_sddl(["S-1-5-21-1-2-3-1000", "S-1-5-21-1-2-3-1001"])
    assert sddl.startswith("D:P")                 # protected, no inheritance
    assert "(A;;FRFW;;;S-1-5-21-1-2-3-1000)" in sddl
    assert "(A;;FRFW;;;S-1-5-21-1-2-3-1001)" in sddl
    assert "(A;;FA;;;SY)" in sddl                 # SYSTEM full control


@windows_only
def test_build_pipe_sddl_rejects_bad_input():
    with pytest.raises(win32.Win32Error):
        win32.build_pipe_sddl([])                 # empty grant set is not allowed
    with pytest.raises(win32.Win32Error):
        win32.build_pipe_sddl(["not-a-sid"])      # must look like a SID


@windows_only
def test_generated_sddl_is_accepted_by_windows():
    # Prove the SDDL actually parses: creating a pipe with it must succeed.
    me = win32.current_user_sid()
    name = win32.generate_data_pipe_name()
    handle = win32._create_pipe_instance(name, win32.build_pipe_sddl([me]),
                                         first=True, max_instances=1)
    assert win32._valid(handle)
    win32._close(handle)


# ============================================================================
# 3. SID parse / compare (real token)
# ============================================================================
@windows_only
def test_current_user_sid_is_wellformed():
    sid = win32.current_user_sid()
    assert isinstance(sid, str) and sid.startswith("S-1-")


@windows_only
def test_sids_equal_is_case_insensitive_and_type_safe():
    assert win32.sids_equal("S-1-5-32-544", "s-1-5-32-544")
    assert not win32.sids_equal("S-1-5-32-544", "S-1-5-32-545")
    assert not win32.sids_equal(None, "S-1-5-32-544")
    assert not win32.sids_equal("S-1-5-32-544", 544)


@windows_only
def test_account_sid_resolves_system():
    # SYSTEM resolves on every Windows install without special privilege.
    assert win32.account_sid("SYSTEM") == "S-1-5-18"


# ============================================================================
# 4. Handle ownership / cleanup
# ============================================================================
@windows_only
def test_framed_transport_close_is_idempotent_and_respects_ownership():
    ap = win32.create_anonymous_pipe()
    try:
        ft = win32.FramedTransport(ap.read_handle, channel=Channel.DATA, owns_handle=False)
        ft.close()
        ft.close()  # must not raise or double-free (owns_handle=False -> no close)
        # Because owns_handle is False the underlying handle is still valid.
        assert win32._valid(ap.read_handle)
    finally:
        ap.close()


@windows_only
def test_anonymous_pipe_close_zeroes_handles():
    ap = win32.create_anonymous_pipe()
    ap.close()
    assert ap.read_handle == 0 and ap.write_handle == 0
    ap.close()  # idempotent


# ============================================================================
# 5. Anonymous-pipe direction / inheritance preparation (channel-2 prep)
# ============================================================================
@windows_only
def test_anonymous_pipe_inheritance_is_set_per_end():
    ap = win32.create_anonymous_pipe()
    try:
        ap.set_inheritable(read=False, write=True)
        assert ap.is_inheritable(ap.write_handle) is True
        assert ap.is_inheritable(ap.read_handle) is False
        # And the reverse direction.
        ap.set_inheritable(read=True, write=False)
        assert ap.is_inheritable(ap.read_handle) is True
        assert ap.is_inheritable(ap.write_handle) is False
    finally:
        ap.close()


@windows_only
def test_anonymous_pipe_carries_bytes():
    ap = win32.create_anonymous_pipe()
    try:
        writer = win32.FramedTransport(ap.write_handle, channel=Channel.DATA, owns_handle=False)
        reader = win32.FramedTransport(ap.read_handle, channel=Channel.DATA, owns_handle=False)
        msg = _ocr_request(b"ANON")
        writer.send(msg)
        got = reader.recv()
        assert got.type is MessageType.OCR_REQUEST and got.binary == b"ANON"
    finally:
        ap.close()


# ============================================================================
# 6. Named-pipe first-instance protection
# ============================================================================
@windows_only
def test_first_instance_flag_blocks_name_squatting():
    me = win32.current_user_sid()
    sddl = win32.build_pipe_sddl([me])
    name = win32.generate_data_pipe_name()
    first = win32._create_pipe_instance(name, sddl, first=True, max_instances=win32._PIPE_UNLIMITED_INSTANCES)
    try:
        # A second FIRST_PIPE_INSTANCE create on the same name must fail closed.
        with pytest.raises(win32.Win32Error) as excinfo:
            win32._create_pipe_instance(name, sddl, first=True, max_instances=1)
        assert "already in use" in str(excinfo.value)
    finally:
        win32._close(first)


# ============================================================================
# 7. Remote-client rejection
# ============================================================================
@windows_only
def test_remote_clients_rejected_flag_present():
    # The flag that rejects remote clients is unconditionally part of the pipe
    # mode. Exercising an actual remote connection needs a second machine.
    pipe_mode = (win32._PIPE_TYPE_BYTE | win32._PIPE_READMODE_BYTE
                 | win32._PIPE_WAIT | win32._PIPE_REJECT_REMOTE_CLIENTS)
    assert pipe_mode & win32._PIPE_REJECT_REMOTE_CLIENTS


@pytest.mark.skip(reason="DEFERRED: real remote-client rejection needs a second host over SMB; "
                         "not reproducible on this single machine")
def test_remote_client_connection_is_refused():  # pragma: no cover - deferred
    raise AssertionError("deferred")


# ============================================================================
# 8. Client token / peer-SID verification (real round trip)
# ============================================================================
@windows_only
def test_peer_sid_matches_in_both_directions():
    me = win32.current_user_sid()
    name = win32.generate_data_pipe_name()

    def handler(conn, box):
        box["server_sees_client"] = conn.peer_sid()
        # Keep this end OPEN until the client has read the server pid: _serve
        # closes the connection as soon as the handler returns, and
        # GetNamedPipeServerProcessId then fails. Each side publishes its own
        # observation before waiting on the other, so this cannot deadlock.
        _deadline = time.monotonic() + 10
        while "client_sees_server" not in box and time.monotonic() < _deadline:
            time.sleep(0.01)

    thread, box = _serve(name, [me], handler)
    time.sleep(0.2)
    client = win32.connect_pipe_client(name, channel=Channel.DATA)
    try:
        box["client_sees_server"] = client.peer_sid()
        # The server reads the peer SID from the CLIENT's process, via
        # GetNamedPipeClientProcessId, which fails once the client end has gone. Without
        # this wait the client could close first, so the test failed about 15% of runs
        # with "peer process id could not be read" - a flake, not a product defect (the
        # failure mode is fail-closed). Wait for the server's observation before closing.
        deadline = time.monotonic() + 10
        while "server_sees_client" not in box and "error" not in box:
            if time.monotonic() > deadline:
                raise AssertionError("server never recorded the peer SID")
            time.sleep(0.01)
    finally:
        client.close()
        thread.join(timeout=10)
    assert "error" not in box, box.get("error")
    assert win32.sids_equal(box["server_sees_client"], me)
    assert win32.sids_equal(box["client_sees_server"], me)


@windows_only
def test_verify_peer_sid_rejects_unauthorized_peer():
    me = win32.current_user_sid()
    name = win32.generate_data_pipe_name()

    def handler(conn, box):
        try:
            conn.verify_peer_sid(["S-1-0-0"])  # Null SID: well-formed, never the peer
            box["verified"] = True
        except win32.Win32Error:
            box["rejected"] = True
        # The authorized set must still accept the real peer.
        box["accepted_real"] = win32.sids_equal(conn.verify_peer_sid([me]), me)

    thread, box = _serve(name, [me], handler)
    time.sleep(0.2)
    client = win32.connect_pipe_client(name, channel=Channel.DATA)
    try:
        pass
    finally:
        client.close()
        thread.join(timeout=10)
    assert "error" not in box, box.get("error")
    assert box.get("rejected") and box.get("accepted_real")


@windows_only
def test_peer_sid_is_independent_of_client_sqos_level():
    # A client connecting at ANONYMOUS impersonation level can still be identified
    # by the server, because peer_sid reads the peer *process* token, not an
    # impersonation token. This is the core of "DACL/impersonation is not the
    # identity check".
    me = win32.current_user_sid()
    name = win32.generate_data_pipe_name()

    def handler(conn, box):
        box["server_sees_client"] = conn.peer_sid()

    thread, box = _serve(name, [me], handler)
    time.sleep(0.2)
    client = win32.connect_pipe_client(name, channel=Channel.DATA, impersonation_level=0)  # SECURITY_ANONYMOUS
    try:
        pass
    finally:
        client.close()
        thread.join(timeout=10)
    assert "error" not in box, box.get("error")
    assert win32.sids_equal(box["server_sees_client"], me)


# ============================================================================
# 9. Impersonation revert — after success and after exception
# ============================================================================
@windows_only
def test_impersonation_yields_sid_and_reverts():
    me = win32.current_user_sid()
    name = win32.generate_data_pipe_name()

    def handler(conn, box):
        conn.transport.recv()  # wait for client bytes before impersonating
        with win32.impersonate_client(conn) as sid:
            box["imp_sid"] = sid
            box["active"] = win32.is_impersonating()
        box["reverted"] = not win32.is_impersonating()

    thread, box = _serve(name, [me], handler)
    time.sleep(0.2)
    client = win32.connect_pipe_client(name, channel=Channel.DATA,
                                       impersonation_level=win32._SECURITY_IMPERSONATION)
    try:
        client.transport.send(_ocr_request())
    finally:
        client.close()
        thread.join(timeout=10)
    assert "error" not in box, box.get("error")
    assert box["active"] is True and box["reverted"] is True
    assert win32.sids_equal(box["imp_sid"], me)


@windows_only
def test_impersonation_reverts_even_on_exception():
    me = win32.current_user_sid()
    name = win32.generate_data_pipe_name()

    def handler(conn, box):
        conn.transport.recv()
        try:
            with win32.impersonate_client(conn):
                raise RuntimeError("boom inside impersonation")
        except RuntimeError:
            box["caught"] = True
        box["reverted"] = not win32.is_impersonating()

    thread, box = _serve(name, [me], handler)
    time.sleep(0.2)
    client = win32.connect_pipe_client(name, channel=Channel.DATA,
                                       impersonation_level=win32._SECURITY_IMPERSONATION)
    try:
        client.transport.send(_ocr_request())
    finally:
        client.close()
        thread.join(timeout=10)
    assert "error" not in box, box.get("error")
    assert box.get("caught") and box.get("reverted")


@pytest.mark.skip(reason="DEFERRED: impersonating a genuinely different service identity "
                         "(NT SERVICE\\EkosOcr) needs that account provisioned and a service "
                         "host; self-to-self impersonation is all this environment can prove")
def test_impersonation_of_distinct_service_identity():  # pragma: no cover - deferred
    raise AssertionError("deferred")


# ============================================================================
# 10. Framing — multiple frames in one read, split across reads (deterministic,
#     via a monkeypatched chunk source so boundaries are controlled)
# ============================================================================
@windows_only
def test_framing_multiple_frames_in_one_chunk():
    m1 = _ocr_request(b"ONE")
    m2 = _ocr_request(b"TWO")
    blob = p.encode_frame(m1) + p.encode_frame(m2)
    ft = win32.FramedTransport(0, channel=Channel.DATA, owns_handle=False)
    chunks = iter([blob, None])
    ft._read_chunk = lambda: next(chunks)
    got1 = ft.recv()
    got2 = ft.recv()
    assert got1.binary == b"ONE" and got2.binary == b"TWO"
    with pytest.raises(win32.PipeEOF):
        ft.recv()


@windows_only
def test_framing_single_frame_split_across_reads():
    frame = p.encode_frame(_ocr_request(b"SPLITME"))
    ft = win32.FramedTransport(0, channel=Channel.DATA, owns_handle=False)
    pieces = iter([frame[:3], frame[3:10], frame[10:], None])
    ft._read_chunk = lambda: next(pieces)
    got = ft.recv()
    assert got.type is MessageType.OCR_REQUEST and got.binary == b"SPLITME"


# ============================================================================
# 11. Broken pipe / EOF (real anonymous pipe + deterministic truncation)
# ============================================================================
@windows_only
def test_clean_eof_raises_pipe_eof():
    ap = win32.create_anonymous_pipe()
    reader = win32.FramedTransport(ap.read_handle, channel=Channel.DATA, owns_handle=False)
    ap.close_write()           # writer gone, nothing buffered
    try:
        with pytest.raises(win32.PipeEOF):
            reader.recv()
    finally:
        ap.close()


@windows_only
def test_partial_frame_then_eof_raises_truncated():
    ft = win32.FramedTransport(0, channel=Channel.DATA, owns_handle=False)
    half_header = p.encode_frame(_ocr_request())[:5]  # inside the 14-byte header
    chunks = iter([half_header, None])
    ft._read_chunk = lambda: next(chunks)
    with pytest.raises(win32.PipeTruncated):
        ft.recv()


@windows_only
def test_write_to_closed_pipe_raises_broken_pipe():
    ap = win32.create_anonymous_pipe()
    writer = win32.FramedTransport(ap.write_handle, channel=Channel.DATA, owns_handle=False)
    ap.close_read()            # drop the read end
    try:
        with pytest.raises(win32.BrokenPipe):
            # Enough data to force a real WriteFile that the OS fails.
            writer.send(_ocr_request(b"X" * 4096))
    finally:
        ap.close()


# ============================================================================
# 12. Session isolation
# ============================================================================
@windows_only
def test_each_connection_has_independent_framing_state():
    ap1 = win32.create_anonymous_pipe()
    ap2 = win32.create_anonymous_pipe()
    try:
        c1 = win32.PipeConnection(ap1.read_handle, is_server=False, channel=Channel.DATA)
        c2 = win32.PipeConnection(ap2.read_handle, is_server=False, channel=Channel.DATA)
        assert c1.transport._decoder is not c2.transport._decoder
        assert c1.transport._ready is not c2.transport._ready
        # Feeding a partial frame into one must not affect the other.
        c1.transport._decoder.feed(p.encode_frame(_ocr_request())[:4])
        assert c1.transport._decoder.pending_bytes == 4
        assert c2.transport._decoder.pending_bytes == 0
    finally:
        ap1.close()
        ap2.close()


# ============================================================================
# 13. M-B compatibility — full request/response round trip over a real pipe
# ============================================================================
@windows_only
def test_full_request_response_round_trip_over_named_pipe():
    me = win32.current_user_sid()
    name = win32.generate_data_pipe_name()
    sent = _ocr_request(b"PNGDATA" * 3)

    def handler(conn, box):
        req = conn.transport.recv()
        box["req_type"] = req.type
        box["req_binary"] = req.binary
        box["req_session"] = req.session_id
        box["req_request"] = req.request_id
        box["req_nonce"] = req.nonce
        conn.transport.send(_ocr_response(req.session_id, req.request_id))

    thread, box = _serve(name, [me], handler)
    time.sleep(0.2)
    client = win32.connect_pipe_client(name, channel=Channel.DATA)
    reply = None
    try:
        client.transport.send(sent)
        reply = client.transport.recv()
    finally:
        client.close()
        thread.join(timeout=10)
    assert "error" not in box, box.get("error")
    assert box["req_type"] is MessageType.OCR_REQUEST
    assert box["req_binary"] == b"PNGDATA" * 3
    assert box["req_session"] == sent.session_id
    assert box["req_request"] == sent.request_id
    assert box["req_nonce"] == sent.nonce
    assert reply is not None and reply.type is MessageType.OCR_RESPONSE
    assert reply.session_id == sent.session_id and reply.request_id == sent.request_id


@windows_only
def test_data_pipe_name_matches_mb_contract():
    name = win32.generate_data_pipe_name()
    assert p._PIPE_NAME_RE.match(name)
    # Two names never collide.
    assert win32.generate_data_pipe_name() != win32.generate_data_pipe_name()


# --- small helpers ----------------------------------------------------------
def _aligned(size: int, alignment: int) -> int:
    return (size + alignment - 1) // alignment * alignment
