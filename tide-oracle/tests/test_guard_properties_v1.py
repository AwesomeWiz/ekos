"""Membership guard property suite v1: seeded issue worlds and issue changes, checked by fresh evaluation.

Suite identity: ``tide-oracle-membership-guards-v1``. Generation is fully
determined by the seeds. Worlds mix effective and observed-time issue rows,
rows in the scope, in other projects of the same source, with no project, and
from an unrelated source, some of them hidden by policy. Each change is one
insert, delete or update of an issue row.

A change is *relevant* when the fresh answer differs from the compiled one.
Properties:

* M1 sound (I4 for the full guard set): a relevant change always matches a
  guard or a record dependency, and every claim ``assess`` makes (unaffected,
  or a predicted payload for a deleted witness) equals the fresh answer.
* M2 the bound guards (``project_id = P``, ``project_id = <unscoped>``,
  ``@time_basis = observed``) see every relevant change except a P-14
  counterclaim: an effective row of the same source placing a member issue in
  another project. Only the issue wildcard covers that case.
* M3 every bound guard is necessary: each one is the only bound guard to see
  some relevant change. Without ``@time_basis = observed`` the observed rows in
  other projects (Arnold's A2 finding) would be missed.
* M4 the wildcard is necessary only for P-14 counterclaims, and the bound
  guards alone are strictly more precise on irrelevant changes.
* M5 P-14 is unresolved, so relevance is also computed under interpretation A
  (``builders.p14_interpretation_a``): there the bound guards alone see every
  relevant change. M1-M4 use the oracle's own evaluation (interpretation B).

The counterclaim test below is written from the scenario, not from the
evaluator's internals. A failure is a finding to report.
"""

import copy
import random
from collections import Counter

import pytest

from builders import SCOPE, TENANT, grants_for, issue, p14_interpretation_a, result, scenario
from tide_oracle.compiler import compile_packet
from tide_oracle.evidence import Completeness
from tide_oracle.guards import TIME_BASIS, UNSCOPED, conservative_guards, matches, targeted
from tide_oracle.invalidation import FactChange, Image, Verdict, assess
from tide_oracle.schema import parse_fact, parse_packet

SUITE = "tide-oracle-membership-guards-v1"
SEEDS = range(1, 151)
TEMPLATES = ("open_high_priority", "count_open_high_priority")
CHANGES_PER_WORLD = 10
SOURCE = "jira:demo"
OTHER_PROJECTS = ("jira:demo:project:200", "jira:demo:project:300")
FOREIGN = ("jira:other:issue", "jira:other:project:1")


def _issue(rng, fact_id, version="1", issue_number=None):
    """One random issue row: (record, visible)."""
    number = issue_number if issue_number is not None else rng.randrange(1, 6)
    foreign = rng.random() < 0.08
    project = FOREIGN[1] if foreign else rng.choice([SCOPE] * 6 + list(OTHER_PROJECTS) * 2 + [None] * 2)
    record = issue(fact_id, version=version,
                   issue=f"{FOREIGN[0] if foreign else SOURCE + ':issue'}:{number}",
                   project=project,
                   status=rng.choice([("1", "OPEN")] * 3 + [("9", "CLOSED")]),
                   priority=rng.choice([("100", "HIGH"), ("150", "CRITICAL"), ("300", "LOW")]),
                   time_basis="observed" if rng.random() < 0.15 else "effective")
    return record, rng.random() >= 0.15


def _world(seed, template):
    rng = random.Random(f"{SUITE}/{template}/{seed}")
    rows = [_issue(rng, f"r{n}") for n in range(rng.randrange(1, 7))]
    records = [record for record, _ in rows]
    hidden = sorted({record["resource_id"] for record, visible in rows if not visible})
    return rng, scenario(template, records, denies=hidden)


def _bundle(packet_dict):
    evidence = compile_packet(parse_packet(packet_dict))
    return evidence.bundle if evidence.completeness is Completeness.COMPLETE else None


def _change(rng, packet_dict, index):
    """One random issue change: (kind, old record or None, new record or None, changed packet)."""
    after = copy.deepcopy(packet_dict)
    records = after["facts"]
    kind = rng.choice(["insert", "insert", "insert", "delete", "update", "update"])
    if kind != "insert" and not records:
        kind = "insert"
    old = new = None
    if kind == "insert":
        new, visible = _issue(rng, f"m{index}")
    elif kind == "delete":
        old = rng.choice(records)
    else:
        old = rng.choice(records)
        number = int(old["fields"]["issue_id"].rsplit(":", 1)[1])
        new, visible = _issue(rng, old["fact_id"], version=f"{old['version']}.{index}", issue_number=number)
        new["resource_id"] = old["resource_id"]  # an update keeps the record's ACL
        visible = old["resource_id"] not in after["policy"]["read_denies"]
    if old is not None:
        after["facts"] = [r for r in records if (r["fact_id"], r["version"]) != (old["fact_id"], old["version"])]
    if new is not None:
        after["facts"].append(new)
        resources = set(after["policy"]["read_grants"]) | set(grants_for(new))
        after["policy"]["read_grants"] = sorted(resources)
        if not visible:
            after["policy"]["read_denies"] = sorted(set(after["policy"]["read_denies"]) | {new["resource_id"]})
    return kind, old, new, after


def _is_counterclaim(record, members):
    """P-14 shape, read off the record: an effective row of the scope's source placing a member issue elsewhere."""
    fields = record["fields"]
    return (record["time_basis"] == "effective" and fields["issue_id"] in members
            and fields["issue_id"].startswith(SOURCE + ":") and fields.get("project_id") not in (None, SCOPE))


@pytest.fixture(scope="module")
def outcomes():
    """Run the whole suite once: one entry per (world with an exact bundle, change)."""
    entries, worlds = [], Counter()
    for template in TEMPLATES:
        for seed in SEEDS:
            rng, packet_dict = _world(seed, template)
            bundle = _bundle(packet_dict)
            worlds[template, bundle is not None] += 1
            if bundle is None:
                continue
            members = {row.row[0] for row in bundle.rows}
            for index in range(CHANGES_PER_WORLD):
                kind, old, new, after = _change(rng, packet_dict, index)
                images = [parse_fact(old, "old")] if old else []
                images += [parse_fact(new, "new")] if new else []
                change = FactChange(TENANT, "issue", parse_fact(old, "old") if old else Image.ABSENT,
                                    parse_fact(new, "new") if new else Image.ABSENT)
                impact = assess(bundle, change)
                fresh = result(after)
                bound = {(g.key_kind, g.value) for g in targeted(bundle.guards) if any(matches(g, i) for i in images)}
                entries.append({
                    "where": (template, seed, index, kind), "bundle": bundle, "impact": impact, "fresh": fresh,
                    "relevant": fresh != {"status": "exact", **bundle.payload}, "bound": bound,
                    "full": any(matches(g, i) for g in bundle.guards for i in images),
                    "dependency": old is not None and any(atom.fact.fact_id == old["fact_id"]
                                                          and atom.fact.version == old["version"]
                                                          for atom in bundle.atoms()),
                    "counterclaim": any(_is_counterclaim(r, members) for r in (old, new) if r is not None),
                    "base_a": result(p14_interpretation_a(packet_dict)),
                    "fresh_a": result(p14_interpretation_a(after)),
                })
    return entries, worlds


def test_m1_full_guard_set_is_sound(outcomes):
    entries, _ = outcomes
    for entry in entries:
        impact = entry["impact"]
        if entry["relevant"]:
            assert entry["full"] or entry["dependency"], entry["where"]
        if impact.verdict is not Verdict.REEVALUATE:
            assert entry["fresh"] == {"status": "exact", **impact.predicted_payload}, entry["where"]


def test_m2_bound_guards_miss_only_p14_counterclaims(outcomes):
    entries, _ = outcomes
    for entry in entries:
        if entry["relevant"] and not entry["bound"] and not entry["dependency"]:
            assert entry["counterclaim"], (entry["where"], entry["fresh"])


def test_m3_every_bound_guard_is_necessary(outcomes):
    entries, _ = outcomes
    sole = Counter(next(iter(entry["bound"])) for entry in entries
                   if entry["relevant"] and len(entry["bound"]) == 1 and not entry["dependency"])
    for guard in (("project_id", SCOPE), ("project_id", UNSCOPED), (TIME_BASIS, "observed")):
        assert sole[guard] >= 10, sole
    # Arnold's case in particular: an observation in another project, seen by the time-basis guard alone
    assert sum(1 for entry in entries if entry["relevant"] and entry["bound"] == {(TIME_BASIS, "observed")}
               and not entry["dependency"]) >= 10


def test_m4_wildcard_is_needed_only_for_counterclaims_and_costs_precision(outcomes):
    entries, _ = outcomes
    wildcard_only = [entry for entry in entries if entry["relevant"] and not entry["bound"] and not entry["dependency"]]
    assert len(wildcard_only) >= 10 and all(entry["counterclaim"] for entry in wildcard_only)
    irrelevant = [entry for entry in entries if not entry["relevant"]]
    full_false_positives = sum(1 for entry in irrelevant if entry["full"])
    bound_false_positives = sum(1 for entry in irrelevant if entry["bound"] or entry["dependency"])
    assert bound_false_positives < full_false_positives


def test_m5_under_interpretation_a_the_bound_guards_suffice(outcomes):
    entries, _ = outcomes
    relevant_a = 0
    for entry in entries:
        assert entry["base_a"] == {"status": "exact", **entry["bundle"].payload}, entry["where"]
        if entry["fresh_a"] != entry["base_a"]:
            relevant_a += 1
            assert entry["bound"] or entry["dependency"], entry["where"]
    # the two interpretations differ on this suite exactly where B sees a counterclaim
    differ = [entry for entry in entries if entry["relevant"] != (entry["fresh_a"] != entry["base_a"])]
    assert differ and all(entry["counterclaim"] for entry in differ)
    assert relevant_a >= 100


def test_guards_are_query_only_and_suite_is_not_vacuous(outcomes):
    entries, worlds = outcomes
    for template in TEMPLATES:
        assert worlds[template, True] >= 45, worlds
    for entry in entries:
        template = entry["where"][0]
        query = parse_packet(scenario(template, [])).query
        assert entry["bundle"].guards == conservative_guards(query, TENANT)
    kinds = Counter((entry["where"][3], entry["relevant"]) for entry in entries)
    assert all(kinds[kind, relevant] >= 20
               for kind in ("insert", "delete", "update") for relevant in (True, False)), kinds
    assert sum(1 for entry in entries if entry["bundle"].rows) >= 100
