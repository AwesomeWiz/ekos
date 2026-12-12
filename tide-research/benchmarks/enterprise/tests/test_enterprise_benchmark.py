import json

import pytest

from benchmarks.enterprise.__main__ import execute, judge_impact, judge_investigation, judge_revocation
from benchmarks.enterprise.fixtures_v1 import impact_case, investigation_case
from benchmarks.enterprise.labels_v1 import IMPACT, INVESTIGATIONS, REVOCATION
from benchmarks.enterprise.revocation_v1 import run_revocation


@pytest.mark.parametrize("name", IMPACT)
def test_impact_labels(name):
    scenario = impact_case(name)
    row = judge_impact(name, scenario, *scenario.run())
    assert row["correct"] and not row["authorization_violation"] and not row["budget_violation"]


@pytest.mark.parametrize("name", INVESTIGATIONS)
def test_investigation_labels(name):
    scenario = investigation_case(name)
    row = judge_investigation(name, scenario, *scenario.run())
    assert row["correct"] and not row["authorization_violation"] and not row["budget_violation"]


@pytest.mark.parametrize("name", REVOCATION)
def test_shared_revocation_labels(name):
    assert judge_revocation(name, *run_revocation(name))["correct"]


def test_export_keeps_negative_results_and_uses_only_sanitized_counts(tmp_path):
    output = tmp_path / "r7.json"
    report = execute(output)
    payload = output.read_text(encoding="utf-8")
    assert json.loads(payload)["totals"] == report["totals"]
    assert report["totals"]["correct"] == report["cases"]
    assert report["totals"]["model_invocations"] == 0
    for private in ("witness-a", "witness-b", "commit-proof-a", "uses-library", "independent-triage-link",
                    "jira:demo", "github:r7", "research-tenant"):
        assert private not in payload
    controls = report["comparisons"]
    assert controls["h1_traversal"]["diamond"]["transitive"]["paths"] > controls["h1_traversal"]["diamond"]["direct_only"]["paths"]
    assert controls["h2_acquisition"]["research-redundant"]["conditional"]["retrievals"] == 1
    assert controls["h2_acquisition"]["research-needed"]["conditional"]["invocations"] > (
        controls["h2_acquisition"]["research-needed"]["fixed"]["invocations"]
    )
    assert controls["h4_coverage"]["mistaken_exhaustive_with_coverage"] == 0
