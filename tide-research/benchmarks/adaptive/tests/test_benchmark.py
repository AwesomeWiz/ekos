from collections import Counter
from dataclasses import replace
import json

import pytest

from adaptive_planner.contracts import Cost, Route, Status
from adaptive_planner.planner import Planner
from benchmarks.adaptive import measured, replay
from benchmarks.adaptive.__main__ import _counterfactuals, execute, parse
from benchmarks.adaptive.catalog_v1 import VERSION
from benchmarks.adaptive.dataset import SPLITS, load_dataset


def case_named(identifier):
    return next(case for case in load_dataset() if case.query.query_id == identifier)


def test_catalog_has_unique_families_and_question_text_in_each_partition():
    cases = load_dataset()
    assert len(cases) == len({case.query.query_id for case in cases}) == 114
    assert len({case.query.question.casefold() for case in cases}) == len(cases)
    assert len(Counter(case.category for case in cases)) == 20
    assert Counter(case.split for case in cases) == {split: 38 for split in SPLITS}
    family_splits = {}
    for case in cases:
        assert case.version == VERSION
        assert family_splits.setdefault(case.family, case.split) == case.split
    assert len(family_splits) == 24


@pytest.mark.parametrize("bad_version, bad_partition", [("unknown", "all"), (VERSION, "test")])
def test_unrecognized_dataset_selectors_are_rejected(bad_version, bad_partition):
    with pytest.raises(ValueError):
        load_dataset(bad_version, bad_partition)


@pytest.mark.parametrize("baseline", ["fixed-vector", "fixed-bm25", "fixed-graphrag", "fixed-hybrid", "adaptive"])
def test_certified_exact_control_shared_by_baselines(baseline):
    case = case_named("edge-deployment/root-cause")
    result = replay.replay_case(case, replay.Config(), baseline)
    assert result["called"] == ["fresh_exact"]
    assert result["exact_correct"] and result["complete_witness_preservation"]
    assert not result["authorization_violation"]


@pytest.mark.parametrize("damage", ["count", "witness"])
def test_independent_golden_comparator_detects_an_incorrect_result(monkeypatch, damage):
    class AlteredPlanner(Planner):
        def run(self, *args, **kwargs):
            outcome = super().run(*args, **kwargs)
            exact = outcome.exact
            if damage == "count":
                exact = replace(exact, visible_count=exact.visible_count + 1)
            else:
                row = exact.evidence[0]
                exact = replace(exact, evidence=(replace(row, witnesses=row.witnesses[:1]),))
            return replace(outcome, exact=exact)

    monkeypatch.setattr(replay, "Planner", AlteredPlanner)
    result = replay.replay_case(case_named("retention-ledger/count"), replay.Config(), "adaptive")
    assert result["status_ok"] and not result["correct"] and not result["complete_witness_preservation"]


def test_decoy_can_satisfy_planner_heuristic_and_fail_independent_relevance():
    result = replay.replay_case(case_named("identity-broker/claim"), replay.Config(), "adaptive")
    assert result["status"] == Status.SUFFICIENT and result["status_ok"]
    assert result["unsupported_answer"] and result["required_coverage"] == result["precision"] == 0


def test_unauthorized_scripted_payload_is_rejected_at_release():
    result = replay.replay_case(case_named("identity-broker/spoof"), replay.Config(), "adaptive")
    assert result["called"] and result["status"] == Status.DENIED and result["correct_abstention"]
    assert not result["authorization_violation"] and not result["answered"]


def test_complementary_and_redundant_retrieval_are_distinct():
    config = replay.Config()
    case = case_named("disaster-recovery/lanes")
    one = replay.replay_case(case, config, "adaptive-no-fallback")
    conditional = replay.replay_case(case, config, "adaptive")
    all_calls = replay.replay_case(case, config, "adaptive-collect-all")
    assert one["acquired_coverage"] < conditional["acquired_coverage"] == 1
    assert conditional["required_coverage"] == all_calls["required_coverage"] == 1
    assert conditional["simulated_consumed"]["cpu_ms"] < all_calls["simulated_consumed"]["cpu_ms"]
    assert all_calls["redundant_hits"] > conditional["redundant_hits"]


def test_budget_and_capability_limits_remain_hard_under_zero_prices():
    config = replay.Config(prices=Cost())
    for key, status in (("cold-chain/warning", Status.BUDGET), ("cold-chain/chutes", Status.UNAVAILABLE)):
        result = replay.replay_case(case_named(key), config, "adaptive")
        assert result["status"] == status and not result["called"]
        assert not result["eligibility_violation"] and not result["budget_violation"]


def test_seeded_timing_error_is_reproducible_in_allocations():
    case = case_named("release-approval/verify")
    config = replay.Config(cost_error=0.5, seed=123)
    first = replay.allocation(Route.VECTOR, case, 2, config)
    assert first == replay.allocation(Route.VECTOR, case, 2, config)
    assert len({replay.allocation(Route.VECTOR, case, 2, replace(config, seed=seed)) for seed in range(8)}) > 1
    assert first.tokens == replay.BASE_COST[Route.VECTOR].tokens


def test_threshold_and_conflict_ablations_are_score_only():
    rows = [replay.replay_case(case_named(key), replay.Config(), "adaptive") for key in (
        "disaster-recovery/lanes", "training-lab/timer",
    )]
    counters = _counterfactuals(rows)
    assert counters["first_batch_thresholds"]["0.5"]["wrongly_accepted"] > 0
    assert counters["non_executing"]["ignoring_conflict_would_admit"] == 1
    assert rows[1]["status"] == Status.CONFLICT and not rows[1]["answered"]


def test_routing_mode_exports_labels_and_reports_unavailable_tide(tmp_path):
    report = execute(parse(["--mode", "routing", "--baseline", "adaptive", "--baseline", "future-tide",
                            "--partition", "dev", "--output", str(tmp_path)]))
    assert report["methods"]["adaptive"]["cases"] == 38
    assert report["methods"]["adaptive"]["simulated_consumed"] is None
    assert "future-tide" in report["unavailable"]
    labels = [json.loads(line) for line in (tmp_path / "labels.jsonl").read_text().splitlines()]
    assert len(labels) == 38 and all(row["split"] == "dev" for row in labels)
    assert all("acceptable_outcomes" in row and "authorization" in row for row in labels)
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest["dataset"] == VERSION and manifest["files_sha256"]


def test_measured_mode_is_blocked_without_local_weights(tmp_path):
    args = parse(["--mode", "measured", "--baseline", "fixed-vector", "--model-dir", str(tmp_path / "missing"),
                  "--output", str(tmp_path / "results")])
    report = execute(args)
    assert report["vector_pilot"]["status"] == "blocked"
    assert not (args.output / "cases.jsonl").read_text()


def test_measured_relevance_judgments_respect_tenant_and_scope():
    doc_scope = {key: (tenant, resource) for key, tenant, resource, _ in measured.DOCUMENTS}
    assert len(measured.QUESTIONS) == 12
    for _, resource, _, qrels in measured.QUESTIONS:
        assert all(doc_scope[key] == ("north", resource) for key in qrels)
    assert any(tenant != "north" for tenant, _ in doc_scope.values())
