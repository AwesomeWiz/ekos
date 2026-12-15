"""Prove the oracle is independent of B0, the AT01 harness and the AEKOS backend."""

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

from builders import fact, grants_for, packet

ORACLE_ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ORACLE_ROOT / "tide_oracle"
ENTRY = ORACLE_ROOT / "oracle_main.py"
SOURCES = sorted(PACKAGE.rglob("*.py")) + [ENTRY]

# Production and harness modules the oracle must never touch.
FORBIDDEN_ROOTS = {
    "tide", "at01_harness", "issue_examples", "intelligence", "adaptive_planner", "multimodal_reasoning",
    "backend", "api", "services", "auth", "knowledge", "vector_db", "graph", "embeddings", "connectors",
    "models", "schemas", "config", "main",
}


def _imported_roots(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    roots = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            roots.add(node.module.split(".")[0])
    return roots


def test_sources_import_only_the_standard_library_and_the_oracle_package():
    assert SOURCES, "no oracle sources found"
    offenders = {}
    for path in SOURCES:
        foreign = {root for root in _imported_roots(path)
                   if root != "tide_oracle" and root not in sys.stdlib_module_names}
        if foreign:
            offenders[str(path.relative_to(ORACLE_ROOT))] = sorted(foreign)
    assert offenders == {}


def test_no_forbidden_module_is_named_anywhere_in_imports():
    for path in SOURCES:
        assert not (_imported_roots(path) & FORBIDDEN_ROOTS), path


def test_relative_imports_stay_inside_the_package():
    for path in sorted(PACKAGE.rglob("*.py")):
        depth = len(path.relative_to(PACKAGE).parts) - 1
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.level:
                assert node.level <= depth + 1, f"{path}: relative import escapes tide_oracle"


def test_no_dynamic_imports_or_path_manipulation_inside_the_package():
    for path in sorted(PACKAGE.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        attributes = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
        assert "__import__" not in names and "importlib" not in _imported_roots(path), path
        assert "path" not in attributes or "sys" not in names, f"{path} manipulates sys.path"


def _sample_stdin() -> bytes:
    record = fact()
    return json.dumps([packet(facts=[record], policy={"read_grants": grants_for(record), "read_denies": []})]).encode()


def _decoy_tree(tmp_path: Path) -> Path:
    """Packages named like production modules that fail loudly if imported."""
    root = tmp_path / "decoys"
    for name in ("tide", "backend", "at01_harness"):
        package = root / name
        package.mkdir(parents=True)
        (package / "__init__.py").write_text(f"raise ImportError('independence tripwire: {name} imported')\n")
    return root


def test_entry_point_runs_isolated_like_the_at01_harness(tmp_path):
    completed = subprocess.run([sys.executable, "-I", str(ENTRY), "--validate-only"], input=_sample_stdin(),
                               capture_output=True, cwd=tmp_path, timeout=60, check=False)
    assert completed.returncode == 0, completed.stderr.decode()
    assert json.loads(completed.stdout) == {"packets": 1, "templates": {"service_owners": 1}}


def test_decoy_production_packages_on_the_path_are_never_imported(tmp_path):
    decoys = _decoy_tree(tmp_path)
    environment = {**os.environ, "PYTHONPATH": str(decoys)}
    # Not isolated on purpose: PYTHONPATH and the working directory both expose the decoys.
    completed = subprocess.run([sys.executable, str(ENTRY), "--validate-only"], input=_sample_stdin(),
                               capture_output=True, cwd=decoys, env=environment, timeout=60, check=False)
    assert completed.returncode == 0, completed.stderr.decode()
    assert b"tripwire" not in completed.stderr


def test_loaded_modules_are_standard_library_or_oracle_only(tmp_path):
    probe = (
        "import json, sys\n"
        f"sys.path.insert(0, {str(ORACLE_ROOT)!r})\n"
        "import tide_oracle, tide_oracle.schema, tide_oracle.identity, tide_oracle.temporal, tide_oracle.acl\n"
        "import tide_oracle.visibility, tide_oracle.materialize, tide_oracle.canonical, tide_oracle.judgment\n"
        "import tide_oracle.cli, tide_oracle.templates, tide_oracle.evaluate, tide_oracle.compare\n"
        "import tide_oracle.templates.service_owners, tide_oracle.templates.membership\n"
        "import tide_oracle.templates.resolvers, tide_oracle.guards, tide_oracle.evidence\n"
        "import tide_oracle.compiler, tide_oracle.invalidation\n"
        "roots = {name.split('.')[0] for name in sys.modules}\n"
        "allowed = {'tide_oracle', '__main__'} | set(sys.stdlib_module_names)\n"
        "print(json.dumps(sorted(roots - allowed)))\n"
    )
    completed = subprocess.run([sys.executable, "-I", "-c", probe], capture_output=True, cwd=tmp_path,
                               timeout=60, check=False)
    assert completed.returncode == 0, completed.stderr.decode()
    assert json.loads(completed.stdout) == []


def test_invalid_input_fails_closed_without_echoing_data(tmp_path):
    bad = json.dumps([packet(facts=[fact(fields={"service_id": "s", "owner_id": "secret-owner", "x": 1})])]).encode()
    completed = subprocess.run([sys.executable, "-I", str(ENTRY), "--validate-only"], input=bad,
                               capture_output=True, cwd=tmp_path, timeout=60, check=False)
    assert completed.returncode == 2 and completed.stdout == b""
    assert b"secret-owner" not in completed.stderr


def test_evaluation_mode_emits_the_at01_document(tmp_path):
    completed = subprocess.run([sys.executable, "-I", str(ENTRY)], input=_sample_stdin(),
                               capture_output=True, cwd=tmp_path, timeout=60, check=False)
    assert completed.returncode == 0, completed.stderr.decode()
    document = json.loads(completed.stdout)
    assert list(document) == ["unit/case/service_owners"]
    assert document["unit/case/service_owners"]["result"]["rows"][0]["owner_id"] == "user:alice"


def test_traces_go_only_to_the_requested_file(tmp_path):
    trace = tmp_path / "trace.json"
    completed = subprocess.run([sys.executable, "-I", str(ENTRY), f"--trace={trace}"], input=_sample_stdin(),
                               capture_output=True, cwd=tmp_path, timeout=60, check=False)
    assert completed.returncode == 0, completed.stderr.decode()
    assert b"hidden_candidates" not in completed.stdout
    recorded = json.loads(trace.read_text(encoding="utf-8"))
    assert recorded["unit/case/service_owners"]["status"] == "exact"
    assert ["hidden_candidates", 0] in recorded["unit/case/service_owners"]["trace"]


def test_evidence_goes_only_to_the_requested_file_and_stdout_is_unchanged(tmp_path):
    evidence = tmp_path / "evidence.json"
    stdin = _sample_stdin()
    plain = subprocess.run([sys.executable, "-I", str(ENTRY)], input=stdin, capture_output=True, cwd=tmp_path,
                           timeout=60, check=False)
    completed = subprocess.run([sys.executable, "-I", str(ENTRY), f"--evidence={evidence}", "--trace=" + str(tmp_path / "t")],
                               input=stdin, capture_output=True, cwd=tmp_path, timeout=60, check=False)
    assert completed.returncode == 0, completed.stderr.decode()
    assert completed.stdout == plain.stdout
    assert b"resources" not in completed.stdout and b"guards" not in completed.stdout
    recorded = json.loads(evidence.read_text(encoding="utf-8"))["unit/case/service_owners"]
    assert (recorded["status"], recorded["evidence_completeness"]) == ("exact", "complete")
    assert recorded["bundle"]["guards"] == [{"tenant": "t:alpha", "relation": "ownership", "key_kind": "service_id",
                                             "value": "svc:payments"}]
    for bad in ("--evidence=", "--evidence"):
        rejected = subprocess.run([sys.executable, "-I", str(ENTRY), bad], input=stdin, capture_output=True,
                                  cwd=tmp_path, timeout=60, check=False)
        assert rejected.returncode == 2 and rejected.stdout == b""


def test_evaluation_mode_matches_the_in_process_evaluator(tmp_path):
    from tide_oracle.evaluate import evaluate_packets
    from tide_oracle.schema import parse_packets

    stdin = _sample_stdin()
    completed = subprocess.run([sys.executable, "-I", str(ENTRY)], input=stdin, capture_output=True, cwd=tmp_path,
                               timeout=60, check=False)
    expected = {key: value.wire() for key, value in evaluate_packets(parse_packets(json.loads(stdin))).items()}
    assert json.loads(completed.stdout) == expected
