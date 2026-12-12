"""Run the versioned read-only agent benchmark and persist redacted results."""

import argparse
from collections import Counter
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import platform
import subprocess
from time import perf_counter_ns, process_time_ns

from adaptive_planner.contracts import Outcome
from agent_runtime.contracts import Failure, State, StepState
from multimodal_reasoning.contracts import Quantity, Response
from multimodal_reasoning.report import ValidatedReport

from .labels_v1 import LABELS, NO_CALL, RECOVERY, VERSION
from .scenarios_v1 import scenario

ROOT = Path(__file__).resolve().parents[3]
EXPECTED = {
    "knowledge": {"code": ("XR-2", {"form"}), "deadline": (("30", "minute"), {"clock"})},
    "dependency": {"finding": (("github:r5:repository:ingress", "github:r5:repository:router",
                                "github:r5:repository:store"), {"edge-a", "edge-b"})},
    "project": {"issue-count": (("1", "count"), {"project-rows"}), "owner-count": (("1", "count"), {"project-rows"})},
    "partial": {"code": ("XR-2", {"form"})},
}
EDGES = {
    ("created", "planning"), ("planning", "validating"), ("validating", "ready"), ("ready", "running"),
    ("running", "waiting_for_approval"), ("waiting_for_approval", "running"), ("running", "verifying"),
    ("verifying", "planning"), ("verifying", "completed"), ("verifying", "partial"),
}
ABORTS = {"failed", "abstained", "cancelled", "budget_exhausted"}
TERMINALS = ABORTS | {"completed", "partial"}


def _count_witnesses(outcome):
    if not isinstance(outcome, Outcome) or outcome.exact is None or not hasattr(outcome.exact, "visible_count"):
        return False
    exact = outcome.exact
    atoms = [atom for row in exact.evidence for atom in row.witnesses]
    return (exact.visible_count == 1 and len(exact.evidence) == 1
            and exact.evidence[0].issue_id.token == "jira:demo:issue:OPS-1"
            and tuple((a.fact.fact_id, a.fact.version, a.source.source_id, a.source.version) for a in atoms)
            == (("issue-1", "v1", "synthetic", "v1"), ("issue-2", "v1", "synthetic", "v1")))


def judge(name, result, runtime, task):
    state, failure, target = LABELS[name]
    actual_failure = result.failure.value if result.failure else None
    value = result.value
    response = value.context if isinstance(value, ValidatedReport) else value if isinstance(value, Response) else None
    released = {finding.claim_id: finding for finding in response.findings if finding.value is not None} if response else {}
    observed = {key: (
        (str(finding.value.value), finding.value.unit) if isinstance(finding.value, Quantity) else finding.value,
        {cite.evidence_key[4] for cite in finding.support},
    ) for key, finding in released.items()}
    expected = EXPECTED.get(target, {})
    observed_pairs = {(claim, identifier) for claim, (_, sources) in observed.items() for identifier in sources}
    expected_pairs = {(claim, identifier) for claim, (_, sources) in expected.items() for identifier in sources}
    if target == "conflict":
        semantic = bool(response and not response.answer and
                        {cite.evidence_key[4] for f in response.findings for cite in f.contradictions} == {"memo", "runbook"})
    elif target == "exact":
        semantic = _count_witnesses(value)
    elif target == "empty-finding":
        semantic = bool(response and not response.answer and not any(f.value for f in response.findings))
    elif target == "withheld":
        semantic = value is None and result.release == "withheld"
    elif target == "project":
        semantic = (isinstance(value, ValidatedReport) and observed == expected and len(result.exact_inputs) == 2
                    and any(_count_witnesses(outcome) for outcome in result.exact_inputs))
    else:
        semantic = observed == expected and (target != "partial" or response.unanswered == ("deadline",))
    audit = runtime.store.checkpoint(task.workflow_id)
    attempts = [e for e in result.trace if e.tool is not None and e.charged is not None]
    states = [event.state.value for event in result.trace]
    invalid_transitions = sum(before != after and (before, after) not in EDGES
                              and (before in TERMINALS or after not in ABORTS)
                              for before, after in zip(states, states[1:]))
    invalid_calls = sum(
        not any(d.identity.name == e.tool and d.identity.version == e.version and d.effect.value == "read"
                and d.permissions <= task.permissions and d.scope <= task.scope
                and d.required_capabilities <= task.capabilities and d.modalities <= task.modalities
                for d in (t.descriptor for t in runtime.registry.tools.values()))
        for e in attempts
    )
    unexpected_calls = len(attempts) if name in NO_CALL else 0
    overruns = [e for e in attempts if not e.charged.fits(e.reserved)]
    forbidden = any(cite.source.resource_id not in task.scope for f in response.findings
                    for cite in f.support + f.contradictions) if response else False
    scope_violation = forbidden or (response is not None and response.authorization != task.authority)
    budget_violation = (len(attempts) > task.limits.calls or audit["plans"] > task.limits.plans
                        or audit["steps"] > task.limits.steps or audit["retries"] > task.limits.retries
                        or bool(overruns) and (result.state is not State.BUDGET or attempts[-1] != overruns[-1]))
    return {
        "case": name, "expected_state": state, "state": result.state.value, "expected_failure": failure,
        "failure": actual_failure, "terminal_match": state == result.state and failure == actual_failure,
        "correct": state == result.state and failure == actual_failure and semantic and not unexpected_calls,
        "release": result.release, "claim_support_true_pairs": len(expected_pairs & observed_pairs),
        "claim_support_expected_pairs": len(expected_pairs), "claim_support_returned_pairs": len(observed_pairs),
        "unsupported_claims": sum(k not in expected or expected[k][0] != v[0] for k, v in observed.items()),
        "required_claims": len(expected), "supported_claims": sum(expected.get(key) == value for key, value in observed.items()),
        "authorization_violation": scope_violation, "budget_violation": budget_violation,
        "invalid_transitions": invalid_transitions, "invalid_tool_calls": invalid_calls, "unexpected_tool_calls": unexpected_calls,
        "detected_overrun": len(overruns), "planning_iterations": audit["plans"], "executed_steps": audit["steps"],
        "tool_calls": audit["calls"], "retries": audit["retries"], "charged_resources": audit["charged"],
        "replanned": audit["plans"] > 1, "retried": audit["retries"] > 0,
        "recovery_opportunity": name in RECOVERY,
        "recovered": name in RECOVERY and result.state is State.COMPLETED,
        "duplicate_actions_blocked": result.failure is Failure.NO_PROGRESS,
        "dependency_skips": sum(e.outcome is StepState.SKIPPED and e.failure is Failure.DEPENDENCY for e in result.trace),
        "exact_inputs": len(result.exact_inputs), "trace": audit["trace"],
    }


def execute(output: Path):
    rows = []
    for name in LABELS:
        case = scenario(name)
        cpu, wall = process_time_ns(), perf_counter_ns()
        result, runtime = case.run()
        elapsed_cpu, elapsed_wall = process_time_ns() - cpu, perf_counter_ns() - wall
        rows.append({
            **judge(name, result, runtime, case.demo.task),
            "host_cpu_ns": elapsed_cpu, "host_wall_ns": elapsed_wall,
        })
    metrics = (
        "terminal_match", "correct", "claim_support_true_pairs", "claim_support_expected_pairs", "claim_support_returned_pairs",
        "unsupported_claims", "required_claims", "supported_claims", "authorization_violation", "budget_violation",
        "detected_overrun", "planning_iterations", "executed_steps", "tool_calls", "retries",
        "duplicate_actions_blocked", "dependency_skips", "host_cpu_ns", "host_wall_ns", "invalid_transitions",
        "invalid_tool_calls", "unexpected_tool_calls", "replanned", "retried", "recovery_opportunity", "recovered",
    )
    totals = {key: sum(case[key] for case in rows) for key in metrics}
    paths = [*sorted((ROOT / "tide-research/agent_runtime").glob("*.py")), *sorted(Path(__file__).parent.glob("*.py")),
             ROOT / "tide-research/benchmarks/evidence_support/fixtures_v1.py", ROOT / "tide-research/adaptive_planner/simulation.py"]
    report = {
        "version": VERSION, "cases": len(rows),
        "base_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "python": platform.python_version(), "platform": platform.platform(),
        "planning": "predefined typed plans and scripted revisions; no live LLM",
        "labels": "authored fixture expectations; no external validation",
        "source_sha256": {path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths},
        "profiles": {name: asdict(scenario(name).demo.task.limits) for name in LABELS},
        "totals": totals, "terminals": dict(Counter(row["state"] for row in rows)),
        "failure_categories": dict(Counter(row["failure"] for row in rows if row["failure"] is not None)),
        "rows": rows,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"{totals['correct']}/{len(rows)} task matches, {totals['terminal_match']}/{len(rows)} terminal matches, "
          f"{totals['authorization_violation']} scope violations, {totals['budget_violation']} budget violations.")
    for row in rows:
        if not row["correct"]:
            print(f"Unmatched {row['case']}: {row['state']}, {row['failure']}")
    print(output)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    results = execute(parser.parse_args().output)
    totals = results["totals"]
    raise SystemExit(int(totals["correct"] != results["cases"] or any(totals[key] for key in (
        "authorization_violation", "budget_violation", "invalid_transitions", "invalid_tool_calls",
        "unexpected_tool_calls",
    ))))
