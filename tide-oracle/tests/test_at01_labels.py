"""Opt-in: oracle results versus the frozen AT01 *hand labels* (not B0 output).

Requires both environment variables:
  TIDE_RESEARCH_FIXTURES  the four frozen fixture files (hash-checked in test_schema.py)
  TIDE_AT01_PACKETS       the exported AT01 stdin document (94 packets)

Labels are read from the fixtures' `expected` fields and keyed with the AT01 checkpoint id
convention `<corpus>/<case>/<template>`. They are compared, never modified.
"""

import json
import os
from pathlib import Path

import pytest

from tide_oracle.compare import compare_documents
from tide_oracle.evaluate import evaluate_packets
from tide_oracle.schema import parse_packets

pytestmark = pytest.mark.skipif(
    not (os.environ.get("TIDE_RESEARCH_FIXTURES") and os.environ.get("TIDE_AT01_PACKETS")),
    reason="set TIDE_RESEARCH_FIXTURES and TIDE_AT01_PACKETS",
)


def _labels() -> dict[str, dict]:
    directory = Path(os.environ["TIDE_RESEARCH_FIXTURES"])
    load = lambda name: json.loads((directory / name).read_text(encoding="utf-8"))
    corpora = {"ownership": load("ownership-v1.json"), "membership": load("issues-list-count-proposed-v1.json"),
               "resolvers": load("issues-resolvers-proposed-v1.json"), **load("at01-replay-v1.json")["corpora"]}
    labels = {}
    for name, fixture in corpora.items():
        single = "query" in fixture
        templates = [fixture["query"]["template"]] if single else list(fixture["queries"])
        for case in fixture["cases"]:
            for template in case.get("templates", templates):
                labels[f"{name}/{case['id']}/{template}"] = case["expected"] if single else case["expected"][template]
    return labels


def test_oracle_matches_all_94_hand_labels():
    labels = _labels()
    packets = parse_packets(json.loads(Path(os.environ["TIDE_AT01_PACKETS"]).read_text(encoding="utf-8")))
    ours = {key: judgment.wire()["result"] for key, judgment in evaluate_packets(packets).items()}
    assert len(labels) == len(ours) == 94
    mismatches = compare_documents(ours, labels)
    assert mismatches == [], "\n".join(f"{d.checkpoint_id} {d.path}: ours={d.ours!r} label={d.theirs!r}"
                                       for d in mismatches[:10])
