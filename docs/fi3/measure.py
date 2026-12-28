"""Local controlled observations only. Collect stage times, never request contents."""
from collections import defaultdict
from functools import wraps
from pathlib import Path
from time import perf_counter_ns, process_time_ns
import ctypes
import json
import os
import sys

ROOT = Path(__file__).resolve().parents[2]
samples = defaultdict(list)


def observe(target, method, stage):
    original = getattr(target, method)

    @wraps(original)
    def timed(*args, **kwargs):
        start = perf_counter_ns()
        result = original(*args, **kwargs)
        elapsed = round((perf_counter_ns() - start) / 1e6, 3)
        name = stage(result, args) if callable(stage) else stage
        if name:
            samples[name].append(elapsed)
        return result

    setattr(target, method, timed)


def request_stage(response, args):
    path = response.request.url.path
    if path.endswith("/sync"):
        return "http_sync_fixture"
    if path == "/api/chat":
        return "http_chat_cited" if response.json().get("sources") else "http_chat_withheld"
    if path in ("/api/graph", "/api/search"):
        return "http_" + path.split("/")[-1]


def peak_bytes():
    if sys.platform != "win32":
        return None
    from ctypes import wintypes
    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD),
                    ("peak", ctypes.c_size_t), ("rest", ctypes.c_size_t * 7)]
    data = Counters()
    data.cb = ctypes.sizeof(data)
    if ctypes.windll.psapi.GetProcessMemoryInfo(wintypes.HANDLE(-1), ctypes.byref(data), data.cb):
        return data.peak


if __name__ == "__main__":
    os.chdir(ROOT / "backend")
    sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "tide-research")]
    os.environ.update(POSTGRES_URL="sqlite:///:memory:", AEKOS_ENVIRONMENT="development",
                      PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    import pytest
    from fastapi.testclient import TestClient
    from services import github_service, github_preflight
    from intelligence import native_turn, durable_fresh
    from intelligence.eligible_snapshot import FixtureProvider

    for method in ("begin_publication", "index_github_data", "verify_indexed_documents", "finish_publication"):
        observe(github_service, method, method)
    observe(github_preflight, "check_fixture_inventory", "inventory_preflight")
    observe(native_turn, "compile_question", "compile_clause")
    observe(FixtureProvider, "acquire", "fixture_acquire")
    observe(TestClient, "request", request_stage)
    for stage in ("_prepare_fresh", "_evaluate_fresh", "_seal_fresh", "authorized_claim"):
        observe(durable_fresh, stage, stage)
    cpu, wall = process_time_ns(), perf_counter_ns()
    result = pytest.main(["-q", "--tb=short", "-p", "no:cacheprovider",
                          "tests/test_fi3_github.py::test_publication_to_fixture_turn",
                          "tests/test_fi3_github.py::test_controlled_ledger_preflight",
                          "tests/test_durable_fresh_service.py::test_authenticated_durable_fresh_application"])
    if result:
        sys.exit(result)
    report = dict(profile="controlled synthetic only", samples_ms=dict(samples),
                  process_cpu_ms=round((process_time_ns()-cpu)/1e6, 3),
                  elapsed_ms=round((perf_counter_ns()-wall)/1e6, 3),
                  process_peak_working_set_bytes=peak_bytes(),
                  provider_network_ms=None, llm_calls=0, llm_tokens=0)
    print(json.dumps(report, indent=2))
    if "--record" in sys.argv:
        Path(__file__).with_name("controlled.json").write_bytes((json.dumps(report, indent=2)+"\n").encode())
