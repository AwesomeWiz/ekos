"""One authorized offline BGE retrieval through the R8 entry point."""

from dataclasses import asdict, replace
from importlib.metadata import version
import os
from pathlib import Path
import sys
from time import perf_counter_ns

from adaptive_planner.contracts import Batch, Route
from adaptive_planner.planner import Planner, Registry
from agent_runtime.contracts import Failure, Stop, Usage
from benchmarks.models.__main__ import _peak_ram
from intelligence.entry import Mode
from intelligence.inference import debit_model
from model_runtime.contracts import Budget, Control, Device, Failure as ProviderFailure
from model_runtime.providers.embedding import BGEAdapter
from model_runtime.registry import inspect_hardware, read_configuration

from .fixtures_v1 import question_case


ROOT = Path(__file__).resolve().parents[3]
MODEL_LEASE = Usage(inferences=2, input_tokens=512, context_bytes=8000)


def run_local():
    models, configuration = read_configuration(ROOT / "tide-research/benchmarks/models/config-v1.json")
    model = next(item for item in models if item.identity.provider == "bge")
    snapshot = ROOT / configuration["embedding"]["cache"] / "snapshots" / model.identity.revision
    weights = snapshot / "model.safetensors"
    hardware = asdict(inspect_hardware())
    report = {"mode": Mode.LOCAL.value, "model": asdict(model.identity), "hardware": hardware,
              "corpus": "aekos-evidence-support-v1 two authorized text fixtures", "inference": "CPU embedding",
              "synthetic_boundaries": ["corpus", "policy and data fence", "source reader"]}
    if not weights.is_file():
        return {**report, "status": "unavailable", "reason": "local_revision_missing"}
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", CUDA_VISIBLE_DEVICES="")
    sys.path.insert(0, str(ROOT / "backend"))
    start = perf_counter_ns()
    try:
        import torch
        from embeddings.bge_embeddings import BGEEmbeddingService

        torch.set_num_threads(configuration["embedding"]["threads"])
        implementation = BGEEmbeddingService(str(snapshot))
    except Exception as error:
        return {**report, "status": "unavailable", "reason": type(error).__name__}
    load_ns = perf_counter_ns() - start
    observed = implementation.model.max_seq_length

    def count(text):
        return len(implementation.model.tokenizer(text, add_special_tokens=True, verbose=False)["input_ids"])

    adapter = BGEAdapter(model, implementation, count, device=Device.CPU, observed_context=observed)
    primary = question_case("runbook-text")
    lane = primary.inputs.reads[0]
    candidates = lane.artifacts + question_case("lexical-neighbor").inputs.reads[0].artifacts
    limits = replace(primary.task.limits, resources=primary.task.limits.resources + MODEL_LEASE)
    task = replace(primary.task, workflow_id="local-bge-r8", limits=limits,
                   capabilities=primary.task.capabilities | {"model"}, permissions=primary.task.permissions | {"model"})
    prototype = next(iter(lane.planner.registry.strategies.values()))
    timings = {}

    def factory(context):
        for item in candidates:
            context.authorize(frozenset(source.resource_id for source in item.sources), item.base.dependencies)
        docs = tuple(item.payload for item in candidates)
        footprint = sum(len(value.encode("utf-8")) for value in (*docs, task.question))
        context.charge_nested(Usage(context_bytes=footprint))

        def embed(call, label):
            remaining = MODEL_LEASE.input_tokens - context.nested.input_tokens
            control = Control(Budget(input_tokens=remaining, output_bytes=32_000, max_calls=1,
                                     timeout_ms=max(1, context.remaining_ms()), input_bytes=8000), context.cancel)
            started = perf_counter_ns()
            result = call(control)
            timings[label] = perf_counter_ns() - started
            context.charge_nested(debit_model(result.usage, Usage(inferences=1, input_tokens=remaining)))
            if isinstance(result, ProviderFailure):
                raise Stop(Failure.UNAVAILABLE)
            return result.vectors

        vectors = embed(lambda control: adapter.embed_documents(docs, control), "documents_ns")
        (query_vector,) = embed(lambda control: adapter.embed_query(task.question, control), "query_ns")
        score = tuple(sum(a * b for a, b in zip(vector, query_vector, strict=True)) for vector in vectors)
        winner = max(range(len(candidates)), key=score.__getitem__)
        ranked = replace(prototype, capability=replace(prototype.capability, route=Route.VECTOR),
                         script=lambda *_: Batch((candidates[winner].base,)))
        return Planner(Registry([ranked]), primary.ports.policy)

    lane = replace(lane, query=replace(lane.query, capabilities=frozenset({Route.VECTOR})),
                   planner=factory, artifacts=candidates, required_ids=frozenset({candidates[0].base.evidence_id}),
                   lease=lane.lease + MODEL_LEASE, model_backed=True)
    # The fixture has one known required source and one unrelated candidate.
    # This top-one read does not drop any known counterevidence.
    case = replace(primary, task=task, inputs=replace(primary.inputs, reads=(lane,)),
                   ports=replace(primary.ports, mode=Mode.LOCAL))
    started = perf_counter_ns()
    execution = case.run()
    wall = perf_counter_ns() - started
    result = execution.result
    supported = bool(result.value and any(finding.value == "rev-7" for finding in result.value.findings))
    return {**report, "status": "measured" if supported else "failed", "state": result.state.value,
            "failure": result.failure.value if result.failure else None, "supported": supported,
            "load_ns": load_ns, "workflow_wall_ns": wall, "embedding_ns": timings,
            "token_and_call_ledger": execution.audit["charged"], "process_peak_rss_bytes": _peak_ram(),
            "dimensions": model.embedding_dimensions, "context_tokens": observed, "weights_bytes": weights.stat().st_size,
            "torch": version("torch"), "transformers": version("transformers"),
            "sentence_transformers": version("sentence-transformers"),
            "torch_cuda_in_use": implementation.model.device.type != "cpu"}
