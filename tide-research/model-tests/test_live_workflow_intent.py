"""Opt-in actual local model selects a predefined read-only R8 research workflow."""

import json
import os
from pathlib import Path

import pytest

from benchmarks.integration.fixtures_v1 import workflow_case
from enterprise_workflows.registry import Workflow, WorkflowId
from intelligence.live_text import PlanOption, PlanStatus, select_plan
from model_runtime.contracts import Budget, Control
from model_runtime.live_local import QualifiedLocalText, measured_profile


@pytest.mark.skipif(not os.getenv("AEKOS_LIVE_MODEL_PROFILE"), reason="explicit isolated qualified model required")
def test_model_selects_read_only_research_workflow():
    profile = measured_profile(json.loads(Path(os.environ["AEKOS_LIVE_MODEL_PROFILE"]).read_text(encoding="utf-8")))
    case = workflow_case("research-needed")
    assert not case.inputs.inputs.exact_reads
    options = (PlanOption("research", ("Review two migration comparison reports",), case.inputs.identity),
               PlanOption("incident", ("Investigate reported incident",), WorkflowId(Workflow.INCIDENT)))
    with QualifiedLocalText(profile, os.environ["AEKOS_LIVE_MODEL_URL"], offline_attested=True) as provider:
        selection = select_plan("Review two migration comparison reports", options, provider,
                                Control(Budget(input_tokens=1500, output_tokens=32, timeout_ms=30000, idle_ms=15000)),
                                admitted=lambda: True)
        assert selection.status is PlanStatus.ACCEPTED and selection.target == case.inputs.identity
    outcome = case.run()
    assert outcome.result.value is not None
    assert outcome.result.state.value == "completed"
