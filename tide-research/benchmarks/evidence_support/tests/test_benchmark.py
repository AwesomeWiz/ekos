import json

import pytest

from benchmarks.evidence_support.__main__ import evaluate_case, execute
from benchmarks.evidence_support.fixtures_v1 import cases_v1
from benchmarks.evidence_support.labels_v1 import LABELS, R3_REGRESSIONS
from multimodal_reasoning.fusion import Mode


def test_fixture_ids_and_regression_partition_are_frozen_and_unique():
    cases = cases_v1()
    assert len(cases) == len({case.case_id for case in cases}) == 30
    assert {case.case_id for case in cases if case.split == "regression"} == set(R3_REGRESSIONS)
    assert {case.case_id for case in cases if case.split != "regression"} == set(LABELS)


@pytest.mark.parametrize("case", cases_v1(), ids=lambda case: case.case_id)
def test_paired_full_fusion_matches_authored_labels(case):
    observed = evaluate_case(case)
    assert observed["label_match"]
    assert not observed["authorization_violation"]
    assert observed["location_match"] is not False
    if case.split == "regression":
        assert observed["status"] == "insufficient_evidence"
        assert not observed["claims_released"]


def test_exports_keep_scripted_inference_separate_from_measured_runtime(tmp_path):
    path = tmp_path / "result.json"
    expected = execute(path, "heldout", (Mode.FULL, Mode.RELEVANCE))
    loaded = json.loads(path.read_text())
    assert loaded["cases_by_partition"] == {"heldout": 15}
    assert len(loaded["cases"]) == len(expected["cases"]) == 30
    assert "blocked" in loaded["actual_llm_vlm_reranking_or_retrieval"]
    assert loaded["baselines"]["full"]["scripted_calls"] == 3
    assert loaded["heldout"]["full"]["label_match"] == 15
    assert loaded["heldout"]["relevance"]["label_match"] == 14
    assert all(row["reasoning_wall_ns"] >= 0 for row in loaded["cases"])
