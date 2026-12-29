"""M-E: bootstrap channel between broker and worker child.

The broker delivers the full ``WorkerStartupConfig`` to the child over an inherited
one-way pipe (broker->child), length-prefixed JSON, NOT via argv or the environment
and NOT via a file on disk — so the session nonce never appears in a process listing
or on disk. The lifecycle handle values ARE carried here (they are not secret; the
child re-validates them and identity is proven by SID).

This is config transport only; it is not a second IPC protocol (the M-B protocol
still governs every lifecycle/data message). The frame here is a fixed 4-byte
big-endian length followed by UTF-8 JSON, bounded to a small maximum.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import struct

from . import protocol
from .worker_config import (
    InheritedHandleSpec, ModelArtifactConfig, ResourceConfig, WorkerStartupConfig,
)

_LEN = struct.Struct(">I")
_MAX_BOOTSTRAP_BYTES = 256 * 1024


class BootstrapError(ValueError):
    """Bootstrap encode/decode or transfer failed. No secrets in the message."""


# --- (de)serialization ------------------------------------------------------
def encode_config(config: WorkerStartupConfig, *, mode: str = "serve",
                  sentinel_handle: int | None = None) -> bytes:
    body = {
        "mode": mode,
        "protocol_version": config.protocol_version,
        "session_id": config.session_id,
        "session_nonce": config.session_nonce,
        "expected_parent_sid": config.expected_parent_sid,
        "expected_broker_sid": config.expected_broker_sid,
        "data_pipe_name": config.data_pipe_name,
        "inherited_handles": [{"role": s.role, "handle": s.handle, "direction": s.direction}
                              for s in config.inherited_handles],
        "models": [{"role": m.role, "model_id": m.model_id, "model_version": m.model_version,
                    "model_dir": m.model_dir, "required_files": list(m.required_files),
                    "sha256_checksums": [list(c) for c in m.sha256_checksums]} for m in config.models],
        "resources": {"heartbeat_interval_seconds": config.resources.heartbeat_interval_seconds,
                      "max_input_bytes": config.resources.max_input_bytes,
                      "max_dimension": config.resources.max_dimension,
                      "max_output_chars": config.resources.max_output_chars,
                      "max_concurrent_requests": config.resources.max_concurrent_requests},
        "sentinel_handle": sentinel_handle,
    }
    data = json.dumps(body, ensure_ascii=True, allow_nan=False).encode("utf-8")
    if len(data) > _MAX_BOOTSTRAP_BYTES:
        raise BootstrapError("bootstrap configuration too large")
    return data


def decode_config(data: bytes) -> tuple[WorkerStartupConfig, dict]:
    """Return (startup_config, extras) where extras has mode + sentinel_handle."""
    if len(data) > _MAX_BOOTSTRAP_BYTES:
        raise BootstrapError("bootstrap configuration too large")
    try:
        body = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise BootstrapError("bootstrap configuration is malformed") from None
    if type(body) is not dict:
        raise BootstrapError("bootstrap configuration is malformed")
    try:
        handles = tuple(InheritedHandleSpec(role=h["role"], handle=h["handle"], direction=h["direction"])
                        for h in body["inherited_handles"])
        models = tuple(ModelArtifactConfig(
            role=m["role"], model_id=m["model_id"], model_version=m["model_version"],
            model_dir=m["model_dir"], required_files=tuple(m["required_files"]),
            sha256_checksums=tuple(tuple(c) for c in m["sha256_checksums"])) for m in body["models"])
        res = body["resources"]
        resources = ResourceConfig(
            heartbeat_interval_seconds=res["heartbeat_interval_seconds"],
            max_input_bytes=res["max_input_bytes"], max_dimension=res["max_dimension"],
            max_output_chars=res["max_output_chars"], max_concurrent_requests=res["max_concurrent_requests"])
        config = WorkerStartupConfig(
            protocol_version=body["protocol_version"], session_id=body["session_id"],
            session_nonce=body["session_nonce"], expected_parent_sid=body["expected_parent_sid"],
            expected_broker_sid=body["expected_broker_sid"], data_pipe_name=body["data_pipe_name"],
            inherited_handles=handles, models=models, resources=resources)
    except (KeyError, TypeError, ValueError) as exc:
        raise BootstrapError(f"bootstrap configuration rejected: {type(exc).__name__}") from None
    extras = {"mode": body.get("mode", "serve"), "sentinel_handle": body.get("sentinel_handle")}
    return config, extras


# --- raw-handle length-prefixed transfer ------------------------------------
def _k32():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.WriteFile.argtypes = [wintypes.HANDLE, ctypes.c_char_p, wintypes.DWORD,
                            ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    k.WriteFile.restype = wintypes.BOOL
    k.ReadFile.argtypes = [wintypes.HANDLE, ctypes.c_char_p, wintypes.DWORD,
                           ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    k.ReadFile.restype = wintypes.BOOL
    return k


_RAW = _k32()


def write_bootstrap(handle: int, payload: bytes) -> None:
    frame = _LEN.pack(len(payload)) + payload
    view = memoryview(frame)
    total = 0
    while total < len(frame):
        written = wintypes.DWORD()
        chunk = bytes(view[total:])
        if not _RAW.WriteFile(wintypes.HANDLE(handle), chunk, len(chunk), ctypes.byref(written), None):
            raise BootstrapError("bootstrap write failed")
        if written.value == 0:
            raise BootstrapError("bootstrap write made no progress")
        total += written.value


def read_bootstrap(handle: int) -> bytes:
    header = _read_exact(handle, _LEN.size)
    (length,) = _LEN.unpack(header)
    if length > _MAX_BOOTSTRAP_BYTES:
        raise BootstrapError("bootstrap configuration too large")
    return _read_exact(handle, length)


def _read_exact(handle: int, count: int) -> bytes:
    out = bytearray()
    buffer = ctypes.create_string_buffer(65536)
    while len(out) < count:
        want = min(count - len(out), 65536)
        read = wintypes.DWORD()
        if not _RAW.ReadFile(wintypes.HANDLE(handle), buffer, want, ctypes.byref(read), None):
            raise BootstrapError("bootstrap read failed")
        if read.value == 0:
            raise BootstrapError("bootstrap channel closed early")
        out += buffer.raw[:read.value]
    return bytes(out)
