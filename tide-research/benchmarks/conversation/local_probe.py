"""Repeat the frozen local synthetic text request with a CPU-friendly idle budget."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
from time import perf_counter_ns

from benchmarks.multimodal.qualify import verify_manifest
from model_runtime.contracts import Budget, Device, Failure, GenerationRequest, ModelConfig, ModelId, Operation
from multimodal_intelligence.runtime import Endpoint, QualificationAdapter, QualificationControl


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", required=True)
    parser.add_argument("--digest", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new output path")
    url = "http://127.0.0.1:11434"
    manifest = verify_manifest(Path("benchmarks/multimodal/manifest-v1.json"))
    config = ModelConfig(ModelId("ollama", "qwen3:1.7b", args.digest),
                         frozenset({Operation.TEXT, Operation.CHAT, Operation.STRUCTURED}),
                         2048, frozenset({Device.CPU}), quantizations=frozenset({"Q4_K_M"}))
    report = dict(runtime=args.runtime, digest=args.digest, manifest=manifest, context=2048,
                  idle_ms=30000, timeout_ms=60000, cases=[])
    with QualificationAdapter(config, Endpoint(url, args.runtime), allowlist=frozenset({url}),
                              authorized_synthetic=True) as adapter:
        for keep_alive in ("0", "5m", "5m"):
            start = perf_counter_ns()
            response = adapter.generate(GenerationRequest.text("Return exactly the word TEST.", 16, keep_alive=keep_alive),
                                        QualificationControl(Budget(timeout_ms=60000, idle_ms=30000,
                                                                    input_tokens=8192, output_tokens=512)))
            row = dict(keep_alive=keep_alive, wall_ns=perf_counter_ns() - start)
            if isinstance(response, Failure):
                row["failure"] = response.code
            else:
                row.update(matches_expected=response.text.strip() == "TEST", metrics=asdict(response.metrics),
                           usage=asdict(response.usage))
            report["cases"].append(row)
    with args.output.open("x", encoding="utf8") as output:
        json.dump(report, output, indent=2, default=str)


if __name__ == "__main__":
    main()
