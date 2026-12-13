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


# --------------------------------------------------------------------------- template scenarios

SCOPE = "jira:demo:project:100"
JIRA_MAPPING = {"scope": SCOPE, "revision": "rev@1",
                "status": {"1": "OPEN", "9": "CLOSED"},
                "priority": {"100": "HIGH", "150": "CRITICAL", "300": "LOW"}}


def owner(fact_id, owner_id, *, service="svc:payments", version="1", **kwargs):
    return fact(fact_id, version, relation="ownership",
                fields={"service_id": service, "owner_id": owner_id}, **kwargs)


def issue(fact_id, *, version="1", **kwargs):
    field_args = {key: kwargs.pop(key) for key in ("issue", "project", "status", "priority", "revision") if key in kwargs}
    return fact(fact_id, version, relation="issue", fields=issue_fields(**field_args), **kwargs)


ISSUE = "jira:demo:issue:1"
COMMIT_A = "github:demo:commit:41:aaaa"
COMMIT_B = "github:demo:commit:41:bbbb"
AUTHOR_1 = "github:demo:account:601"
AUTHOR_2 = "github:demo:account:602"


def anchor(fact_id="root", issue_id=ISSUE, **kwargs):
    return fact(fact_id, relation="issue", fields={"issue_id": issue_id}, **kwargs)


def link(fact_id, commit_id, issue_id=ISSUE, **kwargs):
    return fact(fact_id, relation="resolves", fields={"issue_id": issue_id, "commit_id": commit_id}, **kwargs)


def commit(fact_id, commit_id, author_id, **kwargs):
    return fact(fact_id, relation="commit_with_author", fields={"commit_id": commit_id, "author_id": author_id}, **kwargs)


def author(fact_id, author_id, **kwargs):
    return fact(fact_id, relation="author", fields={"author_id": author_id}, **kwargs)


def query(template):
    params = {"service_owners": {"service_id": "svc:payments"},
              "open_high_priority": {"project_id": SCOPE},
              "count_open_high_priority": {"project_id": SCOPE},
              "issue_resolvers": {"issue_id": ISSUE}}[template]
    return {"template": template, "template_version": 1, "params": params}


def scenario(template, records, *, grants=None, denies=(), extra_facts=(), **overrides):
    """A packet over `records` with every needed resource granted unless `grants` is given."""
    everything = list(records) + list(extra_facts)
    settings = {
        "id": f"unit/{template}",
        "query": query(template),
        "facts": list(records),
        "extra_facts": list(extra_facts),
        "policy": {"read_grants": grants_for(*everything) if grants is None else list(grants),
                   "read_denies": list(denies)},
        "mapping": JIRA_MAPPING if template in ("open_high_priority", "count_open_high_priority") else None,
    }
    settings.update(overrides)
    return packet(**settings)


def p14_interpretation_a(packet_dict):
    """The packet as P-14 interpretation A reads it (unresolved; README P-14).

    Under A, an effective issue assertion whose project is present and is not the
    bound scope is not a membership candidate at all, so it cannot create a
    disagreement. This drops exactly those assertions and leaves every other
    rule to the oracle. Interpretation B is the oracle's own evaluation of the
    unmodified packet. Written from the interpretation, not from B0.
    """
    scope = packet_dict["query"]["params"]["project_id"]
    changed = copy.deepcopy(packet_dict)
    changed["facts"] = [record for record in changed["facts"]
                        if not (record["relation"] == "issue" and record["time_basis"] == "effective"
                                and record["fields"].get("project_id") not in (None, scope))]
    return changed


def run(packet_dict):
    """Evaluate one packet and return its wire form ``{"result", "context"}``."""
    from tide_oracle.evaluate import evaluate_packet
    from tide_oracle.schema import parse_packet
    return evaluate_packet(parse_packet(packet_dict)).wire()


def result(packet_dict):
    return run(packet_dict)["result"]


def ref(record):
    """Expected witness reference for a builder record, written out by hand."""
    return [record["tenant"], record["fact_id"], record["version"], record["source"]["source_id"], record["source"]["version"]]
