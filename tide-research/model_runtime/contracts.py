"""Provider-independent, typed inference boundaries."""

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from enum import StrEnum
from threading import Event
from time import monotonic
from typing import Protocol

from adaptive_planner.contracts import Evidence
from tide.model import SourceReference, validate_identifier


class Operation(StrEnum):
    TEXT = "text"
    CHAT = "chat"
    VISION = "vision"
    STRUCTURED = "structured"
    STREAM = "stream"
    EMBED = "embed"
    RERANK = "rerank"
    TOOL_CALLS = "tool_calls"


class Device(StrEnum):
    CPU = "cpu"
    CUDA = "cuda"


class FailureCode(StrEnum):
    UNSUPPORTED = "unsupported"
    UNAVAILABLE = "unavailable"
    MISSING_MODEL = "missing_model"
    MISCONFIGURED = "misconfigured"
    INVALID_INPUT = "invalid_input"
    INVALID_RESPONSE = "invalid_response"
    INVALID_OUTPUT = "invalid_structured_output"
    INCOMPLETE = "incomplete"
    CONTEXT_OVERFLOW = "context_overflow"
    BUDGET = "budget_exhausted"
    TIMEOUT = "timeout"
    CANCELLED = "cancelled"
    PROVIDER = "provider_failure"


@dataclass(frozen=True, slots=True)
class Failure:
    code: FailureCode
    usage: "Usage | None" = None
    metrics: "Metrics | None" = None


class InferenceError(Exception):
    """Internal abort containing only a safe machine-readable reason."""

    def __init__(self, code: FailureCode):
        self.code = code
        super().__init__(code.value)


def nonnegative(*values: int) -> None:
    if any(type(value) is not int or value < 0 for value in values):
        raise ValueError("Expected non-negative integers.")


@dataclass(frozen=True, order=True, slots=True)
class ModelId:
    provider: str
    name: str
    revision: str = ""

    def __post_init__(self) -> None:
        validate_identifier(self.provider)
        validate_identifier(self.name)
        if self.revision:
            validate_identifier(self.revision)


@dataclass(frozen=True, slots=True)
class MemoryEstimate:
    weights_bytes: int
    bytes_per_context_token: int
    runtime_bytes: int
    headroom_percent: int = 25

    def __post_init__(self) -> None:
        nonnegative(self.weights_bytes, self.bytes_per_context_token, self.runtime_bytes, self.headroom_percent)

    def required_bytes(self, context_tokens: int) -> int:
        base = self.weights_bytes + self.runtime_bytes + context_tokens * self.bytes_per_context_token
        return (base * (100 + self.headroom_percent) + 99) // 100


@dataclass(frozen=True, slots=True)
class ModelConfig:
    identity: ModelId
    operations: frozenset[Operation]
    context_tokens: int
    devices: frozenset[Device]
    embedding_dimensions: int = 0
    max_images: int = 0
    image_tokens: int = 0
    quantizations: frozenset[str] = frozenset()
    memory: MemoryEstimate | None = None
    latency_ms: int | None = None
    utility_points: int = 0
    local: bool = True

    def __post_init__(self) -> None:
        nonnegative(self.context_tokens, self.embedding_dimensions, self.max_images, self.image_tokens, self.utility_points)
        if self.latency_ms is not None:
            nonnegative(self.latency_ms)
        if not self.operations or not self.context_tokens or not self.devices:
            raise ValueError("A model needs declared operations, context and devices.")
        if Operation.EMBED in self.operations and not self.embedding_dimensions:
            raise ValueError("Embedding models require a dimension.")
        if Operation.VISION in self.operations and not (self.max_images and self.image_tokens):
            raise ValueError("Vision models require image and token limits.")


@dataclass(frozen=True, slots=True)
class Probe:
    identity: ModelId
    advertised: frozenset[Operation] = frozenset()
    verified: frozenset[Operation] = frozenset()
    context_tokens: int | None = None
    devices: frozenset[Device] = frozenset()
    quantization: str | None = None
    weight_bytes: int | None = None
    runtime_version: str | None = None
    failure: FailureCode | None = None


@dataclass(frozen=True, slots=True)
class Budget:
    input_tokens: int = 4096
    output_tokens: int = 256
    max_calls: int = 1
    timeout_ms: int = 15_000
    idle_ms: int = 2_000
    input_bytes: int = 4_000_000
    output_bytes: int = 65_536
    max_batch: int = 32

    def __post_init__(self) -> None:
        nonnegative(self.input_tokens, self.output_tokens, self.max_calls, self.timeout_ms, self.idle_ms,
                    self.input_bytes, self.output_bytes, self.max_batch)
        if not self.idle_ms or not self.timeout_ms or not self.max_batch or self.max_calls > 3:
            raise ValueError("Positive time and batch limits and at most three inference calls are required.")


@dataclass(frozen=True, slots=True)
class Cancellation:
    _event: Event = field(default_factory=Event, repr=False)

    def cancel(self) -> None:
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()


class Control:
    """One monotonic deadline shared by discovery, attempts and validation."""

    def __init__(self, budget: Budget, cancel: Cancellation | None = None, clock: Callable[[], float] = monotonic):
        self.budget = budget
        self.cancel = cancel or Cancellation()
        self.clock = clock
        self.started = clock()

    def remaining(self) -> float:
        if self.cancel.cancelled:
            raise InferenceError(FailureCode.CANCELLED)
        remaining = self.budget.timeout_ms / 1000 - (self.clock() - self.started)
        if remaining <= 0:
            raise InferenceError(FailureCode.TIMEOUT)
        return remaining

    def elapsed_ns(self) -> int:
        return max(0, round((self.clock() - self.started) * 1e9))


class Role(StrEnum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"


class ImageKind(StrEnum):
    IMAGE = "image"
    PAGE = "page"
    CHART = "chart"
    DIAGRAM = "diagram"
    FLOWCHART = "flowchart"
    TABLE = "table"
    KEYFRAME = "keyframe"


@dataclass(frozen=True, slots=True)
class ImageInput:
    png: bytes = field(repr=False)
    kind: ImageKind
    source: SourceReference = field(repr=False)
    locator: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class Message:
    role: Role
    text: str = field(repr=False)
    images: tuple[ImageInput, ...] = field(default=(), repr=False)


@dataclass(frozen=True, slots=True)
class Schema:
    identity: str
    document: dict = field(repr=False)


@dataclass(frozen=True, slots=True)
class GenerationRequest:
    messages: tuple[Message, ...] = field(repr=False)
    output_tokens: int
    temperature: float = 0
    seed: int = 0
    schema: Schema | None = None
    repairs: int = 0
    keep_alive: str = "5m"
    operation: Operation = Operation.CHAT

    def __post_init__(self) -> None:
        nonnegative(self.output_tokens, self.seed, self.repairs)
        if self.output_tokens == 0 or not 0 <= self.temperature <= 2 or self.repairs > 2:
            raise ValueError("Invalid generation limits.")
        if self.keep_alive not in {"0", "5m"}:
            raise ValueError("Unsupported keep-alive setting.")
        if self.operation not in {Operation.TEXT, Operation.CHAT}:
            raise ValueError("Unsupported generation request kind.")

    @classmethod
    def text(cls, prompt: str, output_tokens: int, **options) -> "GenerationRequest":
        return cls((Message(Role.USER, prompt),), output_tokens, operation=Operation.TEXT, **options)


@dataclass(frozen=True, slots=True)
class Usage:
    input_tokens: int | None = None
    output_tokens: int | None = None
    calls: int = 0
    input_measurement: str | None = None


@dataclass(frozen=True, slots=True)
class Metrics:
    elapsed_ns: int
    first_text_ns: int | None = None
    provider_total_ns: int | None = None
    load_ns: int | None = None
    decode_ns: int | None = None


@dataclass(frozen=True, slots=True)
class GenerationResult:
    model: ModelId
    text: str = field(repr=False)
    structured: object = field(repr=False)
    usage: Usage
    metrics: Metrics


@dataclass(frozen=True, slots=True)
class Started:
    model: ModelId


@dataclass(frozen=True, slots=True)
class TextDelta:
    text: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class StructuredProgress:
    attempt: int
    output_bytes: int


@dataclass(frozen=True, slots=True)
class UsageUpdate:
    usage: Usage


@dataclass(frozen=True, slots=True)
class Completed:
    result: GenerationResult


@dataclass(frozen=True, slots=True)
class Cancelled:
    failure: Failure


@dataclass(frozen=True, slots=True)
class Failed:
    failure: Failure


StreamEvent = Started | TextDelta | StructuredProgress | UsageUpdate | Completed | Cancelled | Failed


class LanguageProvider(Protocol):
    def generate(self, request: GenerationRequest, control: Control) -> GenerationResult | Failure: ...
    def stream(self, request: GenerationRequest, control: Control) -> Iterator[StreamEvent]: ...


class VisionProvider(LanguageProvider, Protocol):
    """Same chat port with validated image inputs and a verified vision capability."""


@dataclass(frozen=True, slots=True)
class EmbeddingResult:
    model: ModelId
    vectors: tuple[tuple[float, ...], ...] = field(repr=False)
    usage: Usage
    metrics: Metrics


class EmbeddingProvider(Protocol):
    def embed_query(self, query: str, control: Control) -> EmbeddingResult | Failure: ...
    def embed_documents(self, documents: tuple[str, ...], control: Control) -> EmbeddingResult | Failure: ...


@dataclass(frozen=True, slots=True)
class RankCandidate:
    evidence: Evidence = field(repr=False)
    text: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class Ranked:
    evidence: Evidence = field(repr=False)
    score: float  # Provider-relative score only.


@dataclass(frozen=True, slots=True)
class RerankResult:
    model: ModelId
    ranked: tuple[Ranked, ...]
    usage: Usage
    metrics: Metrics


class RerankProvider(Protocol):
    def rerank(self, query: str, candidates: tuple[RankCandidate, ...], control: Control) -> RerankResult | Failure: ...
