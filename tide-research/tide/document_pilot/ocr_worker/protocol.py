"""M-B: strict, versioned, bounded IPC protocol contract for the OCR worker.

This module is the single source of truth for the message formats exchanged over
the three D.2 channels (parent<->broker control, broker<->worker lifecycle,
parent<->worker data). It is pure Python with no Win32 and no I/O, so it is
testable cross-platform; later milestones (M-C transport, M-D worker, M-E broker,
M-F parent engine) implement the actual pipe plumbing against this contract and
must not invent incompatible formats.

Layers, kept independent:

* **Framing** -- ``encode_frame`` / :class:`FrameDecoder`. A deterministic,
  length-prefixed binary frame carrying one JSON envelope segment and an optional
  binary payload segment (image bytes are *not* base64'd into JSON). Oversized
  frames are rejected from the fixed header, before any payload is buffered;
  partial reads are supported and one pipe read is never assumed to be one frame.
* **Serialization** -- strict UTF-8 JSON: duplicate keys, non-finite numbers,
  invalid UTF-8, excessive nesting and malformed input are all rejected; no
  pickle/eval. Encoding is canonical (sorted keys, compact separators).
* **Semantics** -- a versioned :class:`Message` envelope validated against a
  per-type, per-channel :data:`MESSAGE_SPECS` table. Unknown types, wrong
  channels, missing/unexpected fields, wrong field types (including ``bool``
  where ``int`` is required) and bad identifiers/nonces are rejected.

Security note: nonce validation here is a *protocol-level* session binding only.
It does NOT replace OS-level peer authentication (Windows pipe DACLs and client
SID checks), which belong to M-C/M-E. See docs/m1-9-5d2-m-b-ipc-protocol.md.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import hmac
import json
import re
import secrets
import struct

# --- versions ---------------------------------------------------------------
PROTOCOL_VERSION = 1          # semantic envelope version (inside the JSON)
SUPPORTED_VERSIONS = frozenset({1})
WIRE_VERSION = 1              # framing/wire version (in the binary header)
_MAGIC = b"EKO1"

# --- bounds -----------------------------------------------------------------
_HEADER = struct.Struct(">4sBBII")   # magic, wire_version, flags, json_len, bin_len
HEADER_SIZE = _HEADER.size           # 14 bytes
_FLAG_HAS_BINARY = 0x01


@dataclass(frozen=True)
class Limits:
    """Bounded, configurable protocol limits."""
    max_json_bytes: int = 4 * 1024 * 1024        # JSON envelope segment
    max_binary_bytes: int = 20_000_000           # image payload (aligns with OCRLimits.max_input_bytes)
    max_depth: int = 32                           # JSON nesting depth
    max_text_chars: int = 200_000                 # per text field

    @property
    def max_frame_bytes(self) -> int:
        return HEADER_SIZE + self.max_json_bytes + self.max_binary_bytes


DEFAULT_LIMITS = Limits()

# --- identifier / nonce formats ---------------------------------------------
_SESSION_RE = re.compile(r"\A[0-9a-f]{32}\Z")   # 128-bit, lowercase hex
_REQUEST_RE = re.compile(r"\A[0-9a-f]{32}\Z")   # 128-bit, lowercase hex
_NONCE_RE = re.compile(r"\A[0-9a-f]{64}\Z")     # 256-bit, lowercase hex
_PIPE_NAME_RE = re.compile(r"\A\\\\\.\\pipe\\ekos-ocr-data-[0-9a-f]{32}\Z")
_ROLES = frozenset({"detection", "recognition", "textline_orientation"})


def new_session_id() -> str:
    return secrets.token_hex(16)


def new_request_id() -> str:
    return secrets.token_hex(16)


def new_nonce() -> str:
    """A fresh 256-bit session nonce (minimum entropy 256 bits)."""
    return secrets.token_hex(32)


def nonce_matches(expected: str, provided: str) -> bool:
    """Constant-time nonce comparison; both must be valid nonce strings."""
    if not (isinstance(expected, str) and isinstance(provided, str)
            and _NONCE_RE.match(expected) and _NONCE_RE.match(provided)):
        return False
    return hmac.compare_digest(expected, provided)


# --- channels, types, error codes -------------------------------------------
class Channel(int, Enum):
    CONTROL = 1    # parent <-> broker
    LIFECYCLE = 2  # broker <-> worker
    DATA = 3       # parent <-> worker


class MessageType(str, Enum):
    OPEN_SESSION = "open_session"
    OPEN_SESSION_ACK = "open_session_ack"
    CANCEL = "cancel"
    CLOSE = "close"
    PING = "ping"
    PONG = "pong"
    WORKER_CONFIG = "worker_config"
    WORKER_READY = "worker_ready"
    WORKER_HEARTBEAT = "worker_heartbeat"
    WORKER_FATAL = "worker_fatal"
    OCR_REQUEST = "ocr_request"
    OCR_RESPONSE = "ocr_response"
    ERROR = "error"


class ErrorCode(str, Enum):
    UNSUPPORTED_VERSION = "unsupported_version"
    UNKNOWN_TYPE = "unknown_type"
    WRONG_CHANNEL = "wrong_channel"
    MISSING_FIELD = "missing_field"
    UNEXPECTED_FIELD = "unexpected_field"
    INVALID_TYPE = "invalid_type"
    INVALID_IDENTIFIER = "invalid_identifier"
    INVALID_NONCE = "invalid_nonce"
    NONCE_MISMATCH = "nonce_mismatch"
    MALFORMED_JSON = "malformed_json"
    INVALID_UTF8 = "invalid_utf8"
    DUPLICATE_KEY = "duplicate_key"
    NON_FINITE_NUMBER = "non_finite_number"
    TOO_DEEP = "too_deep"
    FRAME_TOO_LARGE = "frame_too_large"
    FRAME_TRUNCATED = "frame_truncated"
    BAD_MAGIC = "bad_magic"
    ZERO_LENGTH = "zero_length"
    PAYLOAD_MISMATCH = "payload_mismatch"
    INVALID_STATE = "invalid_state"
    INTERNAL = "internal"


_RETRYABLE = frozenset({ErrorCode.FRAME_TRUNCATED})  # transport hiccups may be retried


class ProtocolError(Exception):
    """A protocol violation. ``public_message`` is safe to send over IPC.

    ``detail`` is an internal-only diagnostic that is never serialized into an
    ``error`` message, so filesystem paths, nonces and secrets cannot leak.
    """
    def __init__(self, code: ErrorCode, public_message: str, *,
                 correlation_id: str | None = None, retryable: bool | None = None,
                 detail: str | None = None):
        super().__init__(public_message)
        self.code = code
        self.public_message = public_message
        self.correlation_id = correlation_id if (correlation_id and _REQUEST_RE.match(correlation_id)) else None
        self.retryable = (code in _RETRYABLE) if retryable is None else bool(retryable)
        self._detail = detail  # internal only; intentionally not exposed by to_message()

    def to_message(self, *, channel: Channel) -> "Message":
        """Build a safe ``error`` envelope (no internal detail, no secrets)."""
        return build_message(
            MessageType.ERROR, channel=channel,
            request_id=self.correlation_id,
            payload={"code": self.code.value, "message": self.public_message,
                     "retryable": self.retryable})


# --- field validators -------------------------------------------------------
def _is_int(value: object) -> bool:
    # bool is a subclass of int; reject it explicitly.
    return type(value) is int


def _is_bool(value: object) -> bool:
    return type(value) is bool


def _is_str(value: object) -> bool:
    return type(value) is str


def _is_nonneg_int(value: object) -> bool:
    return _is_int(value) and value >= 0


def _check_text(value: object, limits: Limits) -> bool:
    return _is_str(value) and len(value) <= limits.max_text_chars


def _check_box(value: object) -> bool:
    if not (type(value) in (list, tuple) and len(value) == 4):
        return False
    for number in value:
        if type(number) not in (int, float) or isinstance(number, bool):
            return False
        if number != number or number in (float("inf"), float("-inf")):
            return False
    return True


def _check_confidence(value: object) -> bool:
    if value is None:
        return True
    if type(value) not in (int, float) or isinstance(value, bool):
        return False
    return value == value and value not in (float("inf"), float("-inf"))


def _check_model_set(value: object) -> bool:
    if type(value) is not dict or not value:
        return False
    for role, spec in value.items():
        if role not in _ROLES or type(spec) is not dict:
            return False
        if set(spec) != {"name", "fingerprint", "version"}:
            return False
        if not (_is_str(spec["name"]) and spec["name"]
                and _is_str(spec["version"]) and spec["version"]
                and _is_str(spec["fingerprint"]) and re.match(r"\A[0-9a-f]{64}\Z", spec["fingerprint"])):
            return False
    return True


def _check_text_blocks(value: object, limits: Limits) -> bool:
    if type(value) is not list:
        return False
    for block in value:
        if type(block) is not dict or set(block) != {"text", "box", "confidence"}:
            return False
        if not (_check_text(block["text"], limits) and _check_box(block["box"])
                and _check_confidence(block["confidence"])):
            return False
    return True


def _check_lines(value: object, limits: Limits) -> bool:
    if type(value) is not list:
        return False
    for line in value:
        if type(line) is not dict or set(line) != {"text", "box", "confidence", "words"}:
            return False
        if not (_check_text(line["text"], limits) and _check_box(line["box"])
                and _check_confidence(line["confidence"]) and _check_text_blocks(line["words"], limits)):
            return False
    return True


def _check_diagnostics(value: object, limits: Limits) -> bool:
    if type(value) is not list:
        return False
    for item in value:
        if type(item) is not dict or set(item) != {"code", "message", "severity"}:
            return False
        if not (_is_str(item["code"]) and _check_text(item["message"], limits)
                and item["severity"] in ("info", "warning", "error")):
            return False
    return True


# --- message specification table --------------------------------------------
@dataclass(frozen=True)
class MessageSpec:
    channels: frozenset           # which Channel values may carry this type
    needs_session: bool
    needs_request_id: bool
    needs_nonce: bool
    allow_binary: bool
    required_payload: tuple       # (field_name, validator(value, limits) -> bool)
    optional_payload: tuple = ()
    optional_request_id: bool = False  # request id allowed (as a correlation id) but not required


def _v(fn):
    """Adapt a one-arg validator to the (value, limits) signature."""
    return lambda value, limits: fn(value)


MESSAGE_SPECS: dict[MessageType, MessageSpec] = {
    MessageType.OPEN_SESSION: MessageSpec(
        frozenset({Channel.CONTROL}), needs_session=False, needs_request_id=True,
        needs_nonce=False, allow_binary=False,
        required_payload=(("models", _v(_check_model_set)),)),
    MessageType.OPEN_SESSION_ACK: MessageSpec(
        frozenset({Channel.CONTROL}), needs_session=True, needs_request_id=True,
        needs_nonce=True, allow_binary=False,
        required_payload=(("data_pipe", _v(lambda value: _is_str(value) and bool(_PIPE_NAME_RE.match(value)))),)),
    MessageType.CANCEL: MessageSpec(
        frozenset({Channel.CONTROL}), needs_session=True, needs_request_id=True,
        needs_nonce=False, allow_binary=False,
        required_payload=(("target_request_id", _v(lambda value: _is_str(value) and bool(_REQUEST_RE.match(value)))),)),
    MessageType.CLOSE: MessageSpec(
        frozenset({Channel.CONTROL}), needs_session=True, needs_request_id=False,
        needs_nonce=False, allow_binary=False, required_payload=()),
    MessageType.PING: MessageSpec(
        frozenset({Channel.CONTROL}), needs_session=False, needs_request_id=True,
        needs_nonce=False, allow_binary=False, required_payload=()),
    MessageType.PONG: MessageSpec(
        frozenset({Channel.CONTROL}), needs_session=False, needs_request_id=True,
        needs_nonce=False, allow_binary=False, required_payload=()),
    MessageType.WORKER_CONFIG: MessageSpec(
        frozenset({Channel.LIFECYCLE}), needs_session=True, needs_request_id=False,
        needs_nonce=True, allow_binary=False,
        required_payload=(("models", _v(_check_model_set)),
                          ("data_pipe", _v(lambda value: _is_str(value) and bool(_PIPE_NAME_RE.match(value)))))),
    MessageType.WORKER_READY: MessageSpec(
        frozenset({Channel.LIFECYCLE}), needs_session=True, needs_request_id=False,
        needs_nonce=False, allow_binary=False, required_payload=()),
    MessageType.WORKER_HEARTBEAT: MessageSpec(
        frozenset({Channel.LIFECYCLE}), needs_session=True, needs_request_id=False,
        needs_nonce=False, allow_binary=False,
        required_payload=(("seq", _v(_is_nonneg_int)),)),
    MessageType.WORKER_FATAL: MessageSpec(
        frozenset({Channel.LIFECYCLE}), needs_session=True, needs_request_id=False,
        needs_nonce=False, allow_binary=False,
        required_payload=(("code", _v(lambda value: _is_str(value))),
                          ("message", _check_text))),
    MessageType.OCR_REQUEST: MessageSpec(
        frozenset({Channel.DATA}), needs_session=True, needs_request_id=True,
        needs_nonce=True, allow_binary=True,
        required_payload=(("image_sha256", _v(lambda value: _is_str(value) and bool(re.match(r"\A[0-9a-f]{64}\Z", value)))),
                          ("image_len", _v(lambda value: _is_int(value) and value > 0)),
                          ("width", _v(lambda value: _is_int(value) and value > 0)),
                          ("height", _v(lambda value: _is_int(value) and value > 0)))),
    MessageType.OCR_RESPONSE: MessageSpec(
        frozenset({Channel.DATA}), needs_session=True, needs_request_id=True,
        needs_nonce=False, allow_binary=False,
        required_payload=(("blocks", _check_text_blocks), ("lines", _check_lines),
                          ("diagnostics", _check_diagnostics))),
    MessageType.ERROR: MessageSpec(
        frozenset({Channel.CONTROL, Channel.DATA}), needs_session=False, needs_request_id=False,
        needs_nonce=False, allow_binary=False,
        required_payload=(("code", _v(lambda value: _is_str(value))),
                          ("message", _check_text), ("retryable", _v(_is_bool))),
        optional_request_id=True),
}


# --- envelope ---------------------------------------------------------------
@dataclass(frozen=True)
class Message:
    type: MessageType
    payload: dict
    session_id: str | None = None
    request_id: str | None = None
    nonce: str | None = None
    binary: bytes = b""
    version: int = PROTOCOL_VERSION


def build_message(message_type, *, channel, payload=None, session_id=None,
                  request_id=None, nonce=None, binary=b"", limits=DEFAULT_LIMITS) -> Message:
    """Validate and construct a message; raises :class:`ProtocolError` if invalid.

    Senders build through this function so an invalid message is never emitted.
    """
    message = Message(type=MessageType(message_type) if not isinstance(message_type, MessageType) else message_type,
                      payload=dict(payload or {}), session_id=session_id, request_id=request_id,
                      nonce=nonce, binary=binary or b"")
    _validate(message, channel=Channel(channel), limits=limits)
    return message


def _validate(message: Message, *, channel: Channel, limits: Limits) -> None:
    spec = MESSAGE_SPECS.get(message.type)
    if spec is None:
        raise ProtocolError(ErrorCode.UNKNOWN_TYPE, "unknown message type")
    if channel not in spec.channels:
        raise ProtocolError(ErrorCode.WRONG_CHANNEL, "message type not allowed on this channel",
                            correlation_id=message.request_id)
    # identifiers
    if spec.needs_session:
        if not (_is_str(message.session_id) and _SESSION_RE.match(message.session_id or "")):
            raise ProtocolError(ErrorCode.INVALID_IDENTIFIER, "invalid or missing session identifier")
    elif message.session_id is not None:
        raise ProtocolError(ErrorCode.UNEXPECTED_FIELD, "session identifier not allowed for this message")
    if spec.needs_request_id:
        if not (_is_str(message.request_id) and _REQUEST_RE.match(message.request_id or "")):
            raise ProtocolError(ErrorCode.INVALID_IDENTIFIER, "invalid or missing request identifier")
    elif message.request_id is not None:
        if not spec.optional_request_id:
            raise ProtocolError(ErrorCode.UNEXPECTED_FIELD, "request identifier not allowed for this message")
        if not (_is_str(message.request_id) and _REQUEST_RE.match(message.request_id or "")):
            raise ProtocolError(ErrorCode.INVALID_IDENTIFIER, "invalid correlation identifier")
    if spec.needs_nonce:
        if not (_is_str(message.nonce) and _NONCE_RE.match(message.nonce or "")):
            raise ProtocolError(ErrorCode.INVALID_NONCE, "invalid or missing session nonce")
    elif message.nonce is not None:
        raise ProtocolError(ErrorCode.UNEXPECTED_FIELD, "nonce not allowed for this message")
    # binary
    if message.binary and not spec.allow_binary:
        raise ProtocolError(ErrorCode.UNEXPECTED_FIELD, "binary payload not allowed for this message")
    if len(message.binary) > limits.max_binary_bytes:
        raise ProtocolError(ErrorCode.FRAME_TOO_LARGE, "binary payload exceeds the limit")
    # payload: exact key set, each field validated
    if type(message.payload) is not dict:
        raise ProtocolError(ErrorCode.INVALID_TYPE, "payload must be an object")
    required = {name for name, _ in spec.required_payload}
    optional = {name for name, _ in spec.optional_payload}
    present = set(message.payload)
    missing = required - present
    if missing:
        raise ProtocolError(ErrorCode.MISSING_FIELD, "required payload field is missing")
    unexpected = present - required - optional
    if unexpected:
        raise ProtocolError(ErrorCode.UNEXPECTED_FIELD, "unexpected payload field")
    for name, validator in (*spec.required_payload, *spec.optional_payload):
        if name in message.payload and not validator(message.payload[name], limits):
            raise ProtocolError(ErrorCode.INVALID_TYPE, "invalid payload field value")
    # OCR request binary must match declared length
    if message.type is MessageType.OCR_REQUEST and len(message.binary) != message.payload["image_len"]:
        raise ProtocolError(ErrorCode.PAYLOAD_MISMATCH, "image length does not match the binary payload",
                            correlation_id=message.request_id)


# --- strict JSON ------------------------------------------------------------
def _no_duplicate_keys(pairs):
    seen = {}
    for key, value in pairs:
        if key in seen:
            raise ProtocolError(ErrorCode.DUPLICATE_KEY, "duplicate object key")
        seen[key] = value
    return seen


def _reject_constant(_token):
    raise ProtocolError(ErrorCode.NON_FINITE_NUMBER, "non-finite number not allowed")


def _assert_bounded_depth(obj, limit: int) -> None:
    stack = [(obj, 1)]
    while stack:
        current, depth = stack.pop()
        if depth > limit:
            raise ProtocolError(ErrorCode.TOO_DEEP, "message nesting too deep")
        if type(current) is dict:
            for value in current.values():
                stack.append((value, depth + 1))
        elif type(current) is list:
            for value in current:
                stack.append((value, depth + 1))
        elif type(current) is float and (current != current or current in (float("inf"), float("-inf"))):
            raise ProtocolError(ErrorCode.NON_FINITE_NUMBER, "non-finite number not allowed")


def decode_json(data: bytes, limits: Limits = DEFAULT_LIMITS) -> dict:
    if len(data) < 1:
        raise ProtocolError(ErrorCode.ZERO_LENGTH, "empty JSON segment")
    if len(data) > limits.max_json_bytes:
        raise ProtocolError(ErrorCode.FRAME_TOO_LARGE, "JSON segment exceeds the limit")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise ProtocolError(ErrorCode.INVALID_UTF8, "invalid UTF-8 in message") from None
    try:
        obj = json.loads(text, object_pairs_hook=_no_duplicate_keys, parse_constant=_reject_constant)
    except ProtocolError:
        raise
    except (ValueError, RecursionError):
        raise ProtocolError(ErrorCode.MALFORMED_JSON, "malformed JSON") from None
    if type(obj) is not dict:
        raise ProtocolError(ErrorCode.MALFORMED_JSON, "top-level JSON must be an object")
    _assert_bounded_depth(obj, limits.max_depth)
    return obj


def encode_json(obj: dict) -> bytes:
    """Canonical UTF-8 JSON: sorted keys, compact separators, no NaN/Infinity."""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


# --- envelope <-> JSON object ------------------------------------------------
_ENVELOPE_KEYS = {"v", "type", "session", "id", "nonce", "payload"}


def _message_to_object(message: Message) -> dict:
    obj = {"v": message.version, "type": message.type.value, "payload": message.payload}
    if message.session_id is not None:
        obj["session"] = message.session_id
    if message.request_id is not None:
        obj["id"] = message.request_id
    if message.nonce is not None:
        obj["nonce"] = message.nonce
    return obj


def decode_message(json_bytes: bytes, binary: bytes = b"", *, channel, limits: Limits = DEFAULT_LIMITS) -> Message:
    """Validate a JSON envelope (and optional binary payload) into a Message."""
    channel = Channel(channel)
    obj = decode_json(json_bytes, limits)
    extra = set(obj) - _ENVELOPE_KEYS
    if extra:
        raise ProtocolError(ErrorCode.UNEXPECTED_FIELD, "unexpected envelope field")
    if "v" not in obj or "type" not in obj or "payload" not in obj:
        raise ProtocolError(ErrorCode.MISSING_FIELD, "missing required envelope field")
    if not _is_int(obj["v"]):
        raise ProtocolError(ErrorCode.INVALID_TYPE, "protocol version must be an integer")
    if obj["v"] not in SUPPORTED_VERSIONS:
        raise ProtocolError(ErrorCode.UNSUPPORTED_VERSION, "unsupported protocol version")
    if not _is_str(obj["type"]):
        raise ProtocolError(ErrorCode.INVALID_TYPE, "message type must be a string")
    try:
        message_type = MessageType(obj["type"])
    except ValueError:
        raise ProtocolError(ErrorCode.UNKNOWN_TYPE, "unknown message type") from None
    message = Message(type=message_type, payload=obj["payload"],
                      session_id=obj.get("session"), request_id=obj.get("id"),
                      nonce=obj.get("nonce"), binary=binary, version=obj["v"])
    _validate(message, channel=channel, limits=limits)
    return message


# --- framing ----------------------------------------------------------------
def encode_frame(message: Message, limits: Limits = DEFAULT_LIMITS) -> bytes:
    """Serialize a message into one bounded, length-prefixed binary frame."""
    json_bytes = encode_json(_message_to_object(message))
    if len(json_bytes) > limits.max_json_bytes:
        raise ProtocolError(ErrorCode.FRAME_TOO_LARGE, "JSON segment exceeds the limit")
    if len(message.binary) > limits.max_binary_bytes:
        raise ProtocolError(ErrorCode.FRAME_TOO_LARGE, "binary payload exceeds the limit")
    flags = _FLAG_HAS_BINARY if message.binary else 0
    header = _HEADER.pack(_MAGIC, WIRE_VERSION, flags, len(json_bytes), len(message.binary))
    return header + json_bytes + message.binary


class FrameDecoder:
    """Streaming frame decoder. ``feed`` accepts arbitrary byte chunks (one pipe
    read is never assumed to be one frame) and yields ``(json_bytes, binary)``
    tuples for each complete frame. Buffering is bounded by ``max_frame_bytes``:
    declared sizes are validated from the fixed header before the payload is
    accumulated, so an oversized frame is rejected without allocating it."""

    def __init__(self, limits: Limits = DEFAULT_LIMITS):
        self._limits = limits
        self._buffer = bytearray()
        self._need: int | None = None          # total bytes for the current frame
        self._json_len = 0
        self._bin_len = 0

    def feed(self, chunk: bytes):
        # Each call drains all complete frames, so the buffer never holds more
        # than the input plus one partial frame; a single frame's declared size is
        # validated against the limits in _parse_header before its payload is
        # accumulated, so one oversized frame is rejected without allocating it.
        if chunk:
            self._buffer.extend(chunk)
        frames = []
        while True:
            if self._need is None:
                if len(self._buffer) < HEADER_SIZE:
                    break
                self._parse_header()
            if self._need is None or len(self._buffer) < self._need:
                break
            frame = bytes(self._buffer[:self._need])
            del self._buffer[:self._need]
            json_bytes = frame[HEADER_SIZE:HEADER_SIZE + self._json_len]
            binary = frame[HEADER_SIZE + self._json_len:self._need]
            self._need = None
            frames.append((json_bytes, binary))
        return frames

    def _parse_header(self) -> None:
        magic, wire, flags, json_len, bin_len = _HEADER.unpack(bytes(self._buffer[:HEADER_SIZE]))
        if magic != _MAGIC:
            raise ProtocolError(ErrorCode.BAD_MAGIC, "bad frame magic")
        if wire != WIRE_VERSION:
            raise ProtocolError(ErrorCode.UNSUPPORTED_VERSION, "unsupported wire version")
        if json_len < 1:
            raise ProtocolError(ErrorCode.ZERO_LENGTH, "empty JSON segment")
        if json_len > self._limits.max_json_bytes:
            raise ProtocolError(ErrorCode.FRAME_TOO_LARGE, "JSON segment exceeds the limit")
        if bin_len > self._limits.max_binary_bytes:
            raise ProtocolError(ErrorCode.FRAME_TOO_LARGE, "binary payload exceeds the limit")
        has_binary = bool(flags & _FLAG_HAS_BINARY)
        if has_binary != (bin_len > 0):
            raise ProtocolError(ErrorCode.INVALID_TYPE, "binary flag does not match payload length")
        if flags & ~_FLAG_HAS_BINARY:
            raise ProtocolError(ErrorCode.INVALID_TYPE, "unknown frame flags")
        self._json_len = json_len
        self._bin_len = bin_len
        self._need = HEADER_SIZE + json_len + bin_len

    @property
    def pending_bytes(self) -> int:
        """Bytes currently buffered (bounded by one frame)."""
        return len(self._buffer)


def iter_messages(decoder: FrameDecoder, chunk: bytes, *, channel, limits: Limits = DEFAULT_LIMITS):
    """Convenience: feed a chunk and yield fully validated Messages for a channel."""
    for json_bytes, binary in decoder.feed(chunk):
        yield decode_message(json_bytes, binary, channel=channel, limits=limits)
