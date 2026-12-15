"""C-08 v2 controlled replay. No A1 compiler or durable cache hit is implied."""
import json
from pathlib import Path
import subprocess
import sys

import pytest

from at01_harness import checkpoints, _point
from at01_store_adapter import load_ledger
from issue_examples import result_shape
from tide.maintenance import Maintenance
from tide.model import Principal
from tide.policy import ReadRule, TenantPolicy
from tide.resolver import EvidenceResolver
from tide.security import seal
from tide.store import SqliteIssueSnapshotReader, SqliteSnapshotReader
from tide.templates import bind_query
from tide.visibility import ReadUnavailable


SCENARIOS = ("direct", "role", "deny-source", "role", "deny-source", "no-grants",
             "role-deny", "wrong-case", "unknown", "outage", "expired", "role")
SEEDS = ("ownership/before-correction", "membership/still-open-before-late-close-is-known",
         "resolvers/explicit-links-before-late-second-commit")


def corpus(packet, scenario, epoch, lineage):
    tenant, user = packet["tenant"], packet["principal_id"]
    grants = packet["policy"]["read_grants"]
    denies = packet["policy"]["read_denies"]
    roles = [{"tenant_id": tenant, "principal_id": user, "role_id": "reviewer"}]
    rules = []

    def add(key, effect, role=False):
        rules.append(dict(tenant_id=tenant, subject_kind="role" if role else "user",
                          subject_id="reviewer" if role else user, resource_id=key, action="read", effect=effect))

    for key in grants:
        if scenario != "no-grants":
            add(key.upper() if scenario == "wrong-case" else key, "allow", scenario in ("role", "deny-source"))
    for key in denies:
        add(key, "deny")
    if scenario in ("deny-source", "role-deny"):
        for key in grants:
            if "source:link-a:" in key or packet["query"]["template"] != "issue_resolvers":
                add(key, "deny", scenario == "role-deny")
    rules = [dict(row) for row in dict.fromkeys(tuple(r.items()) for r in rules)]
    resources = sorted(set(grants + denies + [r["resource_id"] for r in rules]))
    scope = dict(source_instance="fixture", scope_id="all", resource_ids=resources,
                 available=scenario != "outage", coverage="unknown" if scenario == "unknown" else "complete",
                 observed_at="2026-12-01T11:00:00Z", expires_at="2026-12-02T00:00:00Z")
    return dict(packet=dict(packet, policy=None, policy_epoch=epoch), memberships=roles, rules=rules,
                scopes=[scope], expired=scenario == "expired", lineage=lineage,
                pin=dict(lineage_id=lineage, policy_epoch=epoch))


def oracle(cases):
    return json.loads(subprocess.check_output(
        [sys.executable, "-I", str(Path(__file__).with_name("oracle_policy_probe.py"))],
        input=json.dumps(cases), text=True, timeout=60))


@pytest.mark.parametrize("template", ["service_owners", "open_high_priority", "count_open_high_priority",
                                      "issue_resolvers"])
def test_local_authority_replay(template, tmp_path):
    packet = next(c.input() for c in checkpoints() if c.id.startswith(SEEDS) and c.id.endswith("/" + template))
    principal = Principal(packet["tenant"], packet["principal_id"])
    owner = EvidenceResolver(principal.tenant)
    query, point = bind_query(packet["query"]), _point(packet)
    with load_ledger(packet, tmp_path) as ledger:
        m = Maintenance(ledger)
        reader = SqliteSnapshotReader if template == "service_owners" else SqliteIssueSnapshotReader
        view = reader(ledger)(tenant=principal.tenant, query=query, point=point)
        owner.replace_snapshots(0, (view,))
        mapping = view.mapping.identity if getattr(view, "mapping", None) else None
        cases = [corpus(packet, name, i, ledger.lineage_id) for i, name in enumerate(SCENARIOS, 1)]
        stale = dict(cases[1], pin=cases[0]["pin"])
        foreign = dict(cases[0], lineage="other-lineage")
        expected = oracle([*cases, stale, foreign])
        assert expected[-2:] == [{"status": "authority_mismatch"}] * 2
        previous = None
        for epoch, case in enumerate(cases, 1):
            # Controlled synchronized publication, no claim of distributed atomicity.
            scope = case["scopes"][0]
            certified = scope["available"] and scope["coverage"] == "complete" and not case["expired"]
            policy = TenantPolicy(principal.tenant, frozenset((r["principal_id"], r["role_id"])
                                  for r in case["memberships"]), frozenset(
                ReadRule(r["resource_id"], r["subject_id"], r["subject_kind"] == "role", r["effect"] == "allow")
                for r in case["rules"])) if certified else None
            receipt = m.apply_policy_change(principal.tenant, f"v2-{epoch}",
                                            {k: case[k] for k in ("memberships", "rules", "scopes", "expired")})
            assert receipt["policy_epoch"] == owner.replace_policy(epoch - 1, policy) == epoch
            if previous:
                assert previous.exact(query, point, view.snapshot_id, mapping).status == "unavailable"
            if not certified:
                with pytest.raises(ReadUnavailable):
                    owner.pin(principal)
                assert expected[epoch-1] == {"status": "unavailable"}
                assert json.loads(owner.resolve(principal, query, point, mapping)) == expected[epoch-1]
                continue
            previous = owner.pin(principal)
            result = previous.exact(query, point, view.snapshot_id, mapping)
            assert result_shape(result) == expected[epoch-1]
            assert result.status == "exact"
            # Exercise the actual single-entry fixed-point byte cache separately.
            for _ in range(2):
                assert owner.resolve(principal, query, point, mapping) == seal(result)
        assert expected[0] == expected[1] == expected[3] == expected[-3]
        assert expected[2] == expected[4] == expected[6] != expected[0]
        assert expected[5] == expected[7]
        if template == "issue_resolvers":
            assert len(expected[2]["rows"][0]["witnesses"]) == 1
