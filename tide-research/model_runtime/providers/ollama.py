"""Experimental Ollama chat adapter. Uses the existing local runtime and HTTP stack."""

import base64
import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from urllib.parse import urlsplit

import httpx

from ..context import TokenCounter, byte_estimate, enforce, prompt_size
from ..contracts import (
    Cancelled, Completed, Control, Device, Failed, Failure, FailureCode, GenerationRequest, GenerationResult,
    InferenceError, Message, Metrics, ModelConfig, ModelId, Operation, Probe, Role, Started, StreamEvent,
    StructuredProgress, TextDelta, Usage, UsageUpdate,
)
from ..validation import compile_schema, strict_json, validate_png, validated_output

_CHAT = frozenset({Operation.TEXT, Operation.CHAT, Operation.STREAM, Operation.STRUCTURED})
_USAGE_FIELDS = ("prompt_eval_count", "eval_count", "total_duration", "load_duration", "eval_duration")
_REVISION = re.compile(r"(?:sha256:)?[0-9a-fA-F]{64}\Z")
_RUN_VERSION = re.compile(r"[a-zA-Z0-9.\-+]{1,48}\Z")
_TAG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,191}(?::[A-Za-z0-9._-]{1,64})?\Z")
_REMOTE_KEYS = {"remote_model", "remote_host", "remoteModel", "remoteHost", "cloud"}


def loopback_url(url: str) -> str:
    parsed = urlsplit(url)
    host = parsed.hostname
    if (parsed.scheme not in {"http", "https"} or host not in {"localhost", "127.0.0.1", "::1"}
            or parsed.username is not None or parsed.password is not None
            or parsed.path not in {"", "/"} or parsed.query or parsed.fragment):
        raise ValueError("Ollama requires a bare loopback URL.")
    host = "[::1]" if host == "::1" else "127.0.0.1"
    return f"{parsed.scheme}://{host}" + (f":{parsed.port}" if parsed.port is not None else "")


def _object(raw: bytes) -> dict:
    try:
        value = strict_json(raw)
        if not isinstance(value, dict):
            raise ValueError
        return value
    except (ValueError, RecursionError):
        raise InferenceError(FailureCode.INVALID_RESPONSE) from None


def _encode(payload: dict) -> bytes:
    return json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def _frames(chunks, control: Control) -> Iterator[dict]:
    max_frame = min(262_144, control.budget.output_bytes * 6 + 4096)
    max_wire = min(4_000_000, 65_536 + control.budget.output_bytes * 16)
    pending = bytearray()
    total = frames = 0
    for chunk in chunks:
        control.remaining()
        total += len(chunk)
        if total > max_wire:
            raise InferenceError(FailureCode.BUDGET)
        lines = chunk.split(b"\n")
        for line in lines[:-1]:
            pending.extend(line)
            if len(pending) > max_frame:
                raise InferenceError(FailureCode.BUDGET)
            if pending.strip():
                frames += 1
                if frames > 4096:
                    raise InferenceError(FailureCode.BUDGET)
                yield _object(bytes(pending))
            pending.clear()
        pending.extend(lines[-1])
        if len(pending) > max_frame:
            raise InferenceError(FailureCode.BUDGET)
    if pending.strip():
        yield _object(bytes(pending))


@dataclass
class _Ledger:
    calls: int = 0
    spent_input: int = 0
    spent_output: int = 0
    output_bytes: int = 0
    first_text_ns: int | None = None
    stats: list[tuple[int | None, ...]] = field(default_factory=list)

    def report(self, frame: dict, prompt_tokens: int, reserve: int) -> tuple[int | None, ...]:
        values = tuple(frame.get(key) for key in _USAGE_FIELDS)
        if any(value is not None and (type(value) is not int or value < 0) for value in values):
            raise InferenceError(FailureCode.INVALID_RESPONSE)
        self.stats.append(values)
        self.spent_input += values[0] if values[0] is not None else prompt_tokens
        self.spent_output += values[1] if values[1] is not None else reserve
        return values

    def _sum(self, index: int) -> int | None:
        values = [row[index] for row in self.stats]
        return sum(values) if values and len(values) == self.calls and None not in values else None

    def usage(self) -> Usage:
        reported_input = self._sum(0)
        return Usage(reported_input, self._sum(1), self.calls, "provider_reported" if reported_input is not None else None)

    def metrics(self, control: Control) -> Metrics:
        return Metrics(control.elapsed_ns(), self.first_text_ns, self._sum(2), self._sum(3), self._sum(4))


@dataclass(frozen=True, slots=True)
class Inventory:
    runtime_version: str
    local_models: tuple[tuple[ModelId, int], ...]


class OllamaAdapter:
    def __init__(
        self, config: ModelConfig, url: str, *, offline_attested: bool = False,
        count: TokenCounter = byte_estimate, transport: httpx.BaseTransport | None = None,
    ):
        self.config = config
        self.offline_attested = offline_attested
        self.count = count
        self.client = httpx.Client(base_url=loopback_url(url), trust_env=False, follow_redirects=False,
                                   headers={"Accept-Encoding": "identity"}, transport=transport)

    def __enter__(self) -> "OllamaAdapter":
        return self

    def __exit__(self, *_exc) -> None:
        self.client.close()

    @contextmanager
    def _response(self, method: str, path: str, control: Control, payload=None, *, missing=False):
        timeout = min(control.remaining(), control.budget.idle_ms / 1000)
        content = (payload if isinstance(payload, bytes) else _encode(payload)) if payload else None
        headers = {"Content-Type": "application/json"} if content else {}
        if path == "/api/chat" and len(content or b"") > control.budget.input_bytes:
            raise InferenceError(FailureCode.BUDGET)
        try:
            with self.client.stream(method, path, content=content, headers=headers, timeout=timeout) as response:
                control.remaining()
                if response.status_code == 404 and missing:
                    raise InferenceError(FailureCode.MISSING_MODEL)
                if response.status_code != 200:
                    raise InferenceError(FailureCode.PROVIDER)
                if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                    raise InferenceError(FailureCode.INVALID_RESPONSE)
                yield response.iter_bytes()
        except httpx.TimeoutException:
            control.remaining()
            raise InferenceError(FailureCode.TIMEOUT) from None
        except httpx.ConnectError:
            raise InferenceError(FailureCode.UNAVAILABLE) from None
        except httpx.TransportError:
            raise InferenceError(FailureCode.INCOMPLETE) from None
        except httpx.RequestError:
            raise InferenceError(FailureCode.PROVIDER) from None

    def _json(self, method: str, path: str, control: Control, payload=None) -> dict:
        raw = bytearray()
        with self._response(method, path, control, payload, missing=path == "/api/show") as chunks:
            for chunk in chunks:
                control.remaining()
                raw.extend(chunk)
                limit = 1_500_000
                if len(raw) > limit:
                    raise InferenceError(FailureCode.BUDGET)
        return _object(bytes(raw))

    @staticmethod
    def _remote(record: dict) -> bool:
        return any(record.get(key) for key in _REMOTE_KEYS)

    @staticmethod
    def _tag(name) -> bool:
        return (isinstance(name, str) and bool(_TAG.fullmatch(name)) and ".." not in name
                and "//" not in name and ":cloud" not in name.lower())

    def _installed(self, control: Control) -> tuple[str, list[dict]]:
        version = self._json("GET", "/api/version", control).get("version")
        if not isinstance(version, str) or not _RUN_VERSION.fullmatch(version):
            raise InferenceError(FailureCode.INVALID_RESPONSE)
        entries = self._json("GET", "/api/tags", control).get("models")
        if not isinstance(entries, list) or any(not isinstance(entry, dict) for entry in entries):
            raise InferenceError(FailureCode.INVALID_RESPONSE)
        return version, entries

    def _local_entry(self, entry: dict) -> tuple[ModelId, int] | None:
        name, digest, size = entry.get("name"), entry.get("digest"), entry.get("size")
        if (not self._tag(name) or self._remote(entry) or type(size) is not int or size <= 0
                or not isinstance(digest, str) or not _REVISION.fullmatch(digest)):
            return None
        return ModelId("ollama", name, digest.removeprefix("sha256:").lower()), size

    def installed(self, control: Control) -> Inventory | Failure:
        try:
            version, entries = self._installed(control)
            local = (self._local_entry(entry) for entry in entries)
            return Inventory(version, tuple(sorted(record for record in local if record is not None)))
        except InferenceError as error:
            return Failure(error.code)

    def probe(self, control: Control) -> Probe:
        identity = self.config.identity
        version = None
        try:
            if identity.provider != "ollama" or not self.config.local or not self._tag(identity.name):
                raise InferenceError(FailureCode.MISCONFIGURED)
            version, entries = self._installed(control)
            model = next((entry for entry in entries if entry.get("name") == identity.name), None)
            if model is None:
                raise InferenceError(FailureCode.MISSING_MODEL)
            record = self._local_entry(model)
            if record is None:
                raise InferenceError(FailureCode.MISCONFIGURED)
            pinned, weight_bytes = record
            if identity.revision and identity.revision.removeprefix("sha256:").lower() != pinned.revision:
                raise InferenceError(FailureCode.MISCONFIGURED)
            metadata = self._json("POST", "/api/show", control, {"model": identity.name})
            if self._remote(metadata):
                raise InferenceError(FailureCode.MISCONFIGURED)
            capabilities = metadata.get("capabilities")
            details, info = metadata.get("details"), metadata.get("model_info")
            if not isinstance(capabilities, list) or not isinstance(details, dict) or not isinstance(info, dict):
                raise InferenceError(FailureCode.INVALID_RESPONSE)
            if self._remote(details):
                raise InferenceError(FailureCode.MISCONFIGURED)
            advertised = _CHAT if "completion" in capabilities else frozenset()
            if "vision" in capabilities and advertised:
                advertised |= {Operation.VISION}
            arch = info.get("general.architecture")
            reported = info.get(f"{arch}.context_length") if isinstance(arch, str) else None
            window = reported if type(reported) is int and reported > 0 else None
            quantization = details.get("quantization_level")
            if not isinstance(quantization, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,32}", quantization):
                quantization = None
            return Probe(pinned, advertised=advertised, context_tokens=window, devices=frozenset({Device.CPU}),
                         quantization=quantization, weight_bytes=weight_bytes, runtime_version=version)
        except InferenceError as error:
            return Probe(identity, runtime_version=version, failure=error.code)

    def _wire_messages(self, messages: tuple[Message, ...], control: Control) -> list[dict]:
        result = []
        for message in messages:
            control.remaining()
            item = {"role": message.role.value, "content": message.text}
            if message.images:
                for image in message.images:
                    validate_png(image, control.budget.input_bytes)
                item["images"] = [base64.b64encode(image.png).decode("ascii") for image in message.images]
            result.append(item)
        return result

    def _attempt(self, payload: dict, control: Control, wire_stream: bool):
        if not wire_stream:
            yield self._json("POST", "/api/chat", control, payload)
            return
        with self._response("POST", "/api/chat", control, payload, missing=True) as chunks:
            yield from _frames(chunks, control)

    def _events(self, request: GenerationRequest, control: Control, wire_stream: bool) -> Iterator[StreamEvent]:
        ledger = _Ledger()
        budget = control.budget
        try:
            control.remaining()
            initial = prompt_size(request.messages, self.config, self.count)
            enforce(initial, budget, self.config, self.config.context_tokens, request.output_tokens)
            if not budget.max_calls:
                raise InferenceError(FailureCode.BUDGET)
            if request.operation is Operation.TEXT and (len(request.messages) != 1 or request.messages[0].role is not Role.USER):
                raise InferenceError(FailureCode.INVALID_INPUT)
            needed = {request.operation}
            if wire_stream:
                needed.add(Operation.STREAM)
            if initial.images:
                needed.add(Operation.VISION)
            if request.schema is not None:
                needed.add(Operation.STRUCTURED)
            if not needed <= self.config.operations:
                raise InferenceError(FailureCode.UNSUPPORTED)
            validator = compile_schema(request.schema) if request.schema is not None else None
            probe = self.probe(control)
            if probe.failure:
                raise InferenceError(probe.failure)
            if (not self.offline_attested or Device.CPU not in self.config.devices or probe.context_tokens is None
                    or (self.config.quantizations and probe.quantization not in self.config.quantizations)):
                raise InferenceError(FailureCode.MISCONFIGURED)
            if not needed <= probe.advertised:
                raise InferenceError(FailureCode.UNSUPPORTED)
            window = min(probe.context_tokens, self.config.context_tokens)
            enforce(initial, budget, self.config, window, request.output_tokens)
            yield Started(probe.identity)
            attempts = min(request.repairs + 1, budget.max_calls)
            for i in range(attempts):
                control.remaining()
                messages = request.messages
                if i:
                    messages += (Message(Role.USER, "Return one JSON value matching the supplied schema without Markdown."),)
                size = prompt_size(messages, self.config, self.count)
                enforce(size, budget, self.config, window, request.output_tokens)
                if (size.tokens + ledger.spent_input > budget.input_tokens
                        or request.output_tokens + ledger.spent_output > budget.output_tokens):
                    raise InferenceError(FailureCode.BUDGET)
                payload = {
                    "model": self.config.identity.name, "stream": wire_stream,
                    "messages": self._wire_messages(messages, control), "keep_alive": request.keep_alive,
                    "options": {"num_ctx": window, "num_predict": request.output_tokens, "num_gpu": 0,
                                "temperature": request.temperature, "seed": request.seed},
                }
                if validator is not None:
                    payload["format"] = validator.schema
                wire_payload = _encode(payload)
                if len(wire_payload) > budget.input_bytes:
                    raise InferenceError(FailureCode.BUDGET)
                parts: list[str] = []
                done = None
                ledger.calls += 1
                frames = self._attempt(wire_payload, control, wire_stream)
                try:
                    for frame in frames:
                        control.remaining()
                        if frame.get("error"):
                            raise InferenceError(FailureCode.PROVIDER)
                        body = frame.get("message")
                        if (frame.get("model") != probe.identity.name or type(frame.get("done")) is not bool
                                or not isinstance(body, dict) or body.get("role") != "assistant"
                                or not isinstance(body.get("content"), str) or body.get("tool_calls")):
                            raise InferenceError(FailureCode.INVALID_RESPONSE)
                        text = body["content"]
                        if text:
                            ledger.output_bytes += byte_estimate(text)
                            if ledger.output_bytes > budget.output_bytes:
                                raise InferenceError(FailureCode.BUDGET)
                            if wire_stream and ledger.first_text_ns is None:
                                ledger.first_text_ns = control.elapsed_ns()
                            parts.append(text)
                            if wire_stream:
                                yield TextDelta(text) if validator is None else StructuredProgress(i + 1, ledger.output_bytes)
                                control.remaining()
                        if frame["done"]:
                            done = frame
                            break
                finally:
                    frames.close()
                if done is None:
                    raise InferenceError(FailureCode.INCOMPLETE)
                counts = ledger.report(done, size.tokens, request.output_tokens)
                yield UsageUpdate(ledger.usage())
                control.remaining()
                if (ledger.spent_input > budget.input_tokens or ledger.spent_output > budget.output_tokens
                        or (counts[1] is not None and counts[1] > request.output_tokens)):
                    raise InferenceError(FailureCode.BUDGET)
                if counts[0] is not None and counts[0] + request.output_tokens > window:
                    raise InferenceError(FailureCode.CONTEXT_OVERFLOW)
                if done.get("done_reason") not in {None, "stop"}:
                    raise InferenceError(FailureCode.INCOMPLETE)
                answer = "".join(parts)
                if not answer.strip():
                    raise InferenceError(FailureCode.INVALID_RESPONSE)
                try:
                    parsed = validated_output(answer, validator) if validator is not None else None
                except InferenceError:
                    if i + 1 >= attempts:
                        raise
                    continue
                control.remaining()
                yield Completed(GenerationResult(probe.identity, answer, parsed, ledger.usage(), ledger.metrics(control)))
                return
        except InferenceError as error:
            failure = Failure(error.code, ledger.usage(), ledger.metrics(control))
            yield Cancelled(failure) if error.code is FailureCode.CANCELLED else Failed(failure)
        except (TypeError, ValueError, OverflowError):
            yield Failed(Failure(FailureCode.INVALID_RESPONSE, ledger.usage(), ledger.metrics(control)))

    def stream(self, request: GenerationRequest, control: Control) -> Iterator[StreamEvent]:
        return self._events(request, control, True)

    def generate(self, request: GenerationRequest, control: Control) -> GenerationResult | Failure:
        for event in self._events(request, control, False):
            if isinstance(event, Completed):
                return event.result
            if isinstance(event, (Failed, Cancelled)):
                return event.failure
        return Failure(FailureCode.INCOMPLETE)
