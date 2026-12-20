"""Pinned, qualified local text-only profile for R4/R8.

The historical R4 provider remains unchanged. Qualification invokes the same
transport, response validation and budget machinery with explicit Qwen text
generation options. Application callers use only the verified profile.
"""

from dataclasses import dataclass, replace
import json
from threading import Lock

from .contracts import (
    Completed, Control, Device, Failed, Failure, FailureCode, GenerationRequest, GenerationResult, InferenceError,
    ModelConfig, ModelId, Operation, Probe,
)
from .providers.ollama import OllamaAdapter


TEXT_OPERATIONS = frozenset({Operation.TEXT, Operation.CHAT, Operation.STRUCTURED, Operation.STREAM})


class LocalTextAdapter(OllamaAdapter):
    """Qualification transport. Use only synthetic data while probing."""

    def __init__(self, config: ModelConfig, url: str, *, runtime_version: str,
                 gpu_layers: int = 0, threads: int = 2, offline_attested: bool, transport=None):
        if (not config.identity.revision or not config.operations <= TEXT_OPERATIONS
                or type(gpu_layers) is not int or not 0 <= gpu_layers <= 99
                or type(threads) is not int or not 1 <= threads <= 4):
            raise ValueError("Expected a pinned bounded text profile")
        super().__init__(config, url, offline_attested=offline_attested, transport=transport)
        self.runtime_version = runtime_version
        self.gpu_layers = gpu_layers
        self.threads = threads

    def probe(self, control: Control) -> Probe:
        probe = super().probe(control)
        if not probe.failure and probe.runtime_version != self.runtime_version:
            return replace(probe, failure=FailureCode.MISCONFIGURED)
        return probe

    def _attempt(self, payload, control, wire_stream):
        # The base R4 implementation still performs all request and response
        # validation, including checking the serialized wire byte budget.
        body = json.loads(payload)
        body["think"] = False
        body["options"]["num_gpu"] = self.gpu_layers
        body["options"]["num_thread"] = self.threads
        encoded = json.dumps(body, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        if len(encoded) > control.budget.input_bytes:
            raise InferenceError(FailureCode.BUDGET)
        yield from super()._attempt(encoded, control, wire_stream)


@dataclass(frozen=True, slots=True)
class QualifiedProfile:
    """Trusted operator-supplied local measurement, never inferred from a tag."""

    model: ModelConfig
    probe: Probe
    gpu_layers: int
    threads: int
    device: Device

    def __post_init__(self):
        if (self.probe.failure or self.model.identity != self.probe.identity
                or not self.model.identity.revision or not self.probe.runtime_version
                or not self.model.operations <= self.probe.verified & TEXT_OPERATIONS
                or not self.probe.context_tokens or self.model.context_tokens > self.probe.context_tokens
                or self.device not in self.model.devices or self.device not in self.probe.devices
                or (self.device is Device.CPU and self.gpu_layers != 0)
                or (self.device is Device.CUDA and self.gpu_layers <= 0)):
            raise ValueError("Unqualified model profile")


def measured_profile(report: dict) -> QualifiedProfile:
    """Load a trusted qualification artifact, requiring actual successful probes."""
    runs = report["runs"]
    operations = frozenset(Operation(value) for value in report["verified"])
    checks = {Operation.TEXT: ("cold", "warm_1", "warm_2", "warm_3"),
              Operation.CHAT: ("chat", "multi_turn"),
              Operation.STRUCTURED: ("schema",), Operation.STREAM: ("stream",)}
    if report["status"] != "measured" or not operations or not operations <= TEXT_OPERATIONS:
        raise ValueError("Missing text qualification")
    if any(runs[key]["status"] != "completed" or runs[key]["matches_expected"] is not True
           for operation in operations for key in checks[operation]):
        raise ValueError("Capability was not verified")
    identity = ModelId(**report["model"])
    running = [row for row in report["running_model"] if row["name"] == identity.name and row["digest"] == identity.revision]
    if len(running) != 1 or running[0]["context_length"] != report["context_tokens_configured"]:
        raise ValueError("Missing qualified runtime placement")
    gpu_layers = report["gpu_layers_requested"]
    if gpu_layers and running[0]["size_vram"] == running[0]["size"] and running[0]["size"] > 0:
        device = Device.CUDA
    elif not gpu_layers and running[0]["size_vram"] == 0:
        device = Device.CPU
    else:
        raise ValueError("Unexpected device placement")
    # The existing R4 transport requires CPU in the configured device set.
    # The separate measured probe records only the actually observed device.
    model = ModelConfig(identity, operations, report["context_tokens_configured"], frozenset({Device.CPU, device}),
                        quantizations=frozenset({report["quantization"]}))
    probe = Probe(identity, advertised=frozenset(Operation(value) for value in report["advertised"]),
                  verified=operations, context_tokens=report["reported_context"], devices=frozenset({device}),
                  quantization=report["quantization"], weight_bytes=report["weight_bytes"],
                  runtime_version=report["runtime_version"])
    return QualifiedProfile(model, probe, gpu_layers, report["threads_requested"], device)


class QualifiedLocalText:
    """Single-flight, verified-capability adapter for internal buffered calls."""

    def __init__(self, profile: QualifiedProfile, url: str, *, offline_attested: bool, transport=None):
        self.profile = profile
        self.adapter = LocalTextAdapter(profile.model, url, runtime_version=profile.probe.runtime_version,
                                        gpu_layers=profile.gpu_layers, threads=profile.threads,
                                        offline_attested=offline_attested, transport=transport)
        self._busy = Lock()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.adapter.__exit__(*exc)

    def _allowed(self, request: GenerationRequest, *, stream: bool) -> bool:
        needed = {request.operation}
        if request.schema is not None:
            needed.add(Operation.STRUCTURED)
        if stream:
            needed.add(Operation.STREAM)
        return (not any(message.images for message in request.messages)
                and needed <= self.profile.model.operations)

    def generate(self, request: GenerationRequest, control: Control):
        if not self._allowed(request, stream=False):
            return Failure(FailureCode.UNSUPPORTED)
        if not self._busy.acquire(blocking=False):
            return Failure(FailureCode.BUDGET)
        try:
            result = self.adapter.generate(request, control)
            return self._finish(result, control) if isinstance(result, GenerationResult) else result
        finally:
            self._busy.release()

    def _finish(self, result, control):
        probe = self.adapter.probe(control)
        metrics = replace(result.metrics, elapsed_ns=control.elapsed_ns())
        if probe.failure:
            return Failure(probe.failure, result.usage, metrics)
        if (probe.identity != self.profile.model.identity or result.model != probe.identity
                or probe.context_tokens is None or probe.context_tokens < self.profile.model.context_tokens):
            return Failure(FailureCode.MISCONFIGURED, result.usage, metrics)
        return replace(result, metrics=metrics)

    def stream(self, request: GenerationRequest, control: Control):
        if not self._allowed(request, stream=True):
            yield Failed(Failure(FailureCode.UNSUPPORTED))
            return
        if not self._busy.acquire(blocking=False):
            yield Failed(Failure(FailureCode.BUDGET))
            return
        try:
            for event in self.adapter.stream(request, control):
                if isinstance(event, Completed):
                    result = self._finish(event.result, control)
                    yield Failed(result) if isinstance(result, Failure) else Completed(result)
                else:
                    yield event
        finally:
            self._busy.release()
