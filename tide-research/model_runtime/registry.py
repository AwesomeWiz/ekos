"""Declared configuration, recent probe results and hard model eligibility."""

import csv
import ctypes
import json
import os
import platform
import subprocess
from dataclasses import dataclass, replace
from pathlib import Path

from .contracts import Device, FailureCode, MemoryEstimate, ModelConfig, ModelId, Operation, Probe, nonnegative


@dataclass(frozen=True, slots=True)
class MemoryDevice:
    device: Device
    label: str
    total_bytes: int | None
    free_bytes: int | None
    driver: str | None = None


@dataclass(frozen=True, slots=True)
class Hardware:
    cpu: str
    logical_processors: int | None
    memory_devices: tuple[MemoryDevice, ...]


def _ram() -> tuple[int | None, int | None]:
    if os.name == "nt":
        class WindowsMemory(ctypes.Structure):
            _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32)] + [
                (name, ctypes.c_uint64) for name in (
                    "total", "free", "page_total", "page_free", "virtual_total", "virtual_free", "extended_free",
                )
            ]

        status = WindowsMemory()
        status.length = ctypes.sizeof(status)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return status.total, status.free
    elif hasattr(os, "sysconf"):
        try:
            size = os.sysconf("SC_PAGE_SIZE")
            return size * os.sysconf("SC_PHYS_PAGES"), size * os.sysconf("SC_AVPHYS_PAGES")
        except (OSError, ValueError):
            pass
    return None, None


def inspect_hardware() -> Hardware:
    total, free = _ram()
    devices = [MemoryDevice(Device.CPU, "host RAM", total, free)]
    try:
        output = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total,memory.free,driver_version", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, check=True, timeout=3,
        ).stdout
        for label, total_mib, free_mib, driver in csv.reader(output.splitlines(), skipinitialspace=True):
            devices.append(MemoryDevice(Device.CUDA, label, int(total_mib) << 20, int(free_mib) << 20, driver))
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return Hardware(platform.processor() or platform.machine(), os.cpu_count(), tuple(devices))


@dataclass(frozen=True, slots=True)
class Demand:
    operations: frozenset[Operation]
    context_tokens: int
    images: int = 0
    latency_limit_ms: int | None = None
    quantization: str | None = None

    def __post_init__(self) -> None:
        nonnegative(self.context_tokens, self.images)
        if self.latency_limit_ms is not None:
            nonnegative(self.latency_limit_ms)
        if not self.operations or not self.context_tokens:
            raise ValueError("A selection requires operations and a positive context.")


@dataclass(frozen=True, slots=True)
class Choice:
    model: ModelId
    device: Device
    device_label: str
    estimated_bytes: int
    score: int
    latency_ms: int | None


@dataclass(frozen=True, slots=True)
class Selection:
    choice: Choice | None
    rejected: tuple[tuple[ModelId, str], ...]


class Registry:
    def __init__(self, models: tuple[ModelConfig, ...]):
        self._models = {model.identity: model for model in models}
        if len(self._models) != len(models):
            raise ValueError("Duplicate model identity.")
        self._probes: dict[ModelId, Probe] = {}

    def record(self, configured: ModelId, probe: Probe) -> None:
        if configured not in self._models:
            raise ValueError("Probe is for an unregistered model.")
        received = probe.identity
        configured_revision, received_revision = configured.revision, received.revision
        if configured.provider == "ollama":
            configured_revision = configured_revision.removeprefix("sha256:").lower()
            received_revision = received_revision.removeprefix("sha256:").lower()
        if ((received.provider, received.name) != (configured.provider, configured.name)
                or (not probe.failure and configured_revision and received_revision != configured_revision)):
            raise ValueError("Probe identity or revision differs from configuration.")
        self._probes[configured] = probe

    def select(self, demand: Demand, hardware: Hardware, *, latency_price: int = 1) -> Selection:
        nonnegative(latency_price)
        choices, rejected = [], []
        for identity, config in sorted(self._models.items()):
            probe = self._probes.get(identity)
            if not config.local:
                reason = "locality"
            elif probe is None or probe.failure:
                reason = probe.failure.value if probe and probe.failure else "not_probed"
            elif not demand.operations <= config.operations & (probe.advertised | probe.verified):
                reason = "capabilities"
            elif probe.context_tokens is None or demand.context_tokens > min(config.context_tokens, probe.context_tokens):
                reason = "context"
            elif demand.images and (Operation.VISION not in demand.operations or demand.images > config.max_images):
                reason = "images"
            elif ((demand.quantization and demand.quantization != probe.quantization)
                  or (config.quantizations and probe.quantization not in config.quantizations)):
                reason = "quantization"
            elif demand.latency_limit_ms is not None and config.latency_ms is None:
                reason = "latency_unverified"
            elif demand.latency_limit_ms is not None and config.latency_ms > demand.latency_limit_ms:
                reason = "latency"
            elif config.memory is None:
                reason = "memory_unverified"
            else:
                observed_weights = max(config.memory.weights_bytes, probe.weight_bytes or 0)
                estimate = replace(config.memory, weights_bytes=observed_weights)
                estimated = estimate.required_bytes(demand.context_tokens)
                eligible = [
                    device for device in hardware.memory_devices
                    if device.device in config.devices & probe.devices
                    and device.free_bytes is not None and estimated <= device.free_bytes
                ]
                if eligible:
                    device = min(eligible, key=lambda d: (d.device, d.label))
                    choices.append(Choice(probe.identity, device.device, device.label, estimated,
                                          config.utility_points - latency_price * (config.latency_ms or 0),
                                          config.latency_ms))
                    continue
                reason = "device_or_memory"
            rejected.append((identity, reason))
        winner = min(choices, key=lambda c: (bool(latency_price and c.latency_ms is None), -c.score,
                                              c.model, c.device, c.device_label), default=None)
        return Selection(winner, tuple(rejected))


def read_configuration(path: Path) -> tuple[tuple[ModelConfig, ...], dict]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if raw.get("version") != "r4-model-config-v1":
        raise ValueError("Unsupported model configuration version.")
    models = []
    for item in raw["models"]:
        fields = dict(item)
        fields["identity"] = ModelId(**fields["identity"])
        fields["operations"] = frozenset(map(Operation, fields["operations"]))
        fields["devices"] = frozenset(map(Device, fields["devices"]))
        fields["quantizations"] = frozenset(fields.get("quantizations", ()))
        if fields.get("memory") is not None:
            fields["memory"] = MemoryEstimate(**fields["memory"])
        models.append(ModelConfig(**fields))
    return tuple(models), raw
