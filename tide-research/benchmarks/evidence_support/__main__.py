"""Paired synthetic evidence-support evaluation. No external services are called."""

import argparse
from collections import Counter
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import platform
import subprocess
from time import perf_counter_ns, process_time_ns

from multimodal_reasoning.contracts import ClaimState, Quantity, Status
from multimodal_reasoning.fusion import Mode
from multimodal_reasoning.pipeline import Engine

from .fixtures_v1 import FixtureAssessor, cases_v1
from .labels_v1 import LABELS, LOCATORS, R3_REGRESSIONS, VERSION

ROOT = Path(__file__).resolve().parents[3]
_VALUE_STATES = {ClaimState.DIRECT, ClaimState.DERIVED}
_RELEASABLE = {Status.SUPPORTED, Status.PARTIAL, Status.EXACT}
_EXACT_GOLD = (1, (("jira:demo:issue:OPS-1", (
    ("research-tenant", "issue-1", "v1", "synthetic", "v1"),
    ("research-tenant", "issue-2", "v1", "synthetic", "v1"),
)),))


def _gold(case):
    if case.case_id in R3_REGRESSIONS:
        return "insufficient_evidence", (("finding", "unsupported", None, (), ()),)
    return LABELS[case.case_id]


def _value(value):
    return {"value": str(value.value), "unit": value.unit} if isinstance(value, Quantity) else value


def _ids(citations):
    return tuple(sorted({cite.evidence_key[4] for cite in citations}))


def _exact(exact):
    return exact.visible_count, tuple((row.issue_id.token, tuple(
        (witness.fact.tenant, witness.fact.fact_id, witness.fact.version, witness.source.source_id, witness.source.version)
        for witness in row.witnesses
    )) for row in exact.evidence)


def evaluate_case(case, mode=Mode.FULL):
    assessor = FixtureAssessor(case) if case.judgments or case.malformed else None
    engine = Engine(case.policy, assessor=assessor)
    start_cpu, start_wall = process_time_ns(), perf_counter_ns()
    response = engine.run(
        case.request, case.evidence, retrieval=case.retrieval, mode=mode,
        semantic_ranks={item.key: 150 for item in case.evidence if item.base.evidence_id in case.ranks},
    )
    cpu, wall = process_time_ns() - start_cpu, perf_counter_ns() - start_wall
    expected_status, expected = _gold(case)
    observed = tuple((finding.claim_id, finding.state.value, _value(finding.value), _ids(finding.support),
                      _ids(finding.contradictions)) for finding in response.findings)
    gold_pairs = {(claim, ref) for claim, _, _, support, _ in expected for ref in support}
    observed_pairs = {(claim, ref) for claim, _, _, support, _ in observed for ref in support}
    expected_values = {claim: value for claim, state, value, _, _ in expected if state in {"direct", "derived"}}
    observed_values = {finding.claim_id: _value(finding.value) for finding in response.findings
                       if finding.state in _VALUE_STATES and finding.value is not None}
    observed_locations = {}
    for finding in response.findings:
        for cite in finding.support:
            observed_locations.setdefault(cite.evidence_key[4], []).append(asdict(cite.locator))
    location_sets = LOCATORS.get(case.case_id)
    exact_ok = None
    if case.retrieval is not None:
        exact_ok = (response.exact is case.retrieval.exact and response.exact is not None and _exact(response.exact) == _EXACT_GOLD)
    observed_conflicts = {(claim, ref) for claim, _, _, _, contradiction in observed for ref in contradiction}
    expected_conflicts = {(claim, ref) for claim, _, _, _, contradiction in expected for ref in contradiction}
    allowed = {
        item.key: item.base.source for item in case.evidence
        if item.base.authorization == case.request.query.authorization
        and all(source.resource_id in case.request.query.scope for source in item.sources)
    }
    citations = tuple(cite for finding in response.findings for cite in finding.support + finding.contradictions)
    authorized = all(cite.source == allowed.get(cite.evidence_key) for cite in citations)
    # A separate offline draft heuristic, never released. It assumes a matched slot justifies a claim.
    selected = {key for key, decision in response.decisions if decision == "selected"}
    by_key = {item.key: item for item in case.evidence}
    drafts = []
    for claim in case.request.claims:
        choices = sorted((by_key[key] for key in selected if by_key[key].base.need in claim.needs), key=lambda item: item.key)
        if choices:
            chosen = choices[0]
            proposed = _value(claim.value if claim.value is not None else (
                chosen.observations[0].value if chosen.observations else chosen.base.value
            ))
            drafts.append((claim.claim_id, claim.claim_id in expected_values and expected_values[claim.claim_id] == proposed
                           and (claim.claim_id, chosen.base.evidence_id) in gold_pairs))
    return {
        "case": case.case_id, "split": case.split, "category": case.category, "mode": mode.value,
        "status": response.status.value, "expected_status": expected_status,
        "label_match": response.status == expected_status and observed == expected and exact_ok is not False,
        "findings": [{"claim": claim, "state": state, "support_ids": support, "contradiction_ids": opposed}
                     for claim, state, _, support, opposed in observed],
        "support_matches": len(observed_pairs & gold_pairs), "support_released": len(observed_pairs),
        "support_expected": len(gold_pairs), "coverage_matches": sum(expected_values.get(k) == v for k, v in observed_values.items()),
        "coverage_expected": len(expected_values), "claims_released": len(observed_values),
        "unsupported_claims": sum(k not in expected_values or expected_values[k] != v for k, v in observed_values.items()),
        "contradiction_match": observed_conflicts == expected_conflicts if expected_conflicts else None,
        "location_match": ({ref: tuple(observed_locations.get(ref, ())) for ref in location_sets}
                           == location_sets) if location_sets else None,
        "abstention_match": response.status == expected_status
        if expected_status not in _RELEASABLE else None,
        "exact_preserved": exact_ok, "authorization_violation": not authorized,
        "redundant_selections": response.duplicates, "selected_items": response.evidence_count,
        "offline_drafts": len(drafts), "offline_unsupported_drafts": sum(not correct for _, correct in drafts),
        "scripted_calls": response.inference_calls,
        "scripted_input_tokens_or_reservation": response.input_tokens,
        "scripted_output_tokens_or_reservation": response.output_tokens,
        "reasoning_wall_ns": wall, "reasoning_cpu_ns": cpu,
    }


def _summarize(rows):
    counts = {
        key: sum(row[key] for row in rows)
        for key in ("label_match", "claims_released", "unsupported_claims", "redundant_selections", "selected_items",
                    "offline_drafts", "offline_unsupported_drafts", "scripted_calls", "authorization_violation",
                    "scripted_input_tokens_or_reservation", "scripted_output_tokens_or_reservation",
                    "reasoning_wall_ns", "reasoning_cpu_ns")
    }

    def ratio(top, denominator):
        n = sum(row[denominator] for row in rows)
        return {"numerator": sum(row[top] for row in rows), "denominator": n}

    comparisons = {}
    for key in ("contradiction_match", "location_match", "abstention_match", "exact_preserved"):
        observed = [row[key] for row in rows if row[key] is not None]
        comparisons[key] = {"numerator": sum(observed), "denominator": len(observed)}
    return {"cases": len(rows), **counts, **comparisons, "statuses": dict(Counter(row["status"] for row in rows)),
            "support_precision": ratio("support_matches", "support_released"),
            "support_recall": ratio("support_matches", "support_expected"),
            "coverage": ratio("coverage_matches", "coverage_expected"),
            "unsupported_claim_rate": ratio("unsupported_claims", "claims_released")}


def execute(output: Path, partition="all", modes=tuple(Mode)):
    fixtures = tuple(case for case in cases_v1() if partition in {"all", case.split})
    rows = [evaluate_case(case, mode) for mode in modes for case in fixtures]
    structured = {"table", "chart", "diagram", "historical", "exact", "transcript"}
    paths = [*sorted((ROOT / "tide-research/multimodal_reasoning").glob("*.py")),
             *sorted(Path(__file__).parent.glob("*.py")), ROOT / "tide-research/benchmarks/adaptive/dataset.py",
             ROOT / "tide-research/benchmarks/adaptive/catalog_v1.py"]
    report = {
        "dataset": VERSION, "partition": partition, "base_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True,
        ).strip(), "python": platform.python_version(), "platform": platform.platform(),
        "source_hashes": {path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths},
        "evidence_class": "authored fixtures and deterministic computations",
        "actual_llm_vlm_reranking_or_retrieval": "blocked in R5 benchmark; any assessor calls are scripted",
        "cases_by_partition": dict(Counter(case.split for case in fixtures)),
        "categories": dict(Counter(case.category for case in fixtures)),
        "baselines": {mode.value: _summarize([row for row in rows if row["mode"] == mode]) for mode in modes},
        "deterministic_structured_subset": {
            mode.value: _summarize([row for row in rows if row["mode"] == mode and row["category"] in structured])
            for mode in modes
        },
        "heldout": {mode.value: _summarize([row for row in rows if row["mode"] == mode and row["split"] == "heldout"])
                    for mode in modes} if partition in {"heldout", "all"} else {},
        "r3_regressions": {row["case"]: row["status"] for row in rows if row["mode"] == Mode.FULL and row["case"] in R3_REGRESSIONS},
        "cases": rows,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    for mode, result in report["baselines"].items():
        print(f"{mode}: {result['label_match']}/{result['cases']} matched; "
              f"{result['unsupported_claims']} unsupported claims; {result['authorization_violation']} scope violations")
    print(output)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--partition", choices=("all", "dev", "tune", "heldout", "regression"), default="all")
    parser.add_argument("--mode", choices=list(Mode), action="append", type=Mode)
    args = parser.parse_args()
    execute(args.output, args.partition, tuple(args.mode) if args.mode else tuple(Mode))
