"""Mock transport for R4 protocol and R6 accounting checks."""

from dataclasses import replace

import httpx

from agent_runtime.contracts import Usage
from intelligence.inference import DraftReview
from model_runtime.contracts import Device, ModelConfig, ModelId, Operation
from model_runtime.providers.ollama import OllamaAdapter

from .fixtures_v1 import question_case


MODEL = ModelConfig(
    ModelId("ollama", "r8-fixture:local", "a" * 64),
    frozenset({Operation.CHAT, Operation.STRUCTURED}), 4096, frozenset({Device.CPU}),
)
LEASE = Usage(inferences=2, input_tokens=2000, output_tokens=64, context_bytes=8000)


def run_draft(outputs, *, callback=lambda: None, configure=lambda case: case, lease=LEASE):
    case = question_case("runbook-text")
    outputs = iter(outputs)
    calls = []

    def transport(request):
        path = request.url.path
        calls.append(path)
        if path == "/api/version":
            return httpx.Response(200, json={"version": "0.12.0"})
        if path == "/api/tags":
            return httpx.Response(200, json={"models": [{
                "name": MODEL.identity.name, "digest": MODEL.identity.revision, "size": 128,
            }]})
        if path == "/api/show":
            return httpx.Response(200, json={"capabilities": ["completion"], "details": {},
                                            "model_info": {"general.architecture": "fixture", "fixture.context_length": 4096}})
        if path == "/api/chat":
            value = next(outputs)
            callback()
            return httpx.Response(200, json={"model": MODEL.identity.name, "message": {"role": "assistant", "content": value},
                                            "done": True, "done_reason": "stop", "prompt_eval_count": 30, "eval_count": 4})
        return httpx.Response(404)

    with OllamaAdapter(MODEL, "http://127.0.0.1:11434", offline_attested=True,
                       transport=httpx.MockTransport(transport)) as adapter:
        draft = DraftReview(adapter, MODEL, lease)
        limits = replace(case.task.limits, resources=case.task.limits.resources + lease)
        case = replace(case, inputs=replace(case.inputs, draft=draft), task=replace(
            case.task, limits=limits, capabilities=case.task.capabilities | {"model"},
            permissions=case.task.permissions | {"model"},
        ))
        return configure(case).run(), calls.count("/api/chat")
