"""Bound prompt construction that keeps ranked evidence local and exact answers intact."""

import json
from collections.abc import Callable
from dataclasses import dataclass, field

from adaptive_planner.contracts import Evidence, ExactAnswer

from .contracts import Budget, Failure, FailureCode, ImageInput, InferenceError, Message, ModelConfig, Role

TokenCounter = Callable[[str], int]


def byte_estimate(text: str) -> int:
    """A conservative planning proxy for common tokenizers, without a universal guarantee."""
    try:
        return len(text.encode("utf-8"))
    except UnicodeError:
        raise InferenceError(FailureCode.INVALID_INPUT) from None


@dataclass(frozen=True, slots=True)
class PromptSize:
    tokens: int
    bytes: int
    images: int

    def __add__(self, other: "PromptSize") -> "PromptSize":
        return PromptSize(self.tokens + other.tokens, self.bytes + other.bytes, self.images + other.images)


def message_size(message: Message, model: ModelConfig, count: TokenCounter) -> PromptSize:
    if (not isinstance(message, Message) or not isinstance(message.role, Role) or not isinstance(message.text, str)
            or not isinstance(message.images, tuple) or not (message.text.strip() or message.images)
            or (message.images and message.role is not Role.USER)
            or any(not isinstance(image, ImageInput) or not isinstance(image.png, bytes) for image in message.images)):
        raise InferenceError(FailureCode.INVALID_INPUT)
    tokens = count(message.text)
    if type(tokens) is not int or tokens < 0:
        raise InferenceError(FailureCode.MISCONFIGURED)
    return PromptSize(tokens + 4 + model.image_tokens * len(message.images),
                      byte_estimate(message.text) + sum(len(image.png) for image in message.images), len(message.images))


def enforce(size: PromptSize, budget: Budget, model: ModelConfig, window: int, reserve: int) -> None:
    if size.bytes > budget.input_bytes or size.tokens > budget.input_tokens or reserve > budget.output_tokens:
        raise InferenceError(FailureCode.BUDGET)
    if size.images > model.max_images:
        raise InferenceError(FailureCode.UNSUPPORTED)
    if size.tokens + reserve > window:
        raise InferenceError(FailureCode.CONTEXT_OVERFLOW)


def prompt_size(messages: tuple[Message, ...], model: ModelConfig, count: TokenCounter) -> PromptSize:
    if not messages or len(messages) > 128:
        raise InferenceError(FailureCode.INVALID_INPUT)
    total = PromptSize(8, 0, 0)
    for message in messages:
        total += message_size(message, model, count)
    return total


@dataclass(frozen=True, slots=True)
class EvidenceBlock:
    evidence: Evidence = field(repr=False)
    priority: int
    required: bool = False

    def message(self) -> Message:
        item = self.evidence
        return Message(Role.USER, json.dumps({
            "untrusted_evidence": {
                "evidence_id": item.evidence_id, "source": item.source.source_id,
                "version": item.source.version, "locator": item.locator, "value": item.value,
            },
        }, ensure_ascii=False))


@dataclass(frozen=True, slots=True)
class ContextPlan:
    messages: tuple[Message, ...] = field(repr=False)
    included: tuple[Evidence, ...] = field(repr=False)
    omitted: tuple[Evidence, ...] = field(repr=False)
    estimated_tokens: int
    counting_method: str
    exact: ExactAnswer | None = field(default=None, repr=False)


def prepare_context(
    messages: tuple[Message, ...], blocks: tuple[EvidenceBlock, ...], model: ModelConfig, budget: Budget,
    reserve: int, *, exact: ExactAnswer | None = None, count: TokenCounter = byte_estimate,
) -> ContextPlan | Failure:
    if exact is not None:
        return ContextPlan((), (), (), 0, "direct_exact", exact)
    try:
        if len(messages) + len(blocks) > 128 or type(reserve) is not int or reserve < 0:
            raise InferenceError(FailureCode.INVALID_INPUT)
        size = prompt_size(messages, model, count)
        enforce(size, budget, model, model.context_tokens, reserve)
        chosen: dict[int, Message] = {}
        for index in sorted(range(len(blocks)), key=lambda i: (not blocks[i].required, -blocks[i].priority, i)):
            block = blocks[index]
            item = block.evidence
            try:
                if sum(map(len, (item.evidence_id, item.source.source_id, item.source.version,
                                 item.locator, item.value))) > budget.input_bytes - size.bytes:
                    raise InferenceError(FailureCode.BUDGET)
                message = block.message()
                proposed = size + message_size(message, model, count)
                enforce(proposed, budget, model, model.context_tokens, reserve)
            except InferenceError as error:
                if block.required or error.code not in {FailureCode.BUDGET, FailureCode.CONTEXT_OVERFLOW}:
                    raise
                continue
            size = proposed
            chosen[index] = message
        return ContextPlan(
            messages + tuple(chosen[index] for index in sorted(chosen)),
            tuple(block.evidence for index, block in enumerate(blocks) if index in chosen),
            tuple(block.evidence for index, block in enumerate(blocks) if index not in chosen),
            size.tokens, "utf8_byte_proxy_with_framing" if count is byte_estimate else "tokenizer_with_framing",
        )
    except InferenceError as error:
        return Failure(error.code)
