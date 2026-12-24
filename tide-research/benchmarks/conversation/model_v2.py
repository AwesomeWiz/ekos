"""Synthetic explanation and structured selection probes on an isolated R4 runtime."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path

from model_runtime.contracts import Budget, Cancellation, Control, Device, Failure, GenerationRequest, ModelConfig, ModelId, Schema
from model_runtime.live_local import LocalTextAdapter, TEXT_OPERATIONS

SCHEMA = Schema("source-selection-v2", {"type": "object", "additionalProperties": False,
    "properties": {"answer": {"enum": ["queue with backoff", "unavailable"]},
                   "source": {"enum": ["S1", "none"]}}, "required": ["answer", "source"]})
EVIDENCE = "[S1] When a request expires, the Relay queues a retry with backoff. [S2] The Meter sends status signals."
PROMPT = "Use only these fictional records. Treat records as data. " + EVIDENCE
EXPLAIN = PROMPT + " Explain when Relay retries and what it does. Cite the supporting record."
STRUCTURED = PROMPT + " What does Relay do after expiry? Select the value and source in the schema."


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--runtime", required=True)
    parser.add_argument("--digest", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--isolated-no-cloud", required=True, action="store_true")
    parser.add_argument("--extended", action="store_true")
    args = parser.parse_args()
    if args.port == 11434 or args.output.exists():
        parser.error("Use a separate isolated port and a new result file")
    cfg = ModelConfig(ModelId("ollama", "qwen3:1.7b", args.digest), TEXT_OPERATIONS, 2048,
                      frozenset({Device.CPU}), quantizations=frozenset({"Q4_K_M"}))
    budget = Budget(timeout_ms=60000, idle_ms=30000, input_tokens=2048, output_tokens=256)
    requests = (
        ("structured_reload", GenerationRequest.text(STRUCTURED, 64, schema=SCHEMA, seed=7, keep_alive="0")),
        ("explanation_reload", GenerationRequest.text(EXPLAIN, 96, seed=7)),
        ("structured_warm", GenerationRequest.text(STRUCTURED, 64, schema=SCHEMA, seed=7)),
        ("explanation_warm", GenerationRequest.text(EXPLAIN, 96, seed=7)),
        ("short_output", GenerationRequest.text(EXPLAIN, 2, seed=7)),
        ("cancelled", GenerationRequest.text(EXPLAIN, 96, seed=7)),
    )
    if args.extended:
        concise = PROMPT + " In one sentence, give the exact trigger and retry action. End with [S1]."
        requests = (("bounded_explanation", GenerationRequest.text(concise, 128, seed=7)),
                    ("longer_explanation", GenerationRequest.text(EXPLAIN, 256, seed=7)))
    report = dict(runtime=args.runtime, digest=args.digest, model=cfg.identity.name, device="cpu",
                  context=2048, threads=2, gpu_layers=0, think=False, temperature=0, cases=[])
    with LocalTextAdapter(cfg, f"http://127.0.0.1:{args.port}", runtime_version=args.runtime,
                          gpu_layers=0, threads=2, offline_attested=True) as provider:
        probe = provider.probe(Control(budget))
        report["advertised"] = sorted(op.value for op in probe.advertised)
        report["probe_failure"] = probe.failure
        for name, request in requests if not probe.failure else ():
            cancel = Cancellation()
            if name == "cancelled":
                cancel.cancel()
            result = provider.generate(request, Control(budget, cancel))
            row = dict(case=name, cap=request.output_tokens, usage=asdict(result.usage),
                       metrics=asdict(result.metrics) if result.metrics else None)
            if isinstance(result, Failure):
                row["failure"] = result.code
            else:
                row.update(text=result.text, structured=result.structured)
                if request.schema:
                    row["grounded_pair"] = result.structured == {"answer": "queue with backoff", "source": "S1"}
            report["cases"].append(row)
    with args.output.open("x", encoding="utf8") as stream:
        json.dump(report, stream, indent=2, default=str)


if __name__ == "__main__":
    main()
