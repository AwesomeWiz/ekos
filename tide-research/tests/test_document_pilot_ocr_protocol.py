"""M-B adversarial tests for the OCR worker IPC protocol contract.

Pure Python: no Windows pipes, no admin, no models, no network, no OCR.
"""
from __future__ import annotations

import json

import pytest

from tide.document_pilot.ocr_worker import protocol as p
from tide.document_pilot.ocr_worker.protocol import Channel, ErrorCode, MessageType, ProtocolError


# --- valid instances for every message type ---------------------------------
_MODELS = {"detection": {"name": "PP-OCRv5_server_det", "fingerprint": "a" * 64, "version": "v1"}}
_PIPE = "\\\\.\\pipe\\ekos-ocr-data-" + "0" * 32


def _valid(message_type):
    s, r, n = p.new_session_id(), p.new_request_id(), p.new_nonce()
    table = {
        MessageType.OPEN_SESSION: (Channel.CONTROL, dict(request_id=r, payload={"models": _MODELS})),
        MessageType.OPEN_SESSION_ACK: (Channel.CONTROL, dict(session_id=s, request_id=r, nonce=n,
                                                             payload={"data_pipe": _PIPE})),
        MessageType.CANCEL: (Channel.CONTROL, dict(session_id=s, request_id=r,
                                                   payload={"target_request_id": p.new_request_id()})),
        MessageType.CLOSE: (Channel.CONTROL, dict(session_id=s, payload={})),
        MessageType.PING: (Channel.CONTROL, dict(request_id=r, payload={})),
        MessageType.PONG: (Channel.CONTROL, dict(request_id=r, payload={})),
        MessageType.WORKER_CONFIG: (Channel.LIFECYCLE, dict(session_id=s, nonce=n,
                                                            payload={"models": _MODELS, "data_pipe": _PIPE})),
        MessageType.WORKER_READY: (Channel.LIFECYCLE, dict(session_id=s, payload={})),
        MessageType.WORKER_HEARTBEAT: (Channel.LIFECYCLE, dict(session_id=s, payload={"seq": 3})),
        MessageType.WORKER_FATAL: (Channel.LIFECYCLE, dict(session_id=s,
                                                           payload={"code": "load_failed", "message": "unavailable"})),
        MessageType.OCR_REQUEST: (Channel.DATA, dict(session_id=s, request_id=r, nonce=n, binary=b"img-bytes",
                                                     payload={"image_sha256": "c" * 64, "image_len": 9,
                                                              "width": 4, "height": 4})),
        MessageType.OCR_RESPONSE: (Channel.DATA, dict(session_id=s, request_id=r,
                                                      payload={"blocks": [{"text": "hi", "box": [0.0, 0.0, 1.0, 1.0],
                                                                           "confidence": 0.9}],
                                                               "lines": [{"text": "hi", "box": [0.0, 0.0, 1.0, 1.0],
                                                                          "confidence": None,
                                                                          "words": []}],
                                                               "diagnostics": []})),
        MessageType.ERROR: (Channel.DATA, dict(payload={"code": ErrorCode.INTERNAL.value,
                                                        "message": "failed", "retryable": False})),
    }
    channel, kwargs = table[message_type]
    return channel, p.build_message(message_type, channel=channel, **kwargs)


@pytest.mark.parametrize("message_type", list(MessageType))
def test_every_message_type_round_trips(message_type):
    channel, message = _valid(message_type)
    frame = p.encode_frame(message)
    decoded_json, binary = p.FrameDecoder().feed(frame)[0]
    decoded = p.decode_message(decoded_json, binary, channel=channel)
    assert decoded.type is message_type
    assert decoded.payload == message.payload
    assert decoded.session_id == message.session_id
    assert decoded.request_id == message.request_id
    assert decoded.nonce == message.nonce
    assert decoded.binary == message.binary


# --- envelope strictness -----------------------------------------------------
def _frame_from_object(obj, binary=b""):
    json_bytes = json.dumps(obj).encode("utf-8")
    flags = p._FLAG_HAS_BINARY if binary else 0
    return p._HEADER.pack(p._MAGIC, p.WIRE_VERSION, flags, len(json_bytes), len(binary)) + json_bytes + binary


def _decode_object(obj, *, channel=Channel.CONTROL, binary=b""):
    json_bytes, bin_bytes = p.FrameDecoder().feed(_frame_from_object(obj, binary))[0]
    return p.decode_message(json_bytes, bin_bytes, channel=channel)


def test_unsupported_protocol_version():
    with pytest.raises(ProtocolError) as e:
        _decode_object({"v": 2, "type": "ping", "payload": {}})
    assert e.value.code is ErrorCode.UNSUPPORTED_VERSION


def test_unknown_message_type():
    with pytest.raises(ProtocolError) as e:
        _decode_object({"v": 1, "type": "launch_missiles", "payload": {}})
    assert e.value.code is ErrorCode.UNKNOWN_TYPE


def test_missing_required_envelope_field():
    with pytest.raises(ProtocolError) as e:
        _decode_object({"v": 1, "type": "ping"})  # no payload
    assert e.value.code is ErrorCode.MISSING_FIELD


def test_missing_required_payload_field():
    with pytest.raises(ProtocolError) as e:
        _decode_object({"v": 1, "type": "worker_heartbeat", "session": p.new_session_id(), "payload": {}},
                       channel=Channel.LIFECYCLE)
    assert e.value.code is ErrorCode.MISSING_FIELD


def test_unexpected_envelope_field():
    with pytest.raises(ProtocolError) as e:
        _decode_object({"v": 1, "type": "ping", "payload": {}, "surprise": 1})
    assert e.value.code is ErrorCode.UNEXPECTED_FIELD


def test_unexpected_payload_field():
    with pytest.raises(ProtocolError) as e:
        _decode_object({"v": 1, "type": "ping", "id": p.new_request_id(), "payload": {"extra": 1}})
    assert e.value.code is ErrorCode.UNEXPECTED_FIELD


def test_wrong_field_type():
    with pytest.raises(ProtocolError) as e:
        _decode_object({"v": 1, "type": "ocr_request", "session": p.new_session_id(),
                        "id": p.new_request_id(), "nonce": p.new_nonce(),
                        "payload": {"image_sha256": "c" * 64, "image_len": "9", "width": 4, "height": 4}},
                       channel=Channel.DATA, binary=b"123456789")
    assert e.value.code in (ErrorCode.INVALID_TYPE, ErrorCode.PAYLOAD_MISMATCH)


def test_boolean_is_rejected_where_integer_required():
    with pytest.raises(ProtocolError) as e:
        p.build_message(MessageType.WORKER_HEARTBEAT, channel=Channel.LIFECYCLE,
                        session_id=p.new_session_id(), payload={"seq": True})
    assert e.value.code is ErrorCode.INVALID_TYPE
    with pytest.raises(ProtocolError):
        p.build_message(MessageType.OCR_REQUEST, channel=Channel.DATA, session_id=p.new_session_id(),
                        request_id=p.new_request_id(), nonce=p.new_nonce(), binary=b"x",
                        payload={"image_sha256": "c" * 64, "image_len": True, "width": 1, "height": 1})


def test_version_must_be_int_not_bool():
    with pytest.raises(ProtocolError) as e:
        _decode_object({"v": True, "type": "ping", "payload": {}})
    assert e.value.code is ErrorCode.INVALID_TYPE


@pytest.mark.parametrize("session", ["short", "A" * 32, "g" * 32, "0" * 31, 123])
def test_invalid_session_identifier(session):
    with pytest.raises(ProtocolError) as e:
        _decode_object({"v": 1, "type": "close", "session": session, "payload": {}})
    assert e.value.code in (ErrorCode.INVALID_IDENTIFIER, ErrorCode.INVALID_TYPE)


@pytest.mark.parametrize("nonce", ["", "z" * 64, "a" * 63, "a" * 65])
def test_invalid_nonce_format(nonce):
    with pytest.raises(ProtocolError) as e:
        _decode_object({"v": 1, "type": "worker_config", "session": p.new_session_id(), "nonce": nonce,
                        "payload": {"models": _MODELS, "data_pipe": _PIPE}}, channel=Channel.LIFECYCLE)
    assert e.value.code is ErrorCode.INVALID_NONCE


# --- JSON strictness ---------------------------------------------------------
def test_duplicate_json_keys_rejected():
    with pytest.raises(ProtocolError) as e:
        p.decode_json(b'{"a": 1, "a": 2}')
    assert e.value.code is ErrorCode.DUPLICATE_KEY


def test_invalid_utf8_rejected():
    with pytest.raises(ProtocolError) as e:
        p.decode_json(b'{"a": "\xff\xfe"}')
    assert e.value.code is ErrorCode.INVALID_UTF8


@pytest.mark.parametrize("blob", [b'{"a": NaN}', b'{"a": Infinity}', b'{"a": -Infinity}', b'{"a": 1e999}'])
def test_non_finite_numbers_rejected(blob):
    with pytest.raises(ProtocolError) as e:
        p.decode_json(blob)
    assert e.value.code is ErrorCode.NON_FINITE_NUMBER


def test_malformed_json_rejected():
    with pytest.raises(ProtocolError) as e:
        p.decode_json(b'{not json')
    assert e.value.code is ErrorCode.MALFORMED_JSON


def test_non_object_top_level_rejected():
    with pytest.raises(ProtocolError) as e:
        p.decode_json(b'[1, 2, 3]')
    assert e.value.code is ErrorCode.MALFORMED_JSON


def test_excessive_nesting_rejected():
    deep = "[" * 40 + "]" * 40
    with pytest.raises(ProtocolError) as e:
        p.decode_json(('{"a":' + deep + "}").encode())
    assert e.value.code is ErrorCode.TOO_DEEP


def test_oversized_json_segment_rejected():
    small = p.Limits(max_json_bytes=16)
    with pytest.raises(ProtocolError) as e:
        p.decode_json(b'{"a":"much too long to fit"}', small)
    assert e.value.code is ErrorCode.FRAME_TOO_LARGE


def test_zero_length_json_segment_rejected():
    with pytest.raises(ProtocolError) as e:
        p.decode_json(b"")
    assert e.value.code is ErrorCode.ZERO_LENGTH


# --- framing -----------------------------------------------------------------
def test_bad_magic_rejected():
    frame = bytearray(p.encode_frame(_valid(MessageType.PING)[1]))
    frame[0] = ord("X")
    with pytest.raises(ProtocolError) as e:
        p.FrameDecoder().feed(bytes(frame))
    assert e.value.code is ErrorCode.BAD_MAGIC


def test_unsupported_wire_version_rejected():
    header = p._HEADER.pack(p._MAGIC, 99, 0, 2, 0)
    with pytest.raises(ProtocolError) as e:
        p.FrameDecoder().feed(header + b"{}")
    assert e.value.code is ErrorCode.UNSUPPORTED_VERSION


def test_oversized_frame_rejected_from_header_before_payload():
    small = p.Limits(max_json_bytes=32, max_binary_bytes=32)
    header = p._HEADER.pack(p._MAGIC, p.WIRE_VERSION, 0, 10_000_000, 0)
    decoder = p.FrameDecoder(small)
    with pytest.raises(ProtocolError) as e:
        decoder.feed(header)  # no payload sent; rejected from the header alone
    assert e.value.code is ErrorCode.FRAME_TOO_LARGE


def test_oversized_binary_rejected_from_header():
    small = p.Limits(max_binary_bytes=16)
    header = p._HEADER.pack(p._MAGIC, p.WIRE_VERSION, p._FLAG_HAS_BINARY, 2, 10_000_000)
    with pytest.raises(ProtocolError) as e:
        p.FrameDecoder(small).feed(header)
    assert e.value.code is ErrorCode.FRAME_TOO_LARGE


def test_binary_flag_must_match_length():
    header = p._HEADER.pack(p._MAGIC, p.WIRE_VERSION, p._FLAG_HAS_BINARY, 2, 0)  # flag set, bin_len 0
    with pytest.raises(ProtocolError) as e:
        p.FrameDecoder().feed(header + b"{}")
    assert e.value.code is ErrorCode.INVALID_TYPE


def test_zero_length_json_in_frame_rejected():
    header = p._HEADER.pack(p._MAGIC, p.WIRE_VERSION, 0, 0, 0)
    with pytest.raises(ProtocolError) as e:
        p.FrameDecoder().feed(header)
    assert e.value.code is ErrorCode.ZERO_LENGTH


def test_truncated_header_is_incomplete_not_a_message():
    decoder = p.FrameDecoder()
    assert decoder.feed(b"EKO") == []        # fewer than HEADER_SIZE bytes
    assert decoder.pending_bytes == 3


def test_truncated_payload_is_incomplete_until_complete():
    frame = p.encode_frame(_valid(MessageType.PING)[1])
    decoder = p.FrameDecoder()
    assert decoder.feed(frame[:-1]) == []    # header parsed, payload short by one byte
    assert decoder.pending_bytes == len(frame) - 1
    assert len(decoder.feed(frame[-1:])) == 1  # completes


def test_partial_writes_reassemble_and_multiple_frames_in_one_chunk():
    a = p.encode_frame(_valid(MessageType.PING)[1])
    b = p.encode_frame(_valid(MessageType.PONG)[1])
    decoder = p.FrameDecoder()
    collected = []
    # feed one byte at a time, then both frames at once
    for byte in a:
        collected += decoder.feed(bytes([byte]))
    collected += decoder.feed(b + b)
    assert len(collected) == 3  # one from 'a', two from the doubled 'b'


# --- channel-specific rules --------------------------------------------------
def test_worker_message_rejected_on_control_channel():
    with pytest.raises(ProtocolError) as e:
        p.build_message(MessageType.WORKER_READY, channel=Channel.CONTROL,
                        session_id=p.new_session_id(), payload={})
    assert e.value.code is ErrorCode.WRONG_CHANNEL


def test_ocr_request_rejected_on_control_channel():
    with pytest.raises(ProtocolError) as e:
        _decode_object({"v": 1, "type": "ocr_request", "session": p.new_session_id(),
                        "id": p.new_request_id(), "nonce": p.new_nonce(),
                        "payload": {"image_sha256": "c" * 64, "image_len": 1, "width": 1, "height": 1}},
                       channel=Channel.CONTROL, binary=b"x")
    assert e.value.code is ErrorCode.WRONG_CHANNEL


def test_binary_payload_rejected_for_non_binary_message():
    with pytest.raises(ProtocolError) as e:
        p.build_message(MessageType.PING, channel=Channel.CONTROL, request_id=p.new_request_id(),
                        payload={}, binary=b"nope")
    assert e.value.code is ErrorCode.UNEXPECTED_FIELD


# --- session / nonce semantics ----------------------------------------------
def test_ocr_request_image_length_must_match_binary():
    with pytest.raises(ProtocolError) as e:
        p.build_message(MessageType.OCR_REQUEST, channel=Channel.DATA, session_id=p.new_session_id(),
                        request_id=p.new_request_id(), nonce=p.new_nonce(), binary=b"1234",
                        payload={"image_sha256": "c" * 64, "image_len": 99, "width": 1, "height": 1})
    assert e.value.code is ErrorCode.PAYLOAD_MISMATCH


def test_nonce_constant_time_match_and_mismatch():
    nonce = p.new_nonce()
    assert p.nonce_matches(nonce, nonce) is True
    assert p.nonce_matches(nonce, p.new_nonce()) is False
    assert p.nonce_matches(nonce, "bad") is False          # malformed provided
    assert p.nonce_matches("bad", nonce) is False          # malformed expected


def test_stale_or_missing_session_credentials_rejected():
    # ocr_request without a nonce is rejected at the protocol layer.
    with pytest.raises(ProtocolError) as e:
        _decode_object({"v": 1, "type": "ocr_request", "session": p.new_session_id(),
                        "id": p.new_request_id(),
                        "payload": {"image_sha256": "c" * 64, "image_len": 1, "width": 1, "height": 1}},
                       channel=Channel.DATA, binary=b"x")
    assert e.value.code is ErrorCode.INVALID_NONCE


def test_entropy_of_generated_ids_and_nonce():
    assert len({p.new_session_id() for _ in range(100)}) == 100
    assert len({p.new_nonce() for _ in range(100)}) == 100
    assert len(p.new_nonce()) == 64  # 256-bit


# --- errors ------------------------------------------------------------------
def test_error_message_round_trips_with_correlation():
    rid = p.new_request_id()
    err = ProtocolError(ErrorCode.FRAME_TRUNCATED, "truncated", correlation_id=rid)
    message = err.to_message(channel=Channel.DATA)
    frame = p.encode_frame(message)
    decoded_json, _ = p.FrameDecoder().feed(frame)[0]
    decoded = p.decode_message(decoded_json, channel=Channel.DATA)
    assert decoded.type is MessageType.ERROR
    assert decoded.request_id == rid
    assert decoded.payload["code"] == ErrorCode.FRAME_TRUNCATED.value
    assert decoded.payload["retryable"] is True


def test_invalid_correlation_id_is_dropped_not_echoed():
    err = ProtocolError(ErrorCode.INTERNAL, "boom", correlation_id="not-a-valid-id")
    assert err.correlation_id is None
    message = err.to_message(channel=Channel.DATA)
    assert message.request_id is None


def test_malformed_error_code_type_rejected():
    with pytest.raises(ProtocolError) as e:
        _decode_object({"v": 1, "type": "error", "payload": {"code": 500, "message": "x", "retryable": False}},
                       channel=Channel.DATA)
    assert e.value.code is ErrorCode.INVALID_TYPE


def test_unknown_error_code_string_is_tolerated_as_opaque():
    # Over the wire, 'code' is an opaque string; an unknown code is structurally
    # valid and the receiver maps it to a generic class.
    message = p.build_message(MessageType.ERROR, channel=Channel.DATA,
                              payload={"code": "some_future_code", "message": "x", "retryable": False})
    assert message.payload["code"] == "some_future_code"
    with pytest.raises(ValueError):
        ErrorCode(message.payload["code"])  # not a known code; caller must handle


# --- no secret / path leakage ------------------------------------------------
def test_public_error_never_leaks_internal_detail():
    err = ProtocolError(ErrorCode.INVALID_NONCE, "invalid or missing session nonce",
                        detail="nonce=deadbeef... path=C:\\secret\\models")
    message = err.to_message(channel=Channel.DATA)
    serialized = p.encode_frame(message)
    assert b"deadbeef" not in serialized
    assert b"secret" not in serialized
    assert b"C:\\" not in serialized
    assert message.payload["message"] == "invalid or missing session nonce"


def test_nonce_value_absent_from_validation_errors():
    nonce = p.new_nonce()
    try:
        p.build_message(MessageType.OCR_REQUEST, channel=Channel.DATA, session_id=p.new_session_id(),
                        request_id=p.new_request_id(), nonce=nonce[:-1] + "zz",  # malformed
                        binary=b"x", payload={"image_sha256": "c" * 64, "image_len": 1, "width": 1, "height": 1})
        assert False, "should have raised"
    except ProtocolError as err:
        assert nonce[:10] not in err.public_message


# --- deterministic serialization --------------------------------------------
def test_encoding_is_canonical_and_order_independent():
    a = p.encode_json({"b": 1, "a": 2, "c": {"y": 1, "x": 2}})
    b = p.encode_json({"c": {"x": 2, "y": 1}, "a": 2, "b": 1})
    assert a == b
    assert a == b'{"a":2,"b":1,"c":{"x":2,"y":1}}'


def test_round_trip_is_stable():
    _, message = _valid(MessageType.OCR_RESPONSE)
    once = p.encode_frame(message)
    decoded_json, binary = p.FrameDecoder().feed(once)[0]
    decoded = p.decode_message(decoded_json, binary, channel=Channel.DATA)
    twice = p.encode_frame(decoded)
    assert once == twice
