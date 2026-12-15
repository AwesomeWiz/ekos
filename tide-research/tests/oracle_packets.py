"""Export a committed ledger state as an AT01 packet (test and benchmark helper; no oracle imports).

The packet carries every issue version of the tenant, the B0 coverage flag and mapping of the read,
and a policy that grants every resource present except the World's denied set. Used by
``bench/cross_check_oracle.py`` (in-process oracle evaluation) and ``tests/test_a1_reference_compat.py``
(oracle reference compiler in an isolated subprocess).
"""

import json

from test_maintenance_a2 import AT, PRINCIPAL, T
from tide.issue_model import IssueRelation
from tide.model import SnapshotPoint
from tide.store_codec import from_us


def iso(us):
    return None if us is None else from_us(us).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def export_rows(world):
    conn = world.ledger._connect()
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM fact_versions WHERE tenant = ? AND relation = 'issue' "
                                              "ORDER BY fact_id, version", (T,))]
    finally:
        conn.close()


def packet(world, query, packet_id="cross-check"):
    head = world.ledger.head()
    snapshot, fence = world.reader.snapshot_and_fence(tenant=T, query=query, point=SnapshotPoint(AT, head))
    rows = export_rows(world)
    facts = [{"tenant": r["tenant"], "fact_id": r["fact_id"], "version": r["version"], "relation": "issue",
              "fields": json.loads(r["fields"]), "time_basis": r["time_basis"], "valid_from": iso(r["valid_from"]),
              "valid_to": iso(r["valid_to"]), "tx_from": r["tx_from"], "tx_to": r["tx_to"],
              "resource_id": r["resource_id"],
              "source": {"source_id": r["source_id"], "version": r["source_version"],
                         "resource_id": r["source_resource_id"]}} for r in rows]
    resources = sorted({r["resource_id"] for r in rows} | {r["source_resource_id"] for r in rows} | {"synthetic:none"})
    mapping = snapshot.mapping
    document = {
        "schema_version": 1, "id": packet_id, "tenant": T, "principal_id": PRINCIPAL.principal_id,
        "snapshot_label": snapshot.snapshot_id, "query": query.to_payload(), "valid_at": AT.isoformat(),
        "known_epoch": head, "committed_epoch": head, "policy_epoch": fence.policy_epoch,
        "policy": {"read_grants": resources, "read_denies": sorted(world.denied[fence.policy_epoch])},
        "complete": IssueRelation.ISSUE in snapshot.covered_relations, "facts": facts, "extra_facts": [], "events": [],
        "mapping": None if mapping is None else {
            "scope": mapping.scope.token, "revision": mapping.revision,
            "status": {k: v.value for k, v in mapping.status.items()},
            "priority": {k: v.value for k, v in mapping.priority.items()}},
    }
    return document, snapshot, fence, rows
