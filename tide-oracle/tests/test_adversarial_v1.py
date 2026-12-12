"""Adversarial suite v1: seeded random packets checked against semantic properties.

Suite identity: ``tide-oracle-adversarial-v1``. Generation is fully determined by
the seeds below. Properties are stated from the template semantics; no expected
output is taken from B0. A property failure is a finding to report, never a
reason to edit frozen AT01 data.
"""

import copy
import json
import random

import pytest

from builders import (AUTHOR_1, AUTHOR_2, COMMIT_A, COMMIT_B, SCOPE, anchor, author, commit, issue, link, owner, run,
                      scenario)
from tide_oracle.canonical import canonical_json

SUITE = "tide-oracle-adversarial-v1"
SEEDS = range(1, 151)
TEMPLATES = ("service_owners", "open_high_priority", "count_open_high_priority", "issue_resolvers")
DAYS = ["2026-01-01T00:00:00Z", "2026-01-05T00:00:00Z", "2026-01-10T00:00:00Z", "2026-01-15T00:00:00Z"]


def _interval(rng):
    start = rng.randrange(len(DAYS) - 1)
    end = rng.choice([None, *range(start + 1, len(DAYS))])
    tx_from = rng.randrange(1, 6)
    tx_to = rng.choice([None, None, tx_from + rng.randrange(1, 3)])
    return {"valid_from": DAYS[start], "valid_to": None if end is None else DAYS[end],
            "tx_from": tx_from, "tx_to": tx_to, "time_basis": rng.choice(["effective"] * 9 + ["observed"])}


def _records(rng, template):
    records = []
    for n in range(rng.randrange(0, 7)):
        version = str(rng.randrange(1, 3))
        common = dict(version=version, **_interval(rng))
        if template == "service_owners":
            records.append(owner(f"o{n}", rng.choice(["user:alice", "user:bob"]),
                                 service=rng.choice(["svc:payments", "svc:payments", "svc:search"]), **common))
        elif template == "issue_resolvers":
            kind = rng.randrange(4)
            if kind == 0:
                records.append(anchor(f"root{n}", **common))
            elif kind == 1:
                records.append(link(f"link{n}", rng.choice([COMMIT_A, COMMIT_B]), **common))
            elif kind == 2:
                records.append(commit(f"commit{n}", rng.choice([COMMIT_A, COMMIT_B]),
                                      rng.choice([AUTHOR_1, AUTHOR_2, AUTHOR_1, None]), **common))
            else:
                records.append(author(f"author{n}", rng.choice([AUTHOR_1, AUTHOR_2]), **common))
        else:
            records.append(issue(
                f"i{n}", issue=f"jira:demo:issue:{rng.randrange(1, 4)}",
                project=rng.choice([SCOPE, SCOPE, "jira:demo:project:200", None]),
                status=rng.choice([("1", "OPEN"), ("9", "CLOSED"), None]),
                priority=rng.choice([("100", "HIGH"), ("150", "CRITICAL"), ("300", "LOW"), ("777", "HIGH"), None]),
                revision=rng.choice(["rev@1", "rev@1", "rev@1", "rev@0"]), **common))
    return records


def _packet(seed, template):
    rng = random.Random(f"{SUITE}:{seed}:{template}")
    records = _records(rng, template)
    resources = sorted({r["resource_id"] for r in records} | {r["source"]["resource_id"] for r in records})
    denies = [res for res in resources if rng.random() < 0.15]
    return scenario(template, records, grants=resources, denies=denies, known_epoch=rng.randrange(1, 7),
                    valid_at=rng.choice(DAYS), complete=rng.random() > 0.1), rng


def _witness_set(wire):
    rows = wire["result"].get("rows", wire["result"].get("evidence", []))
    return {canonical_json([{k: v for k, v in row.items() if k != "witnesses"}, w]) for row in rows for w in row["witnesses"]}


@pytest.mark.parametrize("seed", SEEDS)
def test_count_equals_list_cardinality_with_identical_evidence(seed):
    listed_packet, _ = _packet(seed, "open_high_priority")
    counted_packet = copy.deepcopy(listed_packet)
    counted_packet["query"]["template"] = "count_open_high_priority"
    listed, counted = run(listed_packet), run(counted_packet)
    assert listed["context"] == counted["context"]
    if listed["result"]["status"] != "exact":
        assert counted["result"] == listed["result"]
    else:
        assert counted["result"]["visible_count"] == len(listed["result"]["rows"])
        assert counted["result"]["evidence"] == listed["result"]["rows"]


@pytest.mark.parametrize("template", TEMPLATES)
@pytest.mark.parametrize("seed", SEEDS)
def test_permuting_facts_never_changes_the_answer(seed, template):
    packet, rng = _packet(seed, template)
    reference = canonical_json(run(packet))
    for _ in range(3):
        shuffled = copy.deepcopy(packet)
        rng.shuffle(shuffled["facts"])
        assert canonical_json(run(shuffled)) == reference


@pytest.mark.parametrize("template", TEMPLATES)
@pytest.mark.parametrize("seed", SEEDS)
def test_another_tenants_facts_never_change_the_answer(seed, template):
    packet, _ = _packet(seed, template)
    foreign = copy.deepcopy(packet)
    intruders = copy.deepcopy(packet["facts"])
    for record in intruders:
        record["tenant"] = "t:beta"
        record["version"] = f"{record['version']}-beta"
    foreign["facts"] += intruders
    foreign["policy"]["read_grants"] = sorted(set(foreign["policy"]["read_grants"]) |
                                              {r["resource_id"] for r in intruders})
    assert canonical_json(run(foreign)) == canonical_json(run(packet))


@pytest.mark.parametrize("template", TEMPLATES)
@pytest.mark.parametrize("seed", SEEDS)
def test_revocation_never_adds_rows_or_witnesses(seed, template):
    packet, rng = _packet(seed, template)
    before = run(packet)
    grants = packet["policy"]["read_grants"]
    if not grants:
        return
    revoked = copy.deepcopy(packet)
    revoked["policy"]["read_denies"] = sorted(set(revoked["policy"]["read_denies"]) | {rng.choice(grants)})
    after = run(revoked)
    if before["result"]["status"] == after["result"]["status"] == "exact":
        assert _witness_set(after) <= _witness_set(before)


@pytest.mark.parametrize("template", TEMPLATES)
@pytest.mark.parametrize("seed", SEEDS)
def test_results_are_well_formed(seed, template):
    packet, _ = _packet(seed, template)
    wire = run(packet)
    status = wire["result"]["status"]
    assert status in {"exact", "insufficient_data", "unavailable"}
    assert (wire["context"] is not None) == (status == "exact")
    if status != "exact":
        assert wire["result"] == {"status": status}
        return
    rows = wire["result"].get("rows", wire["result"].get("evidence"))
    keys = [json.dumps({k: v for k, v in row.items() if k != "witnesses"}, sort_keys=True) for row in rows]
    assert len(keys) == len(set(keys)), "result rows must be distinct"
    for row in rows:
        assert row["witnesses"], "every row needs at least one complete witness"
        assert len({json.dumps(w) for w in row["witnesses"]}) == len(row["witnesses"]), "duplicate witness"


def test_suite_exercises_every_outcome():
    statuses = {run(_packet(seed, t)[0])["result"]["status"] for seed in SEEDS for t in TEMPLATES}
    assert statuses == {"exact", "insufficient_data", "unavailable"}
