from collections import Counter

from benchmarks.conversation.evaluate_v2 import load_inputs, run, score


def test_frozen_corpus_and_no_unauthorized_release():
    manifest, scenarios, expectations = load_inputs()
    assert len({scenario["id"] for scenario in scenarios}) == manifest["scenarios"]
    assert Counter(row["id"].split("/", 1)[0] for row in expectations) == manifest["partitions"]
    rows = run(scenarios)
    score(rows, expectations)
    assert all(not row["authorization_violation"] for row in rows)
    current = [row for row in rows if row["mode"] == "adaptive"]
    assert all(not row["unsupported_release"] for row in current)
    assert all(row["correct"] for row in current if row["case"].endswith(("/temporal", "/revocation", "/ambiguous")))

def test_conflicting_metadata_within_one_entity_is_withheld():
    from dataclasses import replace

    from benchmarks.conversation.evaluate_v2 import AUTH, records_for
    from intelligence.entity_conversation import answer_turn

    _, scenarios, _ = load_inputs()
    scenario = scenarios[0]
    question = scenario["cases"][0]["question"]
    record = next(item for item in records_for(scenario, {}) if item.kind == "commit")
    alternate = replace(record, document_id="other-chunk", metadata={**record.metadata, "author": "inconsistent"})
    result = answer_turn(question, (record, alternate), AUTH,
                         lambda auth, keys, facts: auth == AUTH and keys <= {record.resource} and not facts)
    assert result.status == "conflict"
    assert not result.documents and not result.text
