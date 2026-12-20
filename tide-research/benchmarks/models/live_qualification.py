"""Opt-in synthetic qualification of an installed, pinned local text model."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
import json
import os
from pathlib import Path
import platform
import subprocess
from threading import Event, Thread
from time import perf_counter_ns

import httpx

from model_runtime.contracts import (
    Budget, Cancellation, Cancelled, Completed, Control, Device, Failed, Failure, GenerationRequest,
    GenerationResult, Message, ModelConfig, ModelId, Operation, Role, Schema, TextDelta,
)
from model_runtime.live_local import LocalTextAdapter, TEXT_OPERATIONS
from model_runtime.registry import inspect_hardware


SCHEMA = Schema("local-probe-v1", {"type": "object", "properties": {"status": {"enum": ["ready"]}},
                                  "required": ["status"], "additionalProperties": False})


def windows_tree_rss(pid):
    """Sample the selected server and descendants without a psutil dependency."""
    import ctypes
    from ctypes import wintypes
    kernel, psapi = ctypes.windll.kernel32, ctypes.windll.psapi

    class Entry(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD),
                    ("heap", ctypes.c_size_t), ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
                    ("parent", wintypes.DWORD), ("priority", wintypes.LONG), ("flags", wintypes.DWORD),
                    ("image", wintypes.WCHAR * 260)]

    class Memory(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in ("peak", "rss", "quota_peak_paged", "quota_paged",
                                                "quota_peak_nonpaged", "quota_nonpaged", "pagefile", "peak_pagefile")]

    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.Process32FirstW.argtypes = (wintypes.HANDLE, ctypes.POINTER(Entry))
    kernel.Process32NextW.argtypes = (wintypes.HANDLE, ctypes.POINTER(Entry))
    psapi.GetProcessMemoryInfo.argtypes = (wintypes.HANDLE, ctypes.POINTER(Memory), wintypes.DWORD)
    snapshot = kernel.CreateToolhelp32Snapshot(2, 0)
    if snapshot == ctypes.c_void_p(-1).value:
        return None
    parents = {}
    try:
        entry = Entry()
        entry.size = ctypes.sizeof(entry)
        success = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
        while success:
            parents[entry.pid] = entry.parent
            success = kernel.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(snapshot)
    selected = {pid}
    while True:
        expanded = selected | {child for child, parent in parents.items() if parent in selected}
        if expanded == selected:
            break
        selected = expanded
    total = 0
    for process in selected:
        handle = kernel.OpenProcess(0x1000, False, process)
        if not handle:
            continue
        try:
            counters = Memory()
            counters.size = ctypes.sizeof(counters)
            if psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.size):
                total += counters.rss
        finally:
            kernel.CloseHandle(handle)
    return total or None


class ResourceSampler:
    def __init__(self, server_pid):
        self.server_pid = server_pid
        self.stop = Event()
        self.peak_gpu_mib = None
        self.peak_tree_rss = None
        self.samples = 0

    def _sample(self):
        while not self.stop.is_set():
            try:
                result = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                                        capture_output=True, text=True, timeout=3, check=True)
                used = int(result.stdout.splitlines()[0].strip())
                self.peak_gpu_mib = max(self.peak_gpu_mib or 0, used)
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
            if self.server_pid:
                try:
                    if os.name == "nt":
                        total = windows_tree_rss(self.server_pid)
                    else:
                        import psutil
                        server = psutil.Process(self.server_pid)
                        total = sum(p.memory_info().rss for p in (server, *server.children(recursive=True)))
                    if total:
                        self.peak_tree_rss = max(self.peak_tree_rss or 0, total)
                except Exception:
                    pass
            self.samples += 1
            self.stop.wait(0.4)

    def __enter__(self):
        self.thread = Thread(target=self._sample, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.stop.set()
        self.thread.join(timeout=4)

    def result(self):
        return {"samples": self.samples, "peak_gpu_used_mib_system_wide": self.peak_gpu_mib,
                "peak_observed_server_tree_rss_bytes": self.peak_tree_rss}


def record(result, *, matches=None):
    row = {"status": "completed" if isinstance(result, GenerationResult) else result.code.value,
           "usage": asdict(result.usage) if result.usage else None,
           "metrics": asdict(result.metrics) if result.metrics else None}
    if isinstance(result, GenerationResult):
        row["matches_expected"] = matches(result) if matches else None
        if result.metrics.decode_ns and result.usage.output_tokens is not None:
            row["decode_tokens_per_second"] = result.usage.output_tokens * 1e9 / result.metrics.decode_ns
    return row


def run(url, model, version, gpu_layers, threads, server_pid):
    # Control inputs are deliberately synthetic. No corpus or user prompt is logged.
    report = {"model": asdict(model.identity), "runtime_version": version, "hardware": asdict(inspect_hardware()),
              "platform": platform.platform(), "context_tokens_configured": model.context_tokens,
              "gpu_layers_requested": gpu_layers, "threads_requested": threads, "temperature": 0,
              "seed": 7, "runs": {}, "verified": []}
    budget = Budget(input_tokens=8192, output_tokens=128, timeout_ms=90_000, idle_ms=45_000)

    def adapter():
        return LocalTextAdapter(model, url, runtime_version=version, gpu_layers=gpu_layers,
                                threads=threads, offline_attested=True)

    def text(value, keep="5m", tokens=32):
        return GenerationRequest.text(f"Reply with exactly the word {value}.", tokens, seed=7, keep_alive=keep)

    def match(value):
        return lambda answer: answer.text.strip().rstrip(".") == value

    runs = report["runs"]
    with httpx.Client(base_url=url, trust_env=False, timeout=15) as client, adapter() as provider:
        probe = provider.probe(Control(budget))
        report["advertised"] = sorted(probe.advertised)
        report["reported_context"] = probe.context_tokens
        report["quantization"] = probe.quantization
        report["weight_bytes"] = probe.weight_bytes
        if probe.failure:
            report["status"] = probe.failure.value
            return report
        # Unload only this disposable instance before measuring cold load.
        client.post("/api/generate", json={"model": model.identity.name, "keep_alive": 0}).raise_for_status()
        with ResourceSampler(server_pid) as sampler:
            cold = provider.generate(text("READY"), Control(budget))
            runs["cold"] = record(cold, matches=match("READY"))
            for i, value in enumerate(("ALPHA", "BETA", "GAMMA"), 1):
                runs[f"warm_{i}"] = record(provider.generate(text(value), Control(budget)), matches=match(value))
            chat = GenerationRequest((Message(Role.SYSTEM, "Reply with the exact requested uppercase word. No punctuation."),
                                      Message(Role.USER, "Reply with exactly GREEN.")), 32, seed=7)
            runs["chat"] = record(provider.generate(chat, Control(budget)), matches=match("GREEN"))
            multi = GenerationRequest((Message(Role.SYSTEM, "Remember a requested code and return only that code."),
                                       Message(Role.USER, "Remember code ORANGE."),
                                       Message(Role.ASSISTANT, "Understood."),
                                       Message(Role.USER, "What is the remembered code? Reply with exactly the code.")),
                                      32, seed=7)
            runs["multi_turn"] = record(provider.generate(multi, Control(budget)), matches=match("ORANGE"))
            structured = replace(text("READY"), schema=SCHEMA)
            runs["schema"] = record(provider.generate(structured, Control(budget)),
                                    matches=lambda answer: answer.structured == {"status": "ready"})
            raw = GenerationRequest.text('Return exactly the JSON object {"status":"ready"}.', 64, seed=7)
            def json_match(answer):
                try:
                    return json.loads(answer.text) == {"status": "ready"}
                except ValueError:
                    return False
            runs["json"] = record(provider.generate(raw, Control(budget)), matches=json_match)
            events = list(provider.stream(text("STREAM"), Control(budget)))
            final = next((e.result for e in events if isinstance(e, Completed)), None)
            if final:
                runs["stream"] = record(final, matches=match("STREAM"))
                runs["stream"]["delta_events"] = sum(isinstance(e, TextDelta) for e in events)
            else:
                runs["stream"] = {"status": next(e.failure.code.value for e in events if isinstance(e, (Failed, Cancelled)))}
            cancel = Cancellation()
            started = None
            for event in provider.stream(GenerationRequest.text("Count from one to fifty, spelling each number.", 128, seed=7),
                                         Control(budget, cancel)):
                if isinstance(event, TextDelta) and started is None:
                    started = perf_counter_ns()
                    cancel.cancel()
                if isinstance(event, (Failed, Cancelled)):
                    runs["cancellation"] = {"status": event.failure.code.value,
                                            "after_first_delta_ns": perf_counter_ns() - started if started else None}
            runs["timeout"] = record(provider.generate(
                GenerationRequest.text("Write a long description of a fictional garden.", 128),
                Control(replace(budget, timeout_ms=150, idle_ms=150))))
            runs["overflow"] = record(provider.generate(
                GenerationRequest.text("word " * 600, 32), Control(budget)))
            runs["after_failure"] = record(provider.generate(text("RECOVERED"), Control(budget)), matches=match("RECOVERED"))

            def parallel(value):
                with adapter() as individual:
                    return record(individual.generate(text(value), Control(budget)), matches=match(value))

            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(parallel, value) for value in ("ORANGE", "PURPLE")]
                runs["concurrent"] = [f.result() for f in futures]
            report["running_model"] = [{key: row.get(key) for key in ("name", "digest", "size", "size_vram", "context_length")}
                                       for row in client.get("/api/ps").json().get("models", ())]
        report["resources"] = sampler.result()
        if all(runs[key].get("matches_expected") for key in ("cold", "warm_1", "warm_2", "warm_3")):
            report["verified"].append(Operation.TEXT.value)
        for key, op in (("chat", Operation.CHAT), ("schema", Operation.STRUCTURED), ("stream", Operation.STREAM)):
            if runs[key].get("matches_expected") and (key != "chat" or runs["multi_turn"].get("matches_expected")):
                report["verified"].append(op.value)
        report["status"] = "measured"
        client.post("/api/generate", json={"model": model.identity.name, "keep_alive": 0}).raise_for_status()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--digest", required=True)
    parser.add_argument("--runtime", required=True)
    parser.add_argument("--gpu-layers", type=int, default=0)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--server-pid", type=int)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--isolated-no-cloud", action="store_true", required=True)
    args = parser.parse_args()
    model = ModelConfig(ModelId("ollama", "qwen3:1.7b", args.digest), TEXT_OPERATIONS, 2048,
                        frozenset({Device.CPU, Device.CUDA}), quantizations=frozenset({"Q4_K_M"}))
    report = run(args.url, model, args.runtime, args.gpu_layers, args.threads, args.server_pid)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
    print(report["status"], report["verified"])


if __name__ == "__main__":
    main()
