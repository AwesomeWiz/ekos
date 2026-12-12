"""Run the offline R4 model pilot and export counts, configurations and measurements."""

import argparse
import ctypes
import hashlib
import json
import os
import platform
import re
import statistics
import subprocess
import sys
from dataclasses import asdict, replace
from importlib.metadata import version
from math import ceil
from pathlib import Path
from time import perf_counter_ns, process_time_ns

from benchmarks.adaptive.measured import CORPUS_VERSION, DOCUMENTS, QUESTIONS
from model_runtime.contracts import (
    Budget, Cancellation, Cancelled, Completed, Control, Device, Failed, Failure, FailureCode, GenerationRequest, Operation,
    Probe, Schema,
)
from model_runtime.providers.embedding import BGEAdapter
from model_runtime.providers.ollama import OllamaAdapter
from model_runtime.registry import Demand, Registry, inspect_hardware, read_configuration

ROOT = Path(__file__).resolve().parents[3]
CONFIG = Path(__file__).with_name("config-v1.json")


def _json_type(value):
    if isinstance(value, (set, frozenset)):
        return sorted(value)
    if isinstance(value, Path):
        return str(value)
    raise TypeError(type(value).__name__)


def _peak_ram() -> int | None:
    if os.name == "nt":
        class Counters(ctypes.Structure):
            _fields_ = [("size", ctypes.c_uint32), ("faults", ctypes.c_uint32)] + [
                (name, ctypes.c_size_t) for name in (
                    "peak_working_set", "working_set", "quota_peak_paged", "quota_paged", "quota_peak_nonpaged",
                    "quota_nonpaged", "pagefile", "peak_pagefile",
                )
            ]

        counters = Counters()
        counters.size = ctypes.sizeof(counters)
        get_current = ctypes.windll.kernel32.GetCurrentProcess
        get_current.restype = ctypes.c_void_p
        memory = ctypes.windll.psapi.GetProcessMemoryInfo
        memory.argtypes = (ctypes.c_void_p, ctypes.POINTER(Counters), ctypes.c_uint32)
        if memory(get_current(), ctypes.byref(counters), counters.size):
            return counters.peak_working_set
        return None
    if sys.platform.startswith(("linux", "darwin")):
        import resource

        amount = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return amount * 1024 if sys.platform.startswith("linux") else amount
    return None


def _percentiles(samples, field):
    ordered = sorted(sample[field] for sample in samples if sample.get(field) is not None)
    if not ordered:
        return {}
    return {"n": len(ordered), "p50": statistics.median(ordered),
            "p95": ordered[ceil(0.95 * len(ordered)) - 1] if len(ordered) >= 20 else None}


def _measure(call, *, key, phase) -> tuple[object, dict]:
    cpu, wall = process_time_ns(), perf_counter_ns()
    result = call()
    record = {"id": key, "phase": phase, "wall_ns": perf_counter_ns() - wall, "process_cpu_ns": process_time_ns() - cpu}
    if result.usage is not None:
        record["usage"] = asdict(result.usage)
    if result.metrics is not None:
        record["metrics"] = asdict(result.metrics)
    if isinstance(result, Failure):
        record["failure"] = result.code.value
    return result, record


def benchmark_embeddings(model, settings, seed, repeats):
    if not re.fullmatch(r"[0-9a-f]{40}", model.identity.revision):
        return {"status": "unavailable", "reason": "local_revision_required"}, Probe(model.identity, failure=FailureCode.MISCONFIGURED)
    directory = ROOT / settings["cache"] / "snapshots" / model.identity.revision
    weights = directory / "model.safetensors"
    if not weights.is_file():
        return {"status": "unavailable", "reason": "local_model_weights_missing"}, Probe(model.identity, failure=FailureCode.MISSING_MODEL)
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", CUDA_VISIBLE_DEVICES="")
    sys.path.insert(0, str(ROOT / "backend"))
    started_cpu, started_wall = process_time_ns(), perf_counter_ns()
    try:
        import torch
        from embeddings.bge_embeddings import BGEEmbeddingService

        torch.set_num_threads(settings["threads"])
        torch.manual_seed(seed)
        service = BGEEmbeddingService(model_name=str(directory))
    except Exception as error:
        return {"status": "unavailable", "reason": type(error).__name__}, Probe(model.identity, failure=FailureCode.UNAVAILABLE)
    load = {"process_cpu_ns": process_time_ns() - started_cpu, "wall_ns": perf_counter_ns() - started_wall}
    if str(service.model.device) != "cpu":
        return {"status": "unavailable", "reason": "configured_cpu_mismatch"}, Probe(model.identity, failure=FailureCode.MISCONFIGURED)
    runtime = version("sentence-transformers")
    dtype = str(next(service.model.parameters()).dtype)
    limit = service.model.max_seq_length

    def count(text):
        return len(service.model.tokenizer(text, add_special_tokens=True, verbose=False)["input_ids"])

    model = replace(model, quantizations=frozenset({dtype}))
    adapter = BGEAdapter(model, service, count, device=Device.CPU, runtime_version=runtime, observed_context=limit)
    budget = Budget(input_tokens=4096, output_bytes=160_000, timeout_ms=60_000)
    cold, cold_row = _measure(
        lambda: adapter.embed_query(QUESTIONS[0][2], Control(budget)), key=QUESTIONS[0][0], phase="first_after_load",
    )
    docs, indexing = _measure(
        lambda: adapter.embed_documents(tuple(doc[3] for doc in DOCUMENTS), Control(budget)),
        key="r3-corpus-v1", phase="document_batch",
    )
    probe = adapter.probe(Control(budget))
    probe = replace(probe, quantization=dtype, weight_bytes=weights.stat().st_size)
    if isinstance(cold, Failure) or isinstance(docs, Failure) or probe.failure:
        return {"status": "failed", "first_call": cold_row, "document_batch": indexing}, probe

    eligible_docs = [(doc[0], doc[2], vector) for doc, vector in zip(DOCUMENTS, docs.vectors, strict=True) if doc[1] == "north"]
    rows = []
    for repeat in range(repeats):
        for key, scope, question, qrels in QUESTIONS:
            result, row = _measure(lambda: adapter.embed_query(question, Control(budget)), key=key, phase="warm")
            row["repeat"] = repeat
            if not isinstance(result, Failure):
                vector = result.vectors[0]
                rankings = sorted(
                    (-sum(a * b for a, b in zip(vector, candidate, strict=True)), identity)
                    for identity, resource, candidate in eligible_docs if resource == scope
                )
                retrieved = [identity for _, identity in rankings[:settings["top_k"]]]
                hits = len(set(retrieved) & qrels)
                row.update(top1=int(retrieved[0] in qrels), recall=hits / len(qrels),
                           precision=hits / len(retrieved), retrieved=retrieved)
            rows.append(row)
    passed = [row for row in rows if "failure" not in row]
    overflow = adapter.embed_query("word " * (limit + 1), Control(budget))
    cancelled = Cancellation()
    cancelled.cancel()
    cancelled_result = adapter.embed_query("Local cancellation check.", Control(budget, cancelled))
    return {
        "status": "measured" if passed else "failed", "device": "cpu", "torch_cuda_available_in_run": torch.cuda.is_available(),
        "torch_cuda_build": torch.version.cuda,
        "dtype": dtype, "weights_bytes": weights.stat().st_size, "runtime_context_tokens": limit,
        "embedding_dimensions": model.embedding_dimensions, "torch_threads": torch.get_num_threads(),
        "runtime_versions": {"sentence-transformers": runtime, "torch": version("torch")},
        "token_counting": "model tokenizer with special tokens, no truncation",
        "quality_corpus": CORPUS_VERSION, "queries": len(QUESTIONS), "documents": len(DOCUMENTS),
        "top_k": settings["top_k"], "repeats": repeats, "load": load, "first_call": cold_row, "document_batch": indexing,
        "warm_runs": rows, "warm_wall_ns": _percentiles(passed, "wall_ns"),
        "warm_process_cpu_ns": _percentiles(passed, "process_cpu_ns"),
        "quality": {metric: statistics.mean(row[metric] for row in passed) for metric in ("top1", "recall", "precision")} if passed else {},
        "failures": len(rows) - len(passed), "process_peak_rss_bytes": _peak_ram(),
        "peak_vram_bytes": None,
        "over_context_status": overflow.code.value if isinstance(overflow, Failure) else "unexpected_success",
        "pre_cancelled_status": cancelled_result.code.value if isinstance(cancelled_result, Failure) else "unexpected_success",
    }, probe


def benchmark_ollama(model, settings, generation, seed, repeats):
    budget = Budget(
        input_tokens=model.context_tokens, output_tokens=generation["output_tokens"],
        timeout_ms=generation["timeout_ms"], idle_ms=generation["idle_ms"],
    )
    with OllamaAdapter(model, settings["url"], offline_attested=settings["offline_attested"]) as provider:
        probe = provider.probe(Control(Budget(timeout_ms=5000, idle_ms=2000)))
        if probe.failure or not settings["offline_attested"]:
            reason = probe.failure.value if probe.failure else "offline_runtime_attestation_required"
            return {"status": "unavailable", "reason": reason}, probe
        text = GenerationRequest.text("Output exactly R4_READY.", generation["output_tokens"],
                                      temperature=generation["temperature"], seed=seed)
        schema = Schema("r4-instruction-v1", {
            "type": "object", "properties": {"status": {"type": "string"}, "count": {"type": "integer"}},
            "additionalProperties": False, "required": ["status", "count"],
        })
        typed = replace(text, messages=GenerationRequest.text(
            'Return an object with status set to "ready" and count set to 2.', text.output_tokens,
        ).messages, schema=schema)

        def streaming(request):
            for event in provider.stream(request, Control(budget)):
                if isinstance(event, Completed):
                    return event.result
                if isinstance(event, (Failed, Cancelled)):
                    return event.failure
            return Failure(FailureCode.INCOMPLETE)

        rows = []
        for index, (phase, request) in enumerate([
            ("first_unload_after", replace(text, keep_alive="0")), ("warmup", text),
            *(("warm", text) for _ in range(repeats)), ("structured", typed),
        ]):
            result, row = _measure(lambda: streaming(request), key=f"generation-{index}", phase=phase)
            if not isinstance(result, Failure):
                row["correct"] = result.structured == {"status": "ready", "count": 2} if request.schema else result.text.strip() == "R4_READY"
                output, decode = result.usage.output_tokens, result.metrics.decode_ns
                row["provider_tokens_per_second"] = output * 1e9 / decode if output is not None and decode else None
            rows.append(row)
        successful = [row for row in rows if "failure" not in row]
        checked = set()
        if any(row["phase"] != "structured" for row in successful):
            checked.update({Operation.TEXT, Operation.STREAM})
        if any(row["phase"] == "structured" for row in successful):
            checked.add(Operation.STRUCTURED)
        return {"status": "measured" if successful else "failed", "runs": rows,
                "failures": len(rows) - len(successful)}, replace(probe, verified=frozenset(checked))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=CONFIG)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    models, config = read_configuration(args.config)
    hardware = inspect_hardware()
    registry = Registry(models)
    report = {
        "version": "r4-model-pilot-v1", "python": platform.python_version(), "platform": platform.platform(),
        "base_commit": subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip(),
        "config_sha256": hashlib.sha256(args.config.read_bytes()).hexdigest(),
        "hardware": asdict(hardware), "configuration": config, "models": {},
        "unavailable_operations": {
            "vision": "No locally verified VLM or authorized image retrieval adapter.",
            "reranking": "No locally verified ranking model. The scoring port is contract-tested.",
            "quantization_comparison": "No two locally verified variants of one generative model.",
        },
    }
    runtime_files = [Path(__file__), *sorted((ROOT / "tide-research/model_runtime").rglob("*.py")),
                     ROOT / "backend/embeddings/bge_embeddings.py", ROOT / "tide-research/benchmarks/adaptive/measured.py"]
    report["source_sha256"] = {path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                               for path in runtime_files}
    for model in models:
        if model.identity.provider == "ollama":
            result, probe = benchmark_ollama(model, config["ollama"], config["generation"], config["seed"], config["repeats"])
        elif model.identity.provider == "bge":
            result, probe = benchmark_embeddings(model, config["embedding"], config["seed"], config["repeats"])
        else:
            result, probe = {"status": "unavailable", "reason": "provider_not_configured"}, Probe(model.identity, failure=FailureCode.UNSUPPORTED)
        registry.record(model.identity, probe)
        key = f"{model.identity.provider}/{model.identity.name}@{model.identity.revision or 'configured-tag'}"
        report["models"][key] = {"probe": asdict(probe), **result}
    report["embedding_selection"] = asdict(registry.select(Demand(frozenset({Operation.EMBED}), 128), hardware))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True, default=_json_type) + "\n", encoding="utf-8")
    for key, result in report["models"].items():
        print(f"{key}: {result['status']} {result.get('reason', '')}".rstrip())
    print(args.output)


if __name__ == "__main__":
    main()
