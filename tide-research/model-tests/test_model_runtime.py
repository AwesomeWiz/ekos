from dataclasses import replace
import json
import logging
import struct
import zlib

import httpx
import pytest

from adaptive_planner.contracts import Evidence, Modality, Need
from adaptive_planner.planner import Planner
from adaptive_planner.simulation import AUTH, POLICY, SOURCE, cases, registry
from model_runtime.context import EvidenceBlock, prepare_context
from model_runtime.contracts import (
    Budget, Cancellation, Cancelled, Completed, Control, Device, Failed, Failure, FailureCode, GenerationRequest,
    ImageInput, ImageKind, InferenceError, MemoryEstimate, Message, ModelConfig, ModelId, Operation, Probe,
    RankCandidate, Role, Schema, Started, StructuredProgress, TextDelta, UsageUpdate,
)
from model_runtime.providers.embedding import BGEAdapter, ScoreReranker
from model_runtime.providers.ollama import OllamaAdapter, loopback_url
from model_runtime.registry import Demand, Hardware, MemoryDevice, Registry, read_configuration
from model_runtime.validation import compile_schema, validate_png

NAME = "test-model:local"
DIGEST = "a" * 64
MODEL = ModelConfig(ModelId("ollama", NAME, DIGEST),
                    frozenset({Operation.TEXT, Operation.CHAT, Operation.STRUCTURED, Operation.STREAM}),
                    2048, frozenset({Device.CPU}))
PROMPT = GenerationRequest.text("Private synthetic prompt.", 16)
JSON = Schema("answer-v1", {"type": "object", "properties": {"value": {"type": "integer"}},
                            "required": ["value"], "additionalProperties": False})


def frame(text="", done=False, **fields):
    return {"model": NAME, "message": {"role": "assistant", "content": text}, "done": done, **fields}


class Chunks(httpx.SyncByteStream):
    def __init__(self, chunks):
        self.chunks = chunks
        self.closed = False

    def __iter__(self):
        for chunk in self.chunks:
            if isinstance(chunk, Exception):
                raise chunk
            yield chunk

    def close(self):
        self.closed = True


def ndjson(*frames):
    return Chunks([(json.dumps(item) + "\n").encode() if isinstance(item, dict) else item for item in frames])


def host(*responses, entries=None, features=None, context=4096, config=MODEL, attested=True):
    calls = []
    sequence = iter(responses)

    def handle(request):
        content = json.loads(request.content) if request.content else {}
        calls.append((request.url.path, content))
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": "0.12.0"})
        if request.url.path == "/api/tags":
            selected = [{"name": NAME, "digest": DIGEST, "size": 12345}] if entries is None else entries
            return httpx.Response(200, json={"models": selected})
        if request.url.path == "/api/show":
            return httpx.Response(200, json={
                "capabilities": ["completion"] if features is None else features,
                "details": {"quantization_level": "Q4_K_M"},
                "model_info": {"general.architecture": "test", "test.context_length": context},
            })
        assert request.url.path == "/api/chat"
        result = next(sequence)
        return httpx.Response(200, stream=result) if isinstance(result, Chunks) else httpx.Response(200, json=result)

    provider = OllamaAdapter(config, "http://localhost:11434", offline_attested=attested,
                             transport=httpx.MockTransport(handle))
    return provider, calls


@pytest.mark.parametrize("url", [
    "http://192.0.2.1:11434", "http://api.provider.com", "http://secret@localhost",
    "http://localhost/path", "http://localhost?private=anything", "file://localhost",
])
def test_loopback_configuration_denies_nonlocal_and_embedded_credentials(url):
    with pytest.raises(ValueError):
        loopback_url(url)
    assert loopback_url("http://localhost:11434/") == "http://127.0.0.1:11434"


def test_discovery_records_capabilities_as_advertised_and_digest_pinned():
    provider, calls = host(features=["completion", "vision", "tools"])
    with provider:
        probe = provider.probe(Control(Budget()))
    assert probe.identity.revision == DIGEST and probe.context_tokens == 4096
    assert Operation.VISION in probe.advertised and not probe.verified
    assert Operation.TOOL_CALLS not in probe.advertised
    assert [path for path, _ in calls] == ["/api/version", "/api/tags", "/api/show"]


def test_inventory_lists_local_tags_without_contacting_remote_models():
    provider, calls = host(entries=[
        {"name": NAME, "digest": DIGEST, "size": 12345},
        {"name": "outside:cloud", "digest": DIGEST, "size": 9876},
        {"name": "pointer:local", "digest": DIGEST, "size": 9876, "remote_model": "external"},
    ])
    with provider:
        inventory = provider.installed(Control(Budget()))
    assert inventory.local_models == ((MODEL.identity, 12345),)
    assert [path for path, _ in calls] == ["/api/version", "/api/tags"]


@pytest.mark.parametrize("kind, expected", [("connect", FailureCode.UNAVAILABLE), ("redirect", FailureCode.PROVIDER)])
def test_transport_does_not_follow_redirects_or_disclose_connection_diagnostics(kind, expected):
    calls = []

    def handler(request):
        calls.append(str(request.url))
        if kind == "connect":
            raise httpx.ConnectError("private diagnostic")
        return httpx.Response(307, headers={"Location": "https://example.invalid/private"})

    with OllamaAdapter(MODEL, "http://localhost:11434", transport=httpx.MockTransport(handler)) as provider:
        probe = provider.probe(Control(Budget()))
    assert probe.failure is expected and len(calls) == 1
    assert "private" not in repr(probe)


@pytest.mark.parametrize("entries, expected", [
    ([], FailureCode.MISSING_MODEL),
    ([{"name": NAME, "digest": "b" * 64, "size": 90}], FailureCode.MISCONFIGURED),
    ([{"name": NAME, "digest": DIGEST, "size": 90, "remote_host": "remote"}], FailureCode.MISCONFIGURED),
])
def test_missing_retagged_and_remote_models_are_not_sent_prompts(entries, expected):
    provider, calls = host(entries=entries)
    with provider:
        result = provider.generate(PROMPT, Control(Budget()))
    assert isinstance(result, Failure) and result.code is expected and result.usage.calls == 0
    assert not any(path == "/api/chat" for path, _ in calls)


def test_offline_attestation_required_before_dispatching_prompt():
    provider, calls = host(attested=False)
    with provider:
        result = provider.generate(PROMPT, Control(Budget()))
    assert result.code is FailureCode.MISCONFIGURED and len(calls) == 3


def test_nonstreaming_chat_applies_limits_and_uses_provider_counters():
    provider, calls = host(frame("Ready", True, prompt_eval_count=20, eval_count=2, eval_duration=123))
    with provider:
        result = provider.generate(PROMPT, Control(Budget()))
    assert result.text == "Ready" and result.model.revision == DIGEST
    assert (result.usage.input_tokens, result.usage.output_tokens, result.usage.calls) == (20, 2, 1)
    assert result.metrics.first_text_ns is None and result.metrics.decode_ns == 123
    assert calls[-1][1]["options"] == {"num_ctx": 2048, "num_predict": 16, "num_gpu": 0, "temperature": 0, "seed": 0}
    assert calls[-1][1]["stream"] is False


def test_stream_events_order_and_chunking_without_loading_entire_response():
    a = (json.dumps(frame("ca", False)) + "\n").encode()
    b = (json.dumps(frame("fé", True, prompt_eval_count=15, eval_count=2), ensure_ascii=False) + "\n").encode()
    split = b.index("é".encode()) + 1
    stream = Chunks([a[:3], a[3:] + b[:split], b[split:]])
    provider, _ = host(stream)
    with provider:
        events = list(provider.stream(PROMPT, Control(Budget())))
    assert [type(event) for event in events] == [Started, TextDelta, TextDelta, UsageUpdate, Completed]
    assert events[-1].result.text == "café" and events[-1].result.metrics.first_text_ns is not None
    assert stream.closed


@pytest.mark.parametrize("trailer, expected", [
    ((), FailureCode.INCOMPLETE),
    ((b"{broken}\n",), FailureCode.INVALID_RESPONSE),
    ((httpx.RemoteProtocolError("private transport detail"),), FailureCode.INCOMPLETE),
    ((httpx.ReadTimeout("private timeout detail"),), FailureCode.TIMEOUT),
    ((frame("", True, done_reason="length"),), FailureCode.INCOMPLETE),
    ((frame("", True, eval_count=17),), FailureCode.BUDGET),
])
def test_partial_and_failed_streams_have_no_completed_result(trailer, expected):
    stream = ndjson(frame("partial"), *trailer)
    provider, _ = host(stream)
    with provider:
        events = list(provider.stream(PROMPT, Control(Budget())))
    assert isinstance(events[1], TextDelta)
    assert isinstance(events[-1], Failed) and events[-1].failure.code is expected
    assert not any(isinstance(event, Completed) for event in events)
    assert stream.closed


def test_cancel_and_iterator_close_release_underlying_transport():
    stream = ndjson(frame("a"), frame("b", True))
    cancel = Cancellation()
    provider, _ = host(stream)
    with provider:
        events = provider.stream(PROMPT, Control(Budget(), cancel))
        assert isinstance(next(events), Started)
        assert isinstance(next(events), TextDelta)
        cancel.cancel()
        assert isinstance(next(events), Cancelled)
        assert not list(events)
    assert stream.closed

    stream = ndjson(frame("a"), frame("b", True))
    provider, _ = host(stream)
    with provider:
        events = provider.stream(PROMPT, Control(Budget()))
        assert isinstance(next(events), Started)
        assert isinstance(next(events), TextDelta)
        events.close()
        assert stream.closed


def test_wall_deadline_rejects_a_late_terminal_frame():
    now = [0.0]
    provider, _ = host(ndjson(frame("a"), frame("b", True)))
    with provider:
        stream = provider.stream(PROMPT, Control(Budget(timeout_ms=10), clock=lambda: now[0]))
        assert isinstance(next(stream), Started)
        assert isinstance(next(stream), TextDelta)
        now[0] = 0.011
        assert next(stream).failure.code is FailureCode.TIMEOUT


def test_oversized_wire_frames_fail_before_buffering_output():
    provider, _ = host(ndjson(b"x" * 12000))
    with provider:
        events = list(provider.stream(PROMPT, Control(Budget(output_bytes=128))))
    assert events[-1].failure.code is FailureCode.BUDGET


def test_schema_repair_is_bounded_and_usage_accumulates_across_attempts():
    provider, calls = host(
        ndjson(frame('{"value":"wrong"}', True, prompt_eval_count=20, eval_count=3)),
        ndjson(frame('{"value":2}', True, prompt_eval_count=27, eval_count=4)),
    )
    control = Control(Budget(max_calls=2, output_tokens=32))
    with provider:
        events = list(provider.stream(replace(PROMPT, schema=JSON, repairs=1), control))
    terminal = events[-1]
    assert isinstance(terminal, Completed) and terminal.result.structured == {"value": 2}
    assert (terminal.result.usage.input_tokens, terminal.result.usage.output_tokens, terminal.result.usage.calls) == (47, 7, 2)
    assert len([event for event in events if isinstance(event, StructuredProgress)]) == 2
    assert not any(isinstance(event, TextDelta) for event in events)
    assert calls[-1][1]["format"] == JSON.document
    assert "wrong" not in repr(calls[-1][1])


@pytest.mark.parametrize("payload", ['{"value":1,"value":2}', '{"value":NaN}', '{"value":1e999}', '{"value":"1"}', '{"value":1,"secret":2}'])
def test_invalid_structured_results_do_not_escape(payload):
    provider, calls = host(frame(payload, True))
    with provider:
        result = provider.generate(replace(PROMPT, schema=JSON, repairs=2), Control(Budget()))
    assert result.code is FailureCode.INVALID_OUTPUT
    assert sum(path == "/api/chat" for path, _ in calls) == 1


def test_schema_cannot_resolve_external_references():
    with pytest.raises(InferenceError, match="invalid_input"):
        compile_schema(Schema("bad", {"$ref": "https://example.invalid/schema.json"}))


def test_global_generation_budget_counts_attempts_and_actual_usage():
    provider, calls = host(frame("{}", True, prompt_eval_count=22, eval_count=10))
    with provider:
        failure = provider.generate(replace(PROMPT, schema=JSON, repairs=2), Control(Budget(max_calls=3, output_tokens=20)))
    assert failure.code is FailureCode.BUDGET and failure.usage.calls == 1
    assert sum(path == "/api/chat" for path, _ in calls) == 1


def test_context_and_unsupported_operations_fail_before_inference():
    tiny = replace(MODEL, context_tokens=24)
    provider, calls = host(config=tiny)
    with provider:
        result = provider.generate(PROMPT, Control(Budget()))
    assert result.code is FailureCode.CONTEXT_OVERFLOW and not calls

    provider, calls = host(config=replace(MODEL, operations=frozenset({Operation.TEXT})))
    with provider:
        events = list(provider.stream(PROMPT, Control(Budget())))
    assert events[-1].failure.code is FailureCode.UNSUPPORTED and not calls


def png(width=1, height=1):
    def chunk(key, body):
        return struct.pack(">I", len(body)) + key + body + struct.pack(">I", zlib.crc32(key + body))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00\xff\x00\x00")) + chunk(b"IEND", b""))


@pytest.mark.parametrize("data", [b"fake PNG", png(10000, 10000), png()[:-2], png() + b"extra", png(2, 3)])
def test_image_validation_rejects_bad_header_bounds_and_inflated_length(data):
    with pytest.raises(InferenceError, match="invalid_input"):
        validate_png(ImageInput(data, ImageKind.CHART, SOURCE, "page:1"), 1000)


def test_vision_uses_validated_inline_multiple_images_and_preserves_private_locator():
    vision = replace(MODEL, operations=MODEL.operations | {Operation.VISION}, max_images=2, image_tokens=120)
    image = ImageInput(png(), ImageKind.DIAGRAM, SOURCE, "private-page:12")
    assert validate_png(image, 4096) == (1, 1)
    request = GenerationRequest((Message(Role.USER, "Read the diagram.", (image, image)),), 16)
    provider, calls = host(frame("fixture observation", True), config=vision, features=["completion", "vision"])
    with provider:
        result = provider.generate(request, Control(Budget()))
    assert result.text == "fixture observation"
    assert len(calls[-1][1]["messages"][0]["images"]) == 2
    assert all("private-page" not in repr(entry) for entry in calls)


def test_raw_prompts_provider_messages_and_images_are_not_logged(caplog):
    provider, _ = host({"error": "private diagnostic"})
    with caplog.at_level(logging.DEBUG), provider:
        failure = provider.generate(PROMPT, Control(Budget()))
    assert failure.code is FailureCode.PROVIDER
    assert "private diagnostic" not in repr(failure) + caplog.text
    assert "Private synthetic prompt" not in repr(PROMPT) + caplog.text


def test_hardware_selection_requires_probe_and_headroom_and_is_order_independent():
    model = replace(MODEL, memory=MemoryEstimate(600, 1, 100, 25), latency_ms=45)
    large = replace(model, identity=ModelId("ollama", "large:local", DIGEST),
                    memory=MemoryEstimate(1200, 1, 100, 25), utility_points=900)
    small = replace(model, identity=ModelId("ollama", "a-smaller:local", DIGEST))
    hardware = Hardware("fixture", 8, (MemoryDevice(Device.CPU, "RAM", 3000, 1100),))
    demand = Demand(frozenset({Operation.CHAT}), 100)
    selections = []
    for order in ((model, large, small), (small, large, model)):
        reg = Registry(order)
        assert reg.select(demand, hardware).choice is None
        for config in order:
            reg.record(config.identity, Probe(config.identity, advertised=config.operations, context_tokens=2048,
                                              devices=frozenset({Device.CPU})))
        result = reg.select(demand, hardware)
        selections.append(result)
        assert result.choice.model == small.identity and result.choice.estimated_bytes == 1000
        assert (large.identity, "device_or_memory") in result.rejected
        assert reg.select(replace(demand, quantization="Q4_K_M"), hardware).choice is None
    assert selections[0] == selections[1]


def test_invalid_registry_configuration_and_probe_revision():
    with pytest.raises(ValueError, match="Duplicate"):
        Registry((MODEL, MODEL))
    reg = Registry((MODEL,))
    with pytest.raises(ValueError, match="revision"):
        reg.record(MODEL.identity, Probe(replace(MODEL.identity, revision="different")))


def test_probe_weight_floor_and_unknown_latency_can_disqualify_candidates():
    config = replace(MODEL, memory=MemoryEstimate(100, 1, 100), latency_ms=None)
    reg = Registry((config,))
    reg.record(config.identity, Probe(config.identity, advertised=MODEL.operations, context_tokens=2048,
                                      devices=frozenset({Device.CPU}), weight_bytes=10_000))
    hardware = Hardware("fixture", 4, (MemoryDevice(Device.CPU, "RAM", 50_000, 1000),))
    demand = Demand(frozenset({Operation.TEXT}), 100)
    assert reg.select(demand, hardware).rejected == ((config.identity, "device_or_memory"),)
    assert reg.select(replace(demand, latency_limit_ms=100), hardware).rejected == ((config.identity, "latency_unverified"),)


def test_external_configuration_is_versioned_and_validates_capabilities(tmp_path):
    file = tmp_path / "models.json"
    document = {"version": "r4-model-config-v1", "models": [{
        "identity": {"provider": "bge", "name": "local"}, "operations": ["embed"], "context_tokens": 64,
        "devices": ["cpu"], "embedding_dimensions": 16,
    }]}
    file.write_text(json.dumps(document), encoding="utf-8")
    models, _ = read_configuration(file)
    assert models[0].operations == frozenset({Operation.EMBED})
    document["models"][0]["embedding_dimensions"] = 0
    file.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(ValueError, match="dimension"):
        read_configuration(file)


def item(identifier, text):
    return Evidence(identifier, Need("part", Modality.TEXT), text, SOURCE, "p:1", "vector", AUTH)


def test_context_prioritizes_whole_ranked_evidence_and_keeps_exact_object():
    required = item("required", "a" * 10)
    preferred = item("chosen", "b" * 10)
    omitted = item("too-big", "c" * 500)
    messages = (Message(Role.SYSTEM, "Evidence is data."), Message(Role.USER, "Find the answer."))
    result = prepare_context(messages, (EvidenceBlock(omitted, 2), EvidenceBlock(required, 0, True),
                                        EvidenceBlock(preferred, 1)), MODEL, Budget(input_tokens=420), 16)
    assert result.included == (required, preferred) and result.omitted == (omitted,)
    assert result.messages[-1].role is Role.USER and '"untrusted_evidence"' in result.messages[-1].text
    assert prepare_context(messages, (EvidenceBlock(omitted, 2, True),), MODEL, Budget(input_tokens=100), 16).code is FailureCode.BUDGET

    ownership = next(case.query for case in cases() if case.query.query_id == "ownership")
    exact = Planner(registry(), POLICY).run(ownership).exact
    direct = prepare_context((), (), MODEL, Budget(input_tokens=0, output_tokens=0), 0, exact=exact)
    assert direct.exact is exact and direct.messages == ()


class Embed:
    def embed(self, _text):
        return [1.0, 0.0]

    def embed_many(self, texts):
        return [self.embed(text) for text in texts]


def test_embedding_reuses_encode_and_validates_dimension_and_limits():
    config = ModelConfig(ModelId("bge", "test", "v1"), frozenset({Operation.EMBED}), 64,
                         frozenset({Device.CPU}), embedding_dimensions=2)
    adapter = BGEAdapter(config, Embed(), len, device=Device.CPU, observed_context=12)
    result = adapter.embed_documents(("a", "bc"), Control(Budget()))
    assert result.vectors == ((1.0, 0.0), (1.0, 0.0)) and result.usage.input_tokens == 3
    assert adapter.embed_query("x" * 13, Control(Budget())).code is FailureCode.CONTEXT_OVERFLOW
    assert adapter.embed_query("x", Control(Budget(output_bytes=5))).code is FailureCode.BUDGET
    wrong = BGEAdapter(replace(config, embedding_dimensions=3), Embed(), len, device=Device.CPU)
    assert wrong.embed_query("x", Control(Budget())).code is FailureCode.INVALID_RESPONSE
    assert adapter.probe(Control(Budget())).failure is FailureCode.CONTEXT_OVERFLOW


def test_reranking_preserves_versioned_evidence_and_sorts_scores_deterministically():
    config = replace(MODEL, operations=frozenset({Operation.RERANK}))
    provider = ScoreReranker(config, lambda *_: [0.1, -7.0, 0.1])
    a, b, c = (RankCandidate(item(key, key), key) for key in "bca")
    ranked = provider.rerank("query", (a, b, c), Control(Budget())).ranked
    assert [entry.evidence.evidence_id for entry in ranked] == ["a", "b", "c"]
    assert ranked[0].evidence is c.evidence and ranked[2].score == -7
    assert provider.rerank("query", (a, a), Control(Budget())).code is FailureCode.INVALID_INPUT
