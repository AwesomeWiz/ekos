"""M-H integration compatibility: the Document Pilot must be COLLECTABLE on Linux.

The hosted CI job (`.github/workflows/tide.yml`) runs `python verify_team.py` on
**ubuntu-latest**, which runs `pytest tests/` over the whole directory. The Document
Pilot is Windows-only: its modules bind `ntdll`/`kernel32`/`advapi32` through
`ctypes.WinDLL` at import time, and some suites import `_winapi` or subclass Windows-only
types at module scope.

A `pytest.mark.skipif` on each test is **not** sufficient for that: it is evaluated after
the module has already been imported, so an import-time failure breaks *collection* and
fails the whole CI job before a single test is selected. Such modules need
`pytest.skip(..., allow_module_level=True)` ahead of the Windows imports.

This test proves the property instead of assuming it, by importing every Document Pilot
test module in a subprocess that simulates Linux: `sys.platform` is set to `"linux"`,
the `WinDLL` family is removed from `ctypes`, and `_winapi`/`msvcrt`/`winreg` are blocked.
The third-party stack is pre-loaded first, because pytest itself imports `msvcrt` on
Windows and would otherwise be caught by the block.

Audit finding **D9**: all five suites that needed the import-time guard were untracked, so
the hosted CI job had never seen them; without this, the first publish would have failed
collection on Linux.
"""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys

import pytest

# Simulating Linux is only meaningful FROM Windows; on Linux the real thing already ran.
pytestmark = pytest.mark.skipif(sys.platform != "win32",
                                reason="simulates Linux collection; only meaningful on Windows")

_TESTS_DIR = Path(__file__).resolve().parent
_RESEARCH_DIR = _TESTS_DIR.parent

_SIMULATE = '''
import builtins, importlib.util, sys
from pathlib import Path

sys.platform = "linux"

# Pre-load the third-party stack BEFORE blocking: pytest imports msvcrt on Windows.
import pytest
import tide.document_pilot

import ctypes
for _name in ("WinDLL", "OleDLL", "WinError", "windll", "oledll"):
    if hasattr(ctypes, _name):
        delattr(ctypes, _name)

_BLOCKED = {"_winapi", "msvcrt", "winreg"}
_real_import = builtins.__import__
def _guard(name, *a, **k):
    if name.split(".")[0] in _BLOCKED:
        raise ImportError("no module named %r (simulated Linux)" % name)
    return _real_import(name, *a, **k)
builtins.__import__ = _guard
for _mod in [m for m in sys.modules if m.split(".")[0] in _BLOCKED]:
    del sys.modules[_mod]

failures = []
for path in sorted(Path(sys.argv[1]).glob("test_document_pilot*.py")):
    spec = importlib.util.spec_from_file_location("_sim_" + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except BaseException as exc:
        text = type(exc).__name__ + ": " + str(exc)
        if "Skipped" not in type(exc).__name__:
            failures.append(path.name + " -> " + text[:200])
for line in failures:
    print(line)
sys.exit(1 if failures else 0)
'''


def test_every_document_pilot_test_module_is_linux_collectable(tmp_path):
    script = tmp_path / "simulate_linux_collection.py"
    script.write_text(_SIMULATE, encoding="utf-8")
    env = {
        "PATH": __import__("os").environ.get("PATH", ""),
        "SYSTEMROOT": __import__("os").environ.get("SYSTEMROOT", ""),
        "PYTHONPATH": str(_RESEARCH_DIR) + ";" + str(_TESTS_DIR),
    }
    result = subprocess.run([sys.executable, str(script), str(_TESTS_DIR)],
                            capture_output=True, text=True, env=env, timeout=300)
    assert result.returncode == 0, (
        "these Document Pilot test modules would fail COLLECTION on Linux CI; add "
        "pytest.skip(..., allow_module_level=True) before their Windows imports:\n"
        + result.stdout + result.stderr)


def test_windows_only_suites_declare_an_import_time_guard():
    """Any suite importing a Windows-only module at top level needs the module-level skip."""
    offenders = []
    for path in sorted(_TESTS_DIR.glob("test_document_pilot*.py")):
        text = path.read_text(encoding="utf-8")
        imports_windows = any(
            line.startswith(("import _winapi", "import msvcrt", "import winreg"))
            or line.startswith("from tide.document_pilot.ocr_worker import win_fs")
            for line in text.splitlines())
        if imports_windows and "allow_module_level" not in text:
            offenders.append(path.name)
    assert not offenders, offenders
