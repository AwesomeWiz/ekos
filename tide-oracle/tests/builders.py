"""Plain-JSON builders for AT01 packet v1 test inputs. Hand-written; no fixture code is reused."""

import copy

TENANT = "t:alpha"
PRINCIPAL = "p:reader"


def fact(fact_id="f1", version="1", *, relation="ownership", fields=None, tenant=TENANT, time_basis="effective",
         valid_from="2026-01-01T00:00:00Z", valid_to=None, tx_from=1, tx_to=None, resource_id=None, source=None,
         **extra):
    record = {
        "tenant": tenant,
        "fact_id": fact_id,
        "version": version,
        "relation": relation,
        "fields": fields if fields is not None else {"service_id": "svc:payments", "owner_id": "user:alice"},
        "time_basis": time_basis,
        "valid_from": valid_from,
        "valid_to": valid_to,
        "tx_from": tx_from,
        "tx_to": tx_to,
        "resource_id": resource_id or f"acl:{fact_id}",
        "source": source or {"source_id": f"src:{fact_id}", "version": version, "resource_id": f"src-acl:{fact_id}:{version}"},
    }
    record.update(extra)
    return record


def grants_for(*facts):
    """Every resource a fact needs, so tests can grant exactly those."""
    resources = []
    for record in facts:
        resources.append(record["resource_id"])
        resources.append(record["source"]["resource_id"])
        resources.extend(record.get("additional_resources", []))
        resources.extend(source["resource_id"] for source in record.get("additional_sources", []))
    return sorted(set(resources))


def packet(**overrides):
    base = {
        "schema_version": 1,
        "id": "unit/case/service_owners",
        "tenant": TENANT,
        "principal_id": PRINCIPAL,
        "snapshot_label": "ledger@6",
        "query": {"template": "service_owners", "template_version": 1, "params": {"service_id": "svc:payments"}},
        "valid_at": "2026-01-10T00:00:00Z",
        "known_epoch": 6,
        "committed_epoch": 6,
        "policy_epoch": 10,
        "policy": {"read_grants": [], "read_denies": []},
        "complete": True,
        "facts": [],
        "extra_facts": [],
        "events": [],
        "mapping": None,
    }
    base.update(copy.deepcopy(overrides))
    return base


def issue_fields(issue="jira:demo:issue:1", project="jira:demo:project:100", status=("1", "OPEN"),
                 priority=("100", "HIGH"), revision="rev@1"):
    fields = {"issue_id": issue, "project_id": project, "record_kind": "ISSUE", "mapping_revision": revision}
    if status is not None:
        fields["status"] = {"state": "known", "raw": status[0], "value": status[1]}
    if priority is not None:
        fields["priority"] = {"state": "known", "raw": priority[0], "value": priority[1]}
    return fields
