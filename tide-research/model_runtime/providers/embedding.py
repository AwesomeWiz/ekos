"""Wrap the existing BGE embed/encode interface without loading a model here."""

from collections.abc import Sequence
from math import isfinite
from typing import Protocol

from ..context import TokenCounter, byte_estimate
from ..contracts import (
    Control, Device, EmbeddingResult, Failure, FailureCode, InferenceError, Metrics, ModelConfig, Operation,
    Probe, RankCandidate, Ranked, RerankResult, Usage,
)


def _usage(tokens: int | None, calls: int, count: TokenCounter) -> Usage:
    measured = "utf8_byte_estimate" if count is byte_estimate else "caller_token_counter"
    return Usage(tokens if calls else None, 0, calls, measured if calls and tokens is not None else None)


class ExistingBGE(Protocol):
    def embed(self, text: str) -> list[float]: ...
    def embed_many(self, texts: list[str]) -> list[list[float]]: ...


def _check_input(texts: tuple[str, ...], control: Control, context_tokens: int, count: TokenCounter) -> int:
    control.remaining()
    budget = control.budget
    if not texts or any(not isinstance(text, str) or not text.strip() for text in texts):
        raise InferenceError(FailureCode.INVALID_INPUT)
    if not budget.max_calls or len(texts) > budget.max_batch or sum(byte_estimate(text) for text in texts) > budget.input_bytes:
        raise InferenceError(FailureCode.BUDGET)
    counts = tuple(count(text) for text in texts)
    if any(type(value) is not int or value < 0 for value in counts):
        raise InferenceError(FailureCode.MISCONFIGURED)
    if max(counts) > context_tokens:
        raise InferenceError(FailureCode.CONTEXT_OVERFLOW)
    if sum(counts) > budget.input_tokens:
        raise InferenceError(FailureCode.BUDGET)
    control.remaining()
    return sum(counts)


def _numeric(values: Sequence, size: int) -> tuple[float, ...]:
    try:
        if len(values) != size or any(type(value) not in (int, float) or not isfinite(value) for value in values):
            raise ValueError
        return tuple(map(float, values))
    except (ValueError, OverflowError, TypeError):
        raise InferenceError(FailureCode.INVALID_RESPONSE) from None


class BGEAdapter:
    def __init__(
        self, config: ModelConfig, implementation: ExistingBGE | None, count: TokenCounter,
        *, device: Device, runtime_version: str = "", observed_context: int | None = None,
    ):
        self.config = config
        self.implementation = implementation
        self.count = count
        self.device = device
        self.runtime_version = runtime_version
        self.observed_context = observed_context

    def _run(self, texts: tuple[str, ...], control: Control, *, query: bool) -> EmbeddingResult | Failure:
        calls = 0
        tokens = None
        try:
            if not self.config.local or self.device not in self.config.devices:
                raise InferenceError(FailureCode.MISCONFIGURED)
            if Operation.EMBED not in self.config.operations:
                raise InferenceError(FailureCode.UNSUPPORTED)
            if self.implementation is None:
                raise InferenceError(FailureCode.MISSING_MODEL)
            context = self.config.context_tokens
            if self.observed_context is not None:
                context = min(context, self.observed_context)
            tokens = _check_input(texts, control, context, self.count)
            dimensions = self.config.embedding_dimensions
            if 8 * dimensions * len(texts) > control.budget.output_bytes:
                raise InferenceError(FailureCode.BUDGET)
            calls += 1
            received = [self.implementation.embed(texts[0])] if query else self.implementation.embed_many(list(texts))
            control.remaining()
            if not isinstance(received, (list, tuple)) or len(received) != len(texts):
                raise InferenceError(FailureCode.INVALID_RESPONSE)
            vectors = tuple(_numeric(vector, dimensions) for vector in received)
            control.remaining()
            return EmbeddingResult(self.config.identity, vectors, _usage(tokens, calls, self.count), Metrics(control.elapsed_ns()))
        except InferenceError as error:
            code = error.code
        except Exception:
            code = FailureCode.PROVIDER
        return Failure(code, _usage(tokens, calls, self.count), Metrics(control.elapsed_ns()))

    def embed_query(self, query: str, control: Control) -> EmbeddingResult | Failure:
        return self._run((query,), control, query=True)

    def embed_documents(self, documents: tuple[str, ...], control: Control) -> EmbeddingResult | Failure:
        return self._run(documents, control, query=False)

    def probe(self, control: Control) -> Probe:
        result = self.embed_query("Local embedding shape check.", control)
        if isinstance(result, Failure):
            return Probe(self.config.identity, runtime_version=self.runtime_version, failure=result.code)
        return Probe(
            self.config.identity, verified=frozenset({Operation.EMBED}), context_tokens=self.observed_context,
            devices=frozenset({self.device}), runtime_version=self.runtime_version,
        )


class ScoreReranker:
    """Bind a batch scorer to the caller's original, authorized evidence objects."""

    def __init__(self, config: ModelConfig, scorer, count: TokenCounter = byte_estimate):
        self.config = config
        self.scorer = scorer
        self.count = count

    @staticmethod
    def _key(candidate: RankCandidate) -> tuple:
        item = candidate.evidence
        return item.source.source_id, item.source.version, item.source.resource_id, item.evidence_id, item.locator

    def rerank(self, query: str, candidates: tuple[RankCandidate, ...], control: Control) -> RerankResult | Failure:
        calls = 0
        tokens = None
        try:
            if not self.config.local:
                raise InferenceError(FailureCode.MISCONFIGURED)
            if Operation.RERANK not in self.config.operations:
                raise InferenceError(FailureCode.UNSUPPORTED)
            if self.scorer is None:
                raise InferenceError(FailureCode.UNAVAILABLE)
            if not isinstance(query, str) or not query.strip() or not candidates:
                raise InferenceError(FailureCode.INVALID_INPUT)
            if len(candidates) != len({self._key(candidate) for candidate in candidates}):
                raise InferenceError(FailureCode.INVALID_INPUT)
            texts = tuple(candidate.text for candidate in candidates)
            if any(not isinstance(text, str) or not text.strip() for text in texts):
                raise InferenceError(FailureCode.INVALID_INPUT)
            tokens = _check_input(tuple(f"{query}\n{text}" for text in texts), control, self.config.context_tokens, self.count)
            if 8 * len(candidates) > control.budget.output_bytes:
                raise InferenceError(FailureCode.BUDGET)
            calls += 1
            scores = _numeric(self.scorer(query, texts), len(candidates))
            control.remaining()
            ordered = sorted(zip(candidates, scores), key=lambda pair: (-pair[1], self._key(pair[0])))
            ranked = tuple(Ranked(candidate.evidence, score) for candidate, score in ordered)
            return RerankResult(self.config.identity, ranked, _usage(tokens, calls, self.count), Metrics(control.elapsed_ns()))
        except InferenceError as error:
            code = error.code
        except Exception:
            code = FailureCode.PROVIDER
        return Failure(code, _usage(tokens, calls, self.count), Metrics(control.elapsed_ns()))
