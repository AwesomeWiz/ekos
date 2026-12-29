"""M-E: child-process entry point for a spawned OCR worker.

The broker spawns ``python worker_entry.py --bootstrap <handle>`` with a restricted
inherited handle set. This module reads the startup config over the inherited
bootstrap pipe, re-validates every inherited handle, and then runs one of two
explicitly development/test modes:

* ``probe``    — report which inherited handles are valid and whether a sentinel
                 handle leaked, then block until the broker ends it (used to prove
                 restricted inheritance and Job termination with a real child).
* ``serve-dev``— run the real M-D :class:`OcrWorker` lifecycle with a SYNTHETIC OCR
                 backend. This proves broker↔worker plumbing end to end WITHOUT real
                 models or real OCR.

Neither mode performs real OCR, downloads models, or proves cross-account security.
A production worker that loads real approved models through M-A staging is M-F/M-G
wiring and is deliberately NOT implemented here. In ``serve-dev`` the config's own
models are self-approved — valid only because the backend is synthetic; the real
approval path (``APPROVED_MODELS`` + reviewed artifacts) is never bypassed in
production.
"""
from __future__ import annotations

from pathlib import Path
import sys

# Make the tide package importable when spawned as a bare script.
_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from tide.document_pilot.ocr_worker import worker_bootstrap as boot      # noqa: E402
from tide.document_pilot.ocr_worker import worker_handles as wh          # noqa: E402
from tide.document_pilot.ocr_worker import worker_main as wm             # noqa: E402
from tide.document_pilot.ocr_worker.worker_main import OcrGeometry, OcrWorker  # noqa: E402


class _SyntheticBackend:
    """A stand-in OCR backend: returns an empty, well-formed result. Never real OCR."""

    def run(self, image_bytes, *, width, height):
        return OcrGeometry(blocks=[], lines=[], diagnostics=[
            {"code": "synthetic", "message": "dev synthetic backend", "severity": "info"}])

    def close(self):
        pass


def _self_approved(config):
    table: dict = {}
    for model in config.models:
        table.setdefault(model.role, {}).setdefault(model.model_id, {})[model.fingerprint()] = model.model_version
    return table


def _run_probe(config, extras) -> int:
    provided = {"lifecycle_read": config.handle_specs()["lifecycle_read"].handle,
                "lifecycle_write": config.handle_specs()["lifecycle_write"].handle}
    report = {"handles_valid": False, "roles": [], "sentinel_valid": None}
    try:
        registry = wh.validate_inherited_handles(config.handle_specs(), provided)
        report["handles_valid"] = True
        report["roles"] = sorted(registry.roles)
    except wh.HandleError:
        report["handles_valid"] = False
    sentinel = extras.get("sentinel_handle")
    if sentinel is not None:
        report["sentinel_valid"] = wh.handle_is_valid(int(sentinel))
    import json
    boot.write_bootstrap(provided["lifecycle_write"], json.dumps(report).encode("utf-8"))
    # Block until the broker ends us (EOF on the lifecycle-read end) or terminates the
    # Job. This keeps a live child for Job-termination tests.
    try:
        boot.read_bootstrap(provided["lifecycle_read"])
    except boot.BootstrapError:
        pass
    return 0


def _run_serve_dev(config, extras) -> int:
    provided = {"lifecycle_read": config.handle_specs()["lifecycle_read"].handle,
                "lifecycle_write": config.handle_specs()["lifecycle_write"].handle}
    worker = OcrWorker(config, provided, loader=lambda c: _SyntheticBackend(),
                       approved_models=_self_approved(config))
    state = worker.run()
    return 0 if state is wm.WorkerState.STOPPED else 3


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 2 or argv[0] != "--bootstrap":
        return 2
    try:
        handle = int(argv[1])
    except ValueError:
        return 2
    try:
        data = boot.read_bootstrap(handle)
        config, extras = boot.decode_config(data)
    except boot.BootstrapError:
        return 4
    mode = extras.get("mode")
    if mode == "probe":
        return _run_probe(config, extras)
    if mode == "serve-dev":
        return _run_serve_dev(config, extras)
    return 5


if __name__ == "__main__":
    sys.exit(main())
