"""M-D: strict startup configuration for the isolated OCR worker.

This is the out-of-band contract the broker (M-E) hands the worker at spawn. It is
kept rigorously separate from untrusted OCR request payloads: nothing here is ever
derived from an ``ocr_request``. Validation fails closed on any missing, unexpected,
mistyped, duplicated or out-of-range field.

Secrets discipline: this module never logs. The session nonce, model filesystem
paths and SIDs live only in the returned objects; callers must not echo them into
diagnostics (see ``worker_main`` for the text-free error boundary).

Model *approval* (fingerprint ∈ APPROVED_MODELS) is deliberately a separate,
explicit step (:meth:`WorkerStartupConfig.assert_models_approved`) rather than part
of construction, so the approval set can be supplied explicitly and so tests can
exercise the shape validation without real approved artifacts. No model is approved
in the shipped ``APPROVED_MODELS`` table, so a real production config is refused
until an artifact is reviewed — that is intended.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re

from . import protocol
from ..paddleocr_engine import (
    APPROVED_MODELS, METADATA_FILES, RUNTIME_FILES, LocalModelManifest, model_fingerprint,
)

_SID_RE = re.compile(r"\AS-1-\d+(?:-\d+)*\Z")
_HANDLE_ROLES = ("lifecycle_read", "lifecycle_write")
_HANDLE_DIRECTION = {"lifecycle_read": "read", "lifecycle_write": "write"}
# Hard ceilings the worker config may not exceed (align with OCRLimits / M-B limits).
_MAX_INPUT_BYTES = protocol.DEFAULT_LIMITS.max_binary_bytes      # 20_000_000
_MAX_DIMENSION = 12000
_MAX_OUTPUT_CHARS = protocol.DEFAULT_LIMITS.max_text_chars       # 200_000
_MIN_HEARTBEAT_S = 0.1
_MAX_HEARTBEAT_S = 300.0


class WorkerConfigError(ValueError):
    """A worker startup configuration is invalid. Messages carry no secrets/paths."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise WorkerConfigError(message)


@dataclass(frozen=True)
class InheritedHandleSpec:
    """One handle the broker is authorized to pass to the worker.

    ``handle`` is the integer value the broker inherits into the worker. The worker
    accepts *only* the exact handles listed here (see ``worker_handles``). Exact
    inheritance (that this value truly came from the broker via STARTUPINFOEX and
    nothing else) cannot be proven worker-side and is an M-E obligation.
    """
    role: str
    handle: int
    direction: str

    def __post_init__(self):
        _require(self.role in _HANDLE_ROLES, "unknown inherited handle role")
        _require(type(self.handle) is int and self.handle > 0, "invalid inherited handle value")
        _require(self.direction == _HANDLE_DIRECTION[self.role], "inherited handle direction mismatch")


@dataclass(frozen=True)
class ModelArtifactConfig:
    """Staging configuration for one model role (mirrors LocalModelManifest fields)."""
    role: str
    model_id: str
    model_version: str
    model_dir: str
    required_files: tuple[str, ...]
    sha256_checksums: tuple[tuple[str, str], ...]

    def __post_init__(self):
        _require(self.role in protocol._ROLES, "unsupported model role")
        _require(type(self.model_id) is str and bool(self.model_id.strip()), "invalid model id")
        _require(type(self.model_version) is str and bool(self.model_version.strip()), "invalid model version")
        _require(type(self.model_dir) is str and bool(self.model_dir.strip()) and "://" not in self.model_dir,
                 "model_dir must be an explicit local path")
        _require(type(self.required_files) is tuple and bool(self.required_files), "required_files must be a tuple")
        allowed = set(RUNTIME_FILES) | set(METADATA_FILES)
        seen: set[str] = set()
        for name in self.required_files:
            _require(type(name) is str and name in allowed and name not in seen, "invalid required file entry")
            seen.add(name)
        _require(seen.issuperset(RUNTIME_FILES), "required_files must list every runtime file")
        _require(type(self.sha256_checksums) is tuple and bool(self.sha256_checksums), "checksums must be a tuple")
        digest_map: dict[str, str] = {}
        for item in self.sha256_checksums:
            _require(type(item) is tuple and len(item) == 2, "invalid checksum entry")
            name, digest = item
            _require(type(name) is str and type(digest) is str
                     and bool(re.match(r"\A[0-9a-f]{64}\Z", digest)), "invalid checksum entry")
            _require(name not in digest_map, "duplicate checksum entry")
            digest_map[name] = digest
        _require(set(digest_map) == seen, "checksums must match required_files exactly")

    def to_manifest(self) -> LocalModelManifest:
        """Build the engine's manifest (re-validated by LocalModelManifest itself)."""
        return LocalModelManifest(
            model_id=self.model_id, model_version=self.model_version, model_dir=self.model_dir,
            required_files=self.required_files, sha256_checksums=self.sha256_checksums)

    def fingerprint(self) -> str:
        return model_fingerprint(self.to_manifest())


@dataclass(frozen=True)
class ResourceConfig:
    """Advisory, worker-enforced bounds. These are NOT an OS security boundary:
    CPU/memory/wall-clock enforcement is the broker's Job Object + supervision (M-E).
    """
    heartbeat_interval_seconds: float = 2.0
    max_input_bytes: int = _MAX_INPUT_BYTES
    max_dimension: int = _MAX_DIMENSION
    max_output_chars: int = _MAX_OUTPUT_CHARS
    max_concurrent_requests: int = 1  # one request at a time per worker, by contract

    def __post_init__(self):
        hb = self.heartbeat_interval_seconds
        _require(type(hb) in (int, float) and hb == hb and _MIN_HEARTBEAT_S <= hb <= _MAX_HEARTBEAT_S,
                 "heartbeat interval out of range")
        _require(type(self.max_input_bytes) is int and 1 <= self.max_input_bytes <= _MAX_INPUT_BYTES,
                 "max_input_bytes out of range")
        _require(type(self.max_dimension) is int and 1 <= self.max_dimension <= _MAX_DIMENSION,
                 "max_dimension out of range")
        _require(type(self.max_output_chars) is int and 1 <= self.max_output_chars <= _MAX_OUTPUT_CHARS,
                 "max_output_chars out of range")
        _require(self.max_concurrent_requests == 1, "worker processes exactly one request at a time")


@dataclass(frozen=True)
class WorkerStartupConfig:
    """The complete, validated worker startup contract."""
    protocol_version: int
    session_id: str
    session_nonce: str
    expected_parent_sid: str
    expected_broker_sid: str
    data_pipe_name: str
    inherited_handles: tuple[InheritedHandleSpec, ...]
    models: tuple[ModelArtifactConfig, ...]
    resources: ResourceConfig = field(default_factory=ResourceConfig)

    def __post_init__(self):
        _require(self.protocol_version in protocol.SUPPORTED_VERSIONS, "unsupported protocol version")
        _require(type(self.session_id) is str and bool(protocol._SESSION_RE.match(self.session_id or "")),
                 "invalid session identifier")
        _require(type(self.session_nonce) is str and bool(protocol._NONCE_RE.match(self.session_nonce or "")),
                 "invalid session nonce")
        for sid in (self.expected_parent_sid, self.expected_broker_sid):
            _require(type(sid) is str and bool(_SID_RE.match(sid or "")), "invalid expected peer SID")
        _require(type(self.data_pipe_name) is str and bool(protocol._PIPE_NAME_RE.match(self.data_pipe_name or "")),
                 "invalid data pipe name")
        # Inherited handles: both lifecycle ends, each exactly once, distinct values.
        _require(type(self.inherited_handles) is tuple and bool(self.inherited_handles),
                 "inherited handles are required")
        roles: set[str] = set()
        values: set[int] = set()
        for spec in self.inherited_handles:
            _require(type(spec) is InheritedHandleSpec, "invalid inherited handle spec")
            _require(spec.role not in roles, "duplicate inherited handle role")
            _require(spec.handle not in values, "duplicate inherited handle value")
            roles.add(spec.role)
            values.add(spec.handle)
        _require(roles == set(_HANDLE_ROLES), "inherited handles must be exactly the lifecycle read and write ends")
        # Models: detection and recognition required; textline_orientation optional; no dup roles.
        _require(type(self.models) is tuple and bool(self.models), "model configuration is required")
        model_roles: set[str] = set()
        for model in self.models:
            _require(type(model) is ModelArtifactConfig, "invalid model artifact config")
            _require(model.role not in model_roles, "duplicate model role")
            model_roles.add(model.role)
        _require({"detection", "recognition"}.issubset(model_roles),
                 "detection and recognition models are required")
        _require(model_roles.issubset(protocol._ROLES), "unsupported model role")
        _require(type(self.resources) is ResourceConfig, "invalid resource configuration")

    # --- derived views -----------------------------------------------------
    def handle_specs(self) -> dict[str, InheritedHandleSpec]:
        return {spec.role: spec for spec in self.inherited_handles}

    def model_by_role(self) -> dict[str, ModelArtifactConfig]:
        return {model.role: model for model in self.models}

    def model_set_payload(self) -> dict[str, dict[str, str]]:
        """The ``models`` payload shape the broker's WORKER_CONFIG carries (M-B)."""
        return {m.role: {"name": m.model_id, "fingerprint": m.fingerprint(), "version": m.model_version}
                for m in self.models}

    def assert_models_approved(self, approved: dict | None = None) -> None:
        """Reject any model whose fingerprint is not an approved artifact for its role.

        Separate from construction so the approval table can be injected. With the
        shipped (empty) table every real model is refused.
        """
        table = APPROVED_MODELS if approved is None else approved
        for model in self.models:
            role_table = table.get(model.role)
            _require(role_table is not None, "unsupported model role")
            _require(model.model_id in role_table, "model name is not approved for its role")
            fp = model.fingerprint()
            _require(fp in role_table[model.model_id], "model fingerprint is not an approved artifact")
            _require(role_table[model.model_id][fp] == model.model_version,
                     "model version does not match the approved artifact")

    def build_manifests(self) -> dict[str, LocalModelManifest]:
        return {model.role: model.to_manifest() for model in self.models}


def validate_worker_config_message(message: protocol.Message, config: WorkerStartupConfig) -> None:
    """Cross-check an in-band WORKER_CONFIG (channel 2) against the startup contract.

    The broker also delivers ``models`` + ``data_pipe`` over channel 2; the worker
    accepts it only if it is bit-for-bit consistent with what it was spawned with,
    and only if the session id and nonce bind. Any divergence fails closed.
    """
    _require(message.type is protocol.MessageType.WORKER_CONFIG, "expected a worker_config message")
    _require(message.session_id == config.session_id, "worker_config session mismatch")
    _require(protocol.nonce_matches(config.session_nonce, message.nonce or ""), "worker_config nonce mismatch")
    _require(message.payload.get("data_pipe") == config.data_pipe_name, "worker_config data pipe mismatch")
    _require(message.payload.get("models") == config.model_set_payload(), "worker_config model set mismatch")
