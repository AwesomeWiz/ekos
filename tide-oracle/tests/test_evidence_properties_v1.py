"""Evidence property suite v1: seeded worlds and mutations checked against fresh evaluation.

Suite identity: ``tide-oracle-evidence-v1``. Generation is fully determined by
the seeds. Every claim ``assess`` makes (unaffected, or a predicted payload) is
compared with a fresh evaluation of the mutated packet by this oracle. A
``reevaluate`` verdict makes no claim. Properties:

* E1 lossless: the draft reproduces the exact payload (checked inside
  ``compile_packet``) and its dependencies are exactly the union of its atoms.
* E2 authorized: every atom is in the principal's tenant and all its resources
  are granted and not denied.
* E3 deterministic: permuting the input gives a byte-identical draft, and the
  guards equal the guards of the bare bound query.
* E4 sound selective invalidation (I4 for guards and dependencies): whenever
  the verdict is not ``reevaluate``, the fresh result equals the prediction.
* E5 temporal window: the answer is unchanged at every instant in
  ``[resolution_valid_at, expires_at)``.

A failure is a finding to report, never a reason to edit frozen AT01 data.
"""

import copy
import random
from collections import Counter
from datetime import datetime, timedelta

import pytest

from builders import (AUTHOR_1, AUTHOR_2, COMMIT_A, COMMIT_B, SCOPE, TENANT, anchor, author, commit, issue, link,
                      owner, result, scenario)
from tide_oracle.canonical import canonical_json
from tide_oracle.compiler import compile_packet
from tide_oracle.evidence import Completeness
from tide_oracle.guards import conservative_guards
from tide_oracle.invalidation import FactChange, Image, PolicyChange, ValidTimeAdvance, Verdict, assess
from tide_oracle.schema import parse_fact, parse_packet
from tide_oracle.temporal import parse_instant

SUITE = "tide-oracle-evidence-v1"
SEEDS = range(1, 121)
TEMPLATES = ("service_owners", "open_high_priority", "count_open_high_priority", "issue_resolvers")
MUTATIONS_PER_WORLD = 8
DAYS = ["2026-01-01", "2026-01-05", "2026-01-08", "2026-01-10", "2026-01-12", "2026-01-15", "2026-01-20"]
T = "2026-01-10T00:00:00Z"


def _day(index):
    return f"{DAYS[index]}T00:00:00Z"


def _common(rng, version="1"):
    start = rng.choice([0, 0, 1, 2, 3, 3, 4, 5])  # mostly valid at T, sometimes later
    ends = [None, None, None, *range(start + 1, len(DAYS))]
    end = rng.choice(ends)
    extra = {}
    roll = rng.random()
    if roll < 0.3:
        shared = rng.randrange(3)
        extra["source"] = {"source_id": f"src:shared:{shared}", "version": "1", "resource_id": f"src-acl:shared:{shared}"}
    elif roll < 0.4:
        shared = rng.randrange(3)
        extra["additional_sources"] = [{"source_id": f"src:shared:{shared}", "version": "1",
                                        "resource_id": f"src-acl:shared:{shared}"}]
    if rng.random() < 0.1:
        extra["additional_resources"] = [f"acl:team:{rng.randrange(2)}"]
    return dict(version=version, valid_from=_day(start), valid_to=None if end is None else _day(end),
                tx_from=rng.choice([1, 1, 2, 3]), **extra)


def _record(rng, template, name):
    if template == "service_owners":
        return owner(name, rng.choice(["user:alice", "user:bob"]),
                     service=rng.choice(["svc:payments"] * 4 + ["svc:search"]), **_common(rng))
    if template == "issue_resolvers":
        kind = rng.choice(["anchor", "link", "link", "commit", "commit", "author", "author"])
        if kind == "anchor":
            return anchor(name, issue_id=rng.choice(["jira:demo:issue:1"] * 4 + ["jira:demo:issue:2"]), **_common(rng))
        if kind == "link":
            return link(name, rng.choice([COMMIT_A, COMMIT_B]), **_common(rng))
        if kind == "commit":
            return commit(name, rng.choice([COMMIT_A, COMMIT_B]),
                          rng.choice([AUTHOR_1, AUTHOR_2] * 6 + [None]), **_common(rng))
        return author(name, rng.choice([AUTHOR_1, AUTHOR_2]), **_common(rng))
    return issue(name, issue=f"jira:demo:issue:{rng.randrange(1, 5)}",
                 project=rng.choice([SCOPE] * 8 + ["jira:demo:project:200"]),
                 status=rng.choice([("1", "OPEN")] * 5 + [("9", "CLOSED")]),
                 priority=rng.choice([("100", "HIGH"), ("150", "CRITICAL")] * 3 + [("300", "LOW")]),
                 **_common(rng))


def _world(seed, template):
    rng = random.Random(f"{SUITE}/{template}/{seed}")
    if template == "issue_resolvers":  # a resolvable core, then noise
        records = [anchor("root0", **_common(rng)), link("link0", COMMIT_A, **_common(rng)),
                   commit("commit0", COMMIT_A, AUTHOR_1, **_common(rng)), author("author0", AUTHOR_1, **_common(rng))]
    else:
        records = []
    records += [_record(rng, template, f"r{n}") for n in range(rng.randrange(1, 7))]
    packet_dict = scenario(template, records, valid_at=T)
    resources = packet_dict["policy"]["read_grants"]
    packet_dict["policy"]["read_denies"] = sorted(r for r in resources if rng.random() < 0.06)
    return rng, packet_dict


def _bundle(packet_dict):
    evidence = compile_packet(parse_packet(packet_dict))
    return evidence.bundle if evidence.completeness is Completeness.COMPLETE else None


def _key(record):
    return record["tenant"], record["fact_id"], record["version"], record["relation"]


def _mutate(rng, template, packet_dict, bundle, index):
    """One random change: (kind, change object, mutated packet)."""
    after = copy.deepcopy(packet_dict)
    records = after["facts"]
    kind = rng.choice(["insert", "insert", "delete", "delete", "update", "revoke", "revoke", "grant",
                       "time", "foreign"])
    if kind in ("delete", "update") and not records:
        kind = "insert"
    if kind == "insert":
        new = _record(rng, template, f"m{index}")
        granted = after["policy"]["read_grants"]
        if granted and rng.random() < 0.8:  # reuse already granted resources so the insert can be visible
            new["resource_id"] = rng.choice(granted)
            new["source"] = {**new["source"], "resource_id": rng.choice(granted)}
            new.pop("additional_resources", None)
            new.pop("additional_sources", None)
        records.append(new)
        return kind, FactChange(TENANT, new["relation"], Image.ABSENT, parse_fact(new, "new")), after
    if kind == "foreign":
        new = _record(rng, template, f"m{index}")
        new["tenant"] = "t:beta"
        records.append(new)
        return kind, FactChange("t:beta", new["relation"], Image.ABSENT, parse_fact(new, "new")), after
    if kind == "delete":
        old = rng.choice(records)
        after["facts"] = [record for record in records if _key(record) != _key(old)]
        return kind, FactChange(TENANT, old["relation"], parse_fact(old, "old"), Image.ABSENT), after
    if kind == "update":
        position = rng.randrange(len(records))
        old = records[position]
        replacement = _record(rng, template, old["fact_id"])
        if replacement["relation"] != old["relation"]:
            replacement = copy.deepcopy(old)
            replacement["valid_from"] = _day(rng.choice([0, 3, 4]))
            replacement["valid_to"] = None
        replacement["version"] = old["version"]
        replacement["source"] = old["source"]
        records[position] = replacement
        return kind, FactChange(TENANT, old["relation"], parse_fact(old, "old"), parse_fact(replacement, "new")), after
    if kind == "revoke":
        pool = sorted({r for atom in bundle.atoms() for r in atom.resources}) if bundle.atoms() and rng.random() < 0.7 \
            else after["policy"]["read_grants"]
        resource = rng.choice(pool)
        after["policy"]["read_denies"] = sorted(set(after["policy"]["read_denies"]) | {resource})
        return kind, PolicyChange(TENANT, revoked=frozenset({resource})), after
    if kind == "grant":
        resource = f"acl:new:{index}"
        after["policy"]["read_grants"] = sorted(set(after["policy"]["read_grants"]) | {resource})
        return kind, PolicyChange(TENANT, granted=frozenset({resource})), after
    instant = parse_instant(T, "t") + timedelta(days=rng.choice([0, 1, 2, 3, 5, 7, 12]),
                                                hours=rng.choice([0, 0, 6, 23]))
    after["valid_at"] = instant.isoformat().replace("+00:00", "Z")
    return kind, ValidTimeAdvance(instant), after


def _resources(record):
    return {record["resource_id"], record["source"]["resource_id"], *record.get("additional_resources", []),
            *(source["resource_id"] for source in record.get("additional_sources", []))}


def _cases():
    for template in TEMPLATES:
        for seed in SEEDS:
            yield template, seed


@pytest.fixture(scope="module")
def outcomes():
    """Run the whole suite once; individual tests assert over the collected records."""
    records = []
    for template, seed in _cases():
        rng, packet_dict = _world(seed, template)
        bundle = _bundle(packet_dict)
        if bundle is None:
            records.append((template, seed, None, packet_dict, []))
            continue
        checks = []
        for index in range(MUTATIONS_PER_WORLD):
            kind, change, after = _mutate(rng, template, packet_dict, bundle, index)
            impact = assess(bundle, change)
            checks.append((kind, change, after, impact))
        records.append((template, seed, bundle, packet_dict, checks))
    return records


def test_e1_dependencies_are_the_union_of_all_witness_atoms(outcomes):
    for template, seed, bundle, _, _ in outcomes:
        if bundle is None:
            continue
        atoms = bundle.atoms()
        assert set(bundle.record_dependencies) == {atom.fact for atom in atoms}, (template, seed)
        assert set(bundle.source_dependencies) == {s for atom in atoms for s in atom.sources}, (template, seed)


def test_e2_every_atom_is_authorized(outcomes):
    for template, seed, bundle, packet_dict, _ in outcomes:
        if bundle is None:
            continue
        readable = set(packet_dict["policy"]["read_grants"]) - set(packet_dict["policy"]["read_denies"])
        for atom in bundle.atoms():
            assert atom.fact.tenant == TENANT and atom.resources <= readable, (template, seed, atom)


def test_e3_determinism_and_query_only_guards(outcomes):
    for template, seed, bundle, packet_dict, _ in outcomes:
        if bundle is None:
            continue
        shuffled = copy.deepcopy(packet_dict)
        random.Random(seed).shuffle(shuffled["facts"])
        assert canonical_json(_bundle(shuffled).to_dict()) == canonical_json(bundle.to_dict()), (template, seed)
        assert bundle.guards == conservative_guards(parse_packet(packet_dict).query, TENANT)


def test_e4_every_claim_matches_fresh_evaluation(outcomes):
    for template, seed, bundle, _, checks in outcomes:
        for kind, change, after, impact in checks:
            if impact.verdict is Verdict.REEVALUATE:
                assert impact.predicted_payload is None
                continue
            fresh = result(after)
            assert fresh == {"status": "exact", **impact.predicted_payload}, (template, seed, kind, impact.reasons)


def test_e5_answer_is_constant_inside_the_validity_window(outcomes):
    for template, seed, bundle, packet_dict, _ in outcomes:
        if bundle is None:
            continue
        start = bundle.resolution_valid_at
        end = bundle.expires_at or start + timedelta(days=30)
        rng = random.Random(f"{SUITE}/window/{template}/{seed}")
        for _ in range(3):
            instant = start + (end - start) * rng.random()
            moved = {**packet_dict, "valid_at": instant.isoformat().replace("+00:00", "Z")}
            assert result(moved) == {"status": "exact", **bundle.payload}, (template, seed, instant)
        last = end - timedelta(microseconds=1)
        assert result({**packet_dict, "valid_at": last.isoformat().replace("+00:00", "Z")}) == \
            {"status": "exact", **bundle.payload}, (template, seed)


def test_suite_is_not_vacuous(outcomes):
    """Every verdict and every kind of evidence is exercised, for every template."""
    verdicts = Counter(impact.verdict for *_, checks in outcomes for *_, impact in checks)
    assert all(verdicts[verdict] >= 40 for verdict in Verdict), verdicts
    for template in TEMPLATES:
        bundles = [bundle for t, _, bundle, _, _ in outcomes if t == template and bundle is not None]
        assert len(bundles) >= 30, (template, len(bundles))
        assert sum(1 for bundle in bundles if bundle.rows) >= 20, template
        assert sum(1 for bundle in bundles if any(len(row.witnesses) > 1 for row in bundle.rows)) >= 5, template
        assert sum(1 for bundle in bundles if bundle.expires_at is not None) >= 10, template
        kinds = Counter((kind, impact.verdict) for t, _, _, _, checks in outcomes if t == template
                        for kind, _, _, impact in checks)
        assert kinds["revoke", Verdict.STILL_SUPPORTED] + kinds["delete", Verdict.STILL_SUPPORTED] >= 3, (template, kinds)
        assert kinds["revoke", Verdict.RESULT_CHANGED] >= 3, (template, kinds)
