"""M-H preparation tests: read-only evidence collection and requirement traceability.

These test the *evidence machinery*, not any security boundary. The point of the suite is
that the machinery cannot flatter the project: on an unprovisioned machine it must report
NOT QUALIFIED, and the traceability table must stay in step with the §8 matrix and name
modules and test files that actually exist.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows-only")

if sys.platform == "win32":
    from tide.document_pilot.ocr_worker import acceptance_evidence as ev
    from tide.document_pilot.ocr_worker import qualify_cross_account as q
else:  # pragma: no cover
    ev = q = None

_TESTS_DIR = Path(__file__).resolve().parent
_PKG_DIR = _TESTS_DIR.parent / "tide" / "document_pilot" / "ocr_worker"


@windows_only
def test_environment_probe_is_read_only_and_reports_absent_accounts():
    facts = ev.collect_environment()
    assert facts.current_user_sid.startswith("S-")
    assert {f.name for f in facts.accounts} == set(ev.REQUIRED_PRINCIPALS)
    for fact in facts.accounts:
        # Absence is evidence, not an error: a missing account must not raise.
        assert isinstance(fact.resolves, bool)
        if not fact.resolves:
            assert fact.sid == ""


@windows_only
def test_environment_snapshot_carries_no_machine_or_user_name():
    """The bundle is shareable, so it must not leak the operator's machine or account name."""
    blob = ev.collect().to_json()
    import os
    for private in (os.environ.get("COMPUTERNAME", ""), os.environ.get("USERNAME", "")):
        if private:
            assert private.lower() not in blob.lower()


@windows_only
def test_unprovisioned_machine_reports_not_qualified():
    bundle = ev.collect()
    assert bundle.verdict_qualified is False
    assert bundle.principals_provisioned is False
    report = ev.render_markdown(bundle)
    assert "NOT QUALIFIED" in report
    assert "No cross-account isolation claim may be made" in report
    assert "not provisioned on this machine" in report


@windows_only
def test_absent_accounts_are_an_absence_of_evidence_not_a_disproof():
    # Unprovisioned stand-ins must be pairwise distinct, so E1 reports NOT-QUALIFIED
    # ("no live token SID was observed") rather than FAIL ("identities are collapsed").
    assert ev.UNPROVISIONED_BROKER_SID != ev.UNPROVISIONED_WORKER_SID
    bundle = ev.collect()
    by_id = {c["id"]: c for c in bundle.checks}
    assert by_id["E1"]["status"] == q.STATUS_NOT_QUALIFIED
    assert "no live token SID was observed" in by_id["E1"]["detail"]
    assert bundle.failed_checks == ()


@windows_only
def test_bundle_emits_the_complete_matrix_and_is_json_serialisable():
    bundle = ev.collect()
    ids = {c["id"] for c in bundle.checks}
    assert {item_id for item_id, _, _ in q.ACCEPTANCE_ITEMS} <= ids
    assert set(bundle.missing_required_checks) == set()      # all present, none passing
    parsed = json.loads(bundle.to_json())
    assert parsed["verdict_qualified"] is False
    assert len(parsed["trace"]) == len(q.ACCEPTANCE_ITEMS)


@windows_only
def test_traceability_covers_every_section_8_item_exactly_once():
    traced = [t.item for t in ev.REQUIREMENT_TRACE]
    assert sorted(traced) == sorted({item_id for item_id, _, _ in q.ACCEPTANCE_ITEMS})
    assert len(traced) == len(set(traced))


@windows_only
def test_traceability_names_real_modules_and_real_test_files():
    """A traceability table that points at files which do not exist is worse than none."""
    for trace in ev.REQUIREMENT_TRACE:
        for token in trace.tests.split(";"):
            name = token.strip()
            if name:
                assert (_TESTS_DIR / name).is_file(), f"{trace.item}: missing test file {name}"
        # Every traced requirement must name at least one module that really exists.
        known = {p.stem for p in _PKG_DIR.glob("*.py")}
        known |= {p.stem for p in (_PKG_DIR.parent).glob("*.py")}
        named = {word.strip(".,;/()").split(".")[0] for word in trace.implementation.split()}
        assert named & known, f"{trace.item}: names no existing module ({trace.implementation})"


@windows_only
def test_traceability_levels_are_known_and_none_claims_distinct_accounts():
    from tide.document_pilot.ocr_worker.security_claims import EvidenceLevel
    allowed = {level.name for level in EvidenceLevel}
    for trace in ev.REQUIREMENT_TRACE:
        assert trace.evidence_level in allowed, trace.item
        assert trace.evidence_level != EvidenceLevel.REAL_DISTINCT_ACCOUNT.name, (
            f"{trace.item} claims distinct-account evidence that does not exist")


@windows_only
def test_evidence_module_adds_no_verdict_authority():
    """It must delegate the verdict, never re-implement it (no parallel authority)."""
    source = (_PKG_DIR / "acceptance_evidence.py").read_text(encoding="utf-8")
    assert "q.is_cross_account_qualified(checks)" in source
    assert "def is_cross_account_qualified" not in source
    assert "STATUS_PASS" not in source.replace("q.STATUS_PASS", "")


@windows_only
def test_evidence_module_executes_no_service_control_commands():
    """Structural, not textual: the module must not even import a process launcher.

    Checked over the parsed AST so prose in the docstring (which names ``sc.exe`` only to
    say it is never executed) cannot satisfy or break the assertion.
    """
    import ast
    tree = ast.parse((_PKG_DIR / "acceptance_evidence.py").read_text(encoding="utf-8"))
    imported: set[str] = set()
    called: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
        elif isinstance(node, ast.Attribute):
            called.add(node.attr)
    assert not ({"subprocess", "winreg", "ctypes"} & imported), imported
    # ``run`` is not listed: ``qualifier.run()`` is the §8 matrix driver. A process
    # launcher would have to be imported first, which the import assertion above forbids.
    for forbidden in ("system", "popen", "check_output", "CreateServiceW", "StartServiceW",
                      "scm_create_command"):
        assert forbidden not in called, f"evidence collection must not call {forbidden}"
