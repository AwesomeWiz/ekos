"""Opt-in integration checks over installed artifacts only."""

import os

import pytest

from benchmarks.models.__main__ import CONFIG, ROOT, benchmark_embeddings
from model_runtime.contracts import Budget, Control, Operation
from model_runtime.providers.ollama import OllamaAdapter
from model_runtime.registry import read_configuration

pytestmark = pytest.mark.skipif(os.getenv("AEKOS_R4_LIVE") != "1", reason="set AEKOS_R4_LIVE=1 for installed model probes")


def test_installed_bge_inference_and_context_limits():
    models, config = read_configuration(CONFIG)
    bge = next(model for model in models if model.identity.provider == "bge")
    weights = ROOT / config["embedding"]["cache"] / "snapshots" / bge.identity.revision / "model.safetensors"
    if not weights.is_file():
        pytest.skip("cached BGE snapshot is missing")
    result, probe = benchmark_embeddings(bge, config["embedding"], config["seed"], repeats=1)
    assert result["status"] == "measured"
    assert result["embedding_dimensions"] == 768 and result["failures"] == 0
    assert result["over_context_status"] == "context_overflow" and result["pre_cancelled_status"] == "cancelled"
    assert probe.verified == frozenset({Operation.EMBED})


def test_installed_ollama_generation_probe():
    from benchmarks.models.__main__ import benchmark_ollama

    models, config = read_configuration(CONFIG)
    ollama = next(model for model in models if model.identity.provider == "ollama")
    with OllamaAdapter(ollama, config["ollama"]["url"]) as provider:
        probe = provider.probe(Control(Budget(timeout_ms=5000)))
    if probe.failure:
        pytest.skip(f"configured Ollama model unavailable: {probe.failure.value}")
    if not config["ollama"]["offline_attested"]:
        pytest.skip("Ollama runtime has no offline attestation")
    result, probe = benchmark_ollama(ollama, config["ollama"], config["generation"], config["seed"], repeats=1)
    assert result["status"] == "measured"
    assert Operation.TEXT in probe.verified
