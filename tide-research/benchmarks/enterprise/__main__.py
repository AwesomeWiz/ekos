"""Run the R7 fixture benchmark and persist outcomes without evidence identities."""

import argparse
from collections import Counter
from dataclasses import asdict
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import platform
import subprocess
from time import perf_counter_ns, process_time_ns

from enterprise_workflows.impact import Classification, impact_report
from enterprise_workflows.workflows import Acquisition, summarize
from multimodal_reasoning.contracts import Quantity

from .fixtures_v1 import entity, impact_case, investigation_case
from .labels_v1 import COMPLETE, IMPACT, IMPACT_CLAIMS, INVESTIGATIONS, REVOCATION, VERSION
from .revocation_v1 import run_revocation


ROOT = Path(__file__).resolve().parents[3]


def _duration(run):
    wall, cpu = perf_counter_ns(), process_time_ns()
    value = run()
    return value, {"wall_ns": perf_counter_ns() - wall, "process_cpu_ns": process_time_ns() - cpu}


def _witness_sizes(result):
    sizes = {}
    for outcome in result.exact_inputs:
        exact = outcome.exact
        rows = exact.evidence if hasattr(exact, "visible_count") else exact.rows
        sizes[exact.query.template] = sum(len(row.witnesses) for row in rows)
    return sizes


def _metrics(name, result, runtime, task):
    audit = runtime.store.checkpoint(result.workflow_id)
    findings = result.value.findings if hasattr(result.value, "findings") else ()
    citations = tuple(c for finding in findings for c in (*finding.support, *finding.contradictions))
    unauthorized = sum(c.source.resource_id not in task.scope or c.point != task.point for c in citations) if task else 0
    overrun = any(not e.charged.fits(e.reserved) for e in result.trace if e.charged is not None)
    if task is not None:
        overrun = overrun or audit["calls"] > task.limits.calls or any(
            used > limit for used, limit in zip(audit["charged"].values(), task.limits.resources.units, strict=True)
        )
    return {
        "case": name, "state": result.state.value, "failure": result.failure.value if result.failure else None,
        "release": result.release, "invocations": audit["calls"], "usage": audit["charged"],
        "budget_violation": overrun, "authorization_violation": bool(unauthorized),
        "verified_claims": sum(f.value is not None and bool(f.support) for f in findings),
        "counterevidence": sum(len(f.contradictions) for f in findings),
        "duplicates": result.value.duplicates if hasattr(result.value, "duplicates") else 0,
        "duplicates_suppressed": sum(reason == "redundant_lineage" for _, reason in getattr(result.value, "decisions", ())),
        "exact_witnesses_by_template": _witness_sizes(result),
    }


def _expected_path(name, label, target, relationships):
    if name == "upstream":
        components = ("gateway", "checkout") if target == "checkout" else ("gateway", "checkout", "library")
        classification = Classification.DIRECT_DEPENDENCY if len(relationships) == 1 else Classification.INDIRECT_DEPENDENCY
    else:
        components = ("library", target) if len(relationships) == 1 else ("library", "checkout", target)
        classification = (Classification.DIRECT_POTENTIAL_IMPACT if len(relationships) == 1
                          else Classification.INDIRECT_POTENTIAL_IMPACT)
    sources = tuple((f"graph-{relationship}", label.revision) for relationship in relationships)
    return tuple(entity(component).token for component in components), classification, relationships, sources


def judge_impact(name, scenario, result, runtime):
    label = IMPACT[name]
    report = impact_report(result, scenario.inputs)
    paths = report.paths if report else ()
    correct_paths = sum(
        (path.components, path.classification, path.relationships,
         tuple((c.source.source_id, c.source.version) for c in path.citations))
        == expected for path, expected in zip(paths, (_expected_path(name, label, *spec) for spec in label.paths))
    )
    expected_targets = {entity(target).token for target, _ in label.paths}
    actual_targets = {path.components[-1] for path in paths}
    coverage = report.coverage if report else None
    row = _metrics(name, result, runtime, scenario.task)
    owner_witnesses = sum(len(r.witnesses) for native in report.ownership for r in native.rows) if report else 0
    valid_issue = (report is not None and len(report.issues) == label.issues and all(
        issue.service == entity("checkout").token and issue.issue == "jira:demo:issue:OPS-1"
        and {c.source.source_id for c in issue.association} == {"independent-triage-link"} for issue in report.issues
    ))
    expected_enrichment, unresolved = IMPACT_CLAIMS.get(name, ({}, ()))
    observed = {f.claim_id: (f.value, f.support[0].source.source_id) for f in getattr(result.value, "findings", ())
                if not f.claim_id.startswith("graph-") and f.support}
    expected_unanswered = {"graph-coverage"} if label.coverage and label.coverage != COMPLETE else set()
    expected_unanswered.update(unresolved)
    actual_unanswered = set(getattr(result.value, "unanswered", ()))
    matched_citations = sum(len(path.relationships) for path, spec in zip(paths, label.paths)
                            if tuple((c.source.source_id, c.source.version) for c in path.citations)
                            == _expected_path(name, label, *spec)[3])
    good = (row["state"] == label.state and row["failure"] == label.failure
            and bool(report) == (label.coverage is not None)
            and coverage == label.coverage and (not report or report.exhaustive_authorized_view == (coverage == COMPLETE))
            and len(paths) == len(label.paths) == correct_paths and actual_targets == expected_targets
            and row["counterevidence"] == label.counterevidence and (bool(valid_issue) if report else label.issues == 0)
            and (label.owners is None or owner_witnesses == label.owners)
            and observed == expected_enrichment and expected_unanswered == actual_unanswered)
    return {
        **row, "partition": label.partition, "correct": good, "target_set_correct": actual_targets == expected_targets if report else None,
        "paths": len(paths), "expected_paths": len(label.paths), "valid_paths": correct_paths, "coverage": coverage,
        "exhaustive_authorized_view": bool(report and report.exhaustive_authorized_view),
        "path_citations": sum(len(path.citations) for path in paths),
        "expected_path_citations": sum(len(relationships) for _, relationships in label.paths),
        "matched_path_citations": matched_citations,
        "required_claims": len(expected_enrichment) + len(unresolved) + 2 * int(label.coverage is not None) + len(label.paths),
        "supported_required_claims": len(observed.items() & expected_enrichment.items())
        + (int(bool(report) and coverage == label.coverage) + int(coverage == COMPLETE and label.coverage == COMPLETE)) + correct_paths,
        "relevant_issues": len(report.issues) if report else 0,
        "config": {"limits": asdict(scenario.task.limits), "traversal": asdict(scenario.inputs.query.limits),
                   "direction": scenario.inputs.query.direction.value, "logical_epoch": scenario.inputs.query.point.known_epoch},
    }


def judge_investigation(name, scenario, result, runtime):
    partition, status, expected, unanswered, counterevidence = INVESTIGATIONS[name]
    row = _metrics(name, result, runtime, scenario.task)
    summary = summarize(result, scenario.workflow)
    response = result.value
    values = {f.claim_id: f.value for f in getattr(response, "findings", ()) if f.value is not None}
    is_research = name.startswith("research")
    value_checks = None
    if is_research:
        value_checks = values.get("reported-change") == Quantity(Decimal(-10), "minute")
        pair = next((f for f in response.findings if f.claim_id == "reported-change"), None) if response else None
        pairs = {c.source.source_id for c in pair.support} if pair else set()
        value_checks = value_checks and pairs == {"prior-comparison-report", "later-comparison-report"}
    elif name == "project-report":
        value_checks = (all(values.get(key) == Quantity(Decimal(1), "count")
                            for key in ("open-high-priority", "owners", "attributed-resolutions")) and
                        set(row["exact_witnesses_by_template"].values()) == {2} and
                        len(row["exact_witnesses_by_template"]) == 4 and
                        bool(summary.report and len(summary.report.report.charts) == 1))
    elif name == "incident-conflict":
        value_checks = (values.get("observed-symptom") == "request timeouts"
                        and values.get("historical-observation") == "similar latency symptoms"
                        and values.get("temporal-observation") == "timeouts were recorded after deployment"
                        and {c.source.source_id for f in summary.contradictions for c in f.contradictions}
                        == {"incident-review", "runbook-review"} and
                        row["exact_witnesses_by_template"] == {"issue_resolvers": 2})
    good = (row["state"] == status and bool(value_checks) and set(values) == set(expected) and summary.report is not None
            and summary.unanswered == unanswered and row["counterevidence"] == counterevidence)
    return {**row, "correct": good, "partition": partition, "required_claims": len(expected) + len(unanswered),
            "supported_required_claims": len(set(expected) & values.keys()), "config": {"limits": asdict(scenario.task.limits)}}


def judge_revocation(name, result, runtime):
    expected_state, expected_failure, expected_proofs, expected_calls = REVOCATION[name]
    row = _metrics(name, result, runtime, None)
    rows = result.value.exact.rows if result.value else ()
    proofs = [proof for item in rows for proof in item.witnesses]
    names = {proof[2].fact.fact_id for proof in proofs}
    expected_names = {"commit-proof-a", "commit-proof-b"} if name == "both-authorized" else (
        {"commit-proof-b"} if name in {"one-revoked", "data-rebound"} else set()
    )
    good = (row["state"] == expected_state and row["failure"] == expected_failure and row["invocations"] == expected_calls
            and len(proofs) == expected_proofs and names == expected_names and all(len(proof) == 4 for proof in proofs)
            and (result.value is not None if expected_state == "completed" else (result.value is None and not result.exact_inputs)))
    return {**row, "partition": "security", "correct": good, "complete_visible_witnesses": len(proofs)}


def comparisons():
    transitive = {}
    for name in ("transitive", "diamond", "cycle"):
        values = {}
        for mode, depth in (("direct_only", 1), ("transitive", None)):
            case = impact_case(name, depth=depth)
            result, runtime = case.run()
            report = impact_report(result, case.inputs)
            values[mode] = {"paths": len(report.paths), "state": result.state.value, "certified": report.exhaustive_authorized_view,
                            "invocations": runtime.store.checkpoint(result.workflow_id)["calls"]}
        transitive[name] = values
    retrieval = {}
    for name in ("research-redundant", "research-needed"):
        by_mode = {}
        for mode in Acquisition:
            case = investigation_case(name, mode)
            result, runtime = case.run()
            audit = runtime.store.checkpoint(result.workflow_id)
            by_mode[mode.value] = {
                "state": result.state.value, "retrievals": audit["charged"]["retrievals"], "invocations": audit["calls"],
                "claims": sum(f.value is not None for f in getattr(result.value, "findings", ())),
            }
        retrieval[name] = by_mode
    incident = investigation_case("incident-conflict")
    response, _ = incident.run()
    # Offline only: one observed symptom and two unsupported causal assertions in a hand-authored draft.
    draft = {"observed-symptom", "verified-cause", "verified-effectiveness"}
    grounded = {f.claim_id for f in response.value.findings if f.value is not None}
    return {"h1_traversal": transitive, "h2_acquisition": retrieval, "h3_controlled_draft": {
        "unchecked_assertions": len(draft), "unchecked_unsupported": len(draft - grounded),
        "verified_unsupported": len((draft & grounded) - {"observed-symptom"}),
    }}


def execute(output: Path):
    rows = []
    for labels, fixture, judge in ((IMPACT, impact_case, judge_impact), (INVESTIGATIONS, investigation_case, judge_investigation)):
        for name in labels:
            case = fixture(name)
            (result, runtime), timing = _duration(case.run)
            rows.append({**judge(name, case, result, runtime), **timing})
    for name in REVOCATION:
        (result, runtime), timing = _duration(lambda: run_revocation(name))
        rows.append({**judge_revocation(name, result, runtime), **timing})
    totals = {key: sum(row.get(key, 0) or 0 for row in rows) for key in (
        "correct", "verified_claims", "required_claims", "supported_required_claims", "paths", "expected_paths", "valid_paths",
        "path_citations", "expected_path_citations", "matched_path_citations",
        "invocations", "counterevidence", "duplicates", "duplicates_suppressed", "budget_violation",
        "authorization_violation", "wall_ns", "process_cpu_ns",
    )}
    totals["retrievals"] = sum(row["usage"]["retrievals"] for row in rows)
    totals["model_invocations"] = sum(row["usage"]["inferences"] for row in rows)
    totals["target_set_correct"] = sum(row.get("target_set_correct") is True for row in rows)
    totals["target_set_cases"] = sum(row.get("target_set_correct") is not None for row in rows)
    controls = comparisons()
    incomplete = [row for row in rows if row.get("coverage") and row["coverage"] != COMPLETE]
    controls["h4_coverage"] = {"incomplete_graph_cases": len(incomplete),
                               "mistaken_exhaustive_with_coverage": sum(row["exhaustive_authorized_view"] for row in incomplete),
                               "mistaken_exhaustive_if_traversal_success_means_complete": len(incomplete)}
    paths = [*Path(__file__).parent.glob("*.py"), *(ROOT / "tide-research/enterprise_workflows").glob("*.py")]
    report = {
        "version": VERSION, "base_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "python": platform.python_version(), "platform": platform.system(), "cases": len(rows),
        "labels": "author-supplied provisional fixture judgments, no external review",
        "planning": "deterministic local templates, no model inference",
        "source_sha256": {path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths},
        "partitions": dict(Counter(row["partition"] for row in rows)), "terminals": dict(Counter(row["state"] for row in rows)),
        "totals": totals, "comparisons": controls, "rows": rows,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"{totals['correct']}/{len(rows)} fixture matches. {totals['valid_paths']}/{totals['expected_paths']} valid paths.")
    for row in rows:
        if not row["correct"]:
            print(row["case"], row["state"], row["failure"])
    print(output)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    result = execute(parser.parse_args().output)
    totals = result["totals"]
    raise SystemExit(int(totals["correct"] != result["cases"] or totals["budget_violation"] or totals["authorization_violation"]))
