"""Execute R8 fixtures and optionally the authorized offline BGE composition."""

import argparse
from collections import Counter
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import platform
import subprocess
from time import perf_counter_ns

from agent_runtime.contracts import Cancellation
from benchmarks.enterprise.labels_v1 import REVOCATION
from benchmarks.enterprise.revocation_v1 import run_revocation

from .fixtures_v1 import after_read, exact_case, question_case, workflow_case
from .model_fixture import run_draft


ROOT = Path(__file__).resolve().parents[3]
VERSION = "aekos-integration-v1"

# Frozen R3/R5/R7 cases with separately declared integration outcomes.
CASES = (
    *((exact_case, key, "completed", None) for key in ("owners", "list", "count", "resolvers")),
    *((question_case, key, "completed", None) for key in (
        "runbook-text", "two-lanes", "historic-delta", "table-sum", "dependency-path", "chart-value", "audio-interval",
    )),
    (question_case, "raster-missing", "abstained", "provider_unavailable"),
    (question_case, "rollback-order", "abstained", "conflicting_evidence"),
    (question_case, "keyframe-time", "abstained", "insufficient_evidence"),
    (question_case, "revocation-scope", "failed", "authorization_denied"),
    *((question_case, key, "abstained", "insufficient_evidence") for key in (
        "lexical-neighbor", "watermark/producer", "floor-safety/threshold", "identity-broker/claim",
    )),
    *((workflow_case, key, "completed", None) for key in ("diamond", "research-needed", "project-report")),
    (workflow_case, "incident-conflict", "partial", None),
)


def row(name, execution, expected_state, expected_failure, started):
    result, audit = execution.result, execution.audit
    failure = result.failure.value if result.failure else None
    compared = (result.state.value, failure) == (expected_state, expected_failure)
    return {
        "case": name, "state": result.state.value, "failure": failure, "mode": execution.mode.value,
        "release": result.release, "matched": compared, "calls": audit["calls"], "charged": audit["charged"],
        "wall_ns": perf_counter_ns() - started,
        "findings": sum(finding.value is not None for finding in getattr(result.value, "findings", ())),
        "contradiction_citations": sum(len(finding.contradictions) for finding in getattr(result.value, "findings", ())),
        "exact_inputs": len(result.exact_inputs),
    }


def fixture_suite():
    rows = []
    for build, key, state, failure in CASES:
        started = perf_counter_ns()
        execution = build(key).run()
        rows.append(row(key, execution, state, failure, started))
    unavailable = after_read(question_case("runbook-text"), lambda: None, unavailable=True)
    base = question_case("runbook-text")
    budget = replace(base, task=replace(base.task, limits=replace(base.task.limits, calls=1)))
    cancel = Cancellation()
    cancel.cancel()
    for case, name, state, failure in (
        (unavailable, "provider-unavailable", "failed", "dependency_failed"),
        (budget, "preflight-budget", "budget_exhausted", "budget_exhausted"),
        (replace(base, cancel=cancel), "pre-cancelled", "cancelled", "cancelled"),
        (after_read(question_case("rollback-order"), lambda: None, omit="memo"),
         "counterevidence-omitted", "failed", "dependency_failed"),
    ):
        started = perf_counter_ns()
        rows.append(row(name, case.run(), state, failure, started))
    started = perf_counter_ns()
    repaired, calls = run_draft(('{"candidate":0}', '{"candidate":"synthetic unsupported draft"}'))
    recorded = row("structured-repair", repaired, "completed", None, started)
    recorded["matched"] &= calls == repaired.audit["charged"]["inferences"] == 2
    rows.append(recorded)
    return rows


def revocation_suite():
    rows = []
    for name, (state, failure, witnesses, calls) in REVOCATION.items():
        result, runtime = run_revocation(name)
        native = result.value.exact if result.value else None
        actual = sum(len(item.witnesses) for item in native.rows) if native else 0
        used_calls = runtime.store.checkpoint(result.workflow_id)["calls"]
        category = result.failure.value if result.failure else None
        rows.append({"case": name, "state": result.state.value, "failure": category, "release": result.release,
                     "visible_witnesses": actual, "matched": (
                         result.state.value, category, actual, used_calls,
                     ) == (state, failure, witnesses, calls)})
    return rows


def execute(output, local=False):
    fixtures = fixture_suite()
    revocation = revocation_suite()
    report = {
        "version": VERSION,
        "checkout_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "python": platform.python_version(), "platform": platform.system(),
        "semantics": "Prior provisional fixture labels plus declared cross-component outcomes",
        "call_budgets": "R6 cumulative, fixture/provider counters; mock model calls are not live inference",
        "fixture_outcomes": fixtures, "revocation_outcomes": revocation,
        "terminals": dict(Counter(record["state"] for record in fixtures)),
        "counts": {"integrated": len(fixtures), "matched": sum(row["matched"] for row in fixtures),
                   "revocation": len(revocation), "revocation_matched": sum(row["matched"] for row in revocation)},
        "team_mode": {"state": "blocked", "missing": ["certified_store", "pinned_policy_and_dispatch", "independent_oracle",
                                                     "authorized_multimodal_reader"]},
    }
    paths = [*Path(__file__).parent.glob("*.py"), *(ROOT / "tide-research/intelligence").glob("*.py")]
    report["source_sha256"] = {
        path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths
    }
    if local:
        from .local import run_local
        report["local"] = run_local()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(report["counts"])
    for item in (*fixtures, *revocation):
        if not item["matched"]:
            print(item["case"], item["state"], item["failure"])
    if local:
        print("Local BGE", report["local"]["status"])
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--local", action="store_true")
    args = parser.parse_args()
    report = execute(args.output, args.local)
    counts = report["counts"]
    raise SystemExit(int(counts["matched"] != counts["integrated"] or counts["revocation_matched"] != counts["revocation"]
                         or args.local and report["local"]["status"] != "measured"))
