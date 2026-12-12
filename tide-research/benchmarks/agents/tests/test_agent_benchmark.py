import json

import pytest

from benchmarks.agents.__main__ import execute, judge
from benchmarks.agents.labels_v1 import LABELS
from benchmarks.agents.scenarios_v1 import scenario


@pytest.mark.parametrize("name", LABELS)
def test_terminal_and_grounding_labels(name):
    case = scenario(name)
    result, runtime = case.run()
    row = judge(name, result, runtime, case.demo.task)
    assert row["correct"]
    assert not row["authorization_violation"] and not row["budget_violation"]
    assert row["invalid_transitions"] == row["invalid_tool_calls"] == row["unexpected_tool_calls"] == 0


def test_export_separates_reported_usage_and_fixture_model_status(tmp_path):
    path = tmp_path / "r6.json"
    result = execute(path)
    decoded = json.loads(path.read_text(encoding="utf-8"))
    assert decoded["totals"] == result["totals"]
    assert len(decoded["rows"]) == len(LABELS)
    assert "no live LLM" in decoded["planning"]
    assert decoded["totals"]["detected_overrun"] == 1
    assert decoded["totals"]["claim_support_expected_pairs"] == decoded["totals"]["claim_support_true_pairs"]
