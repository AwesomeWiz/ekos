"""Plain-JSON builders for D4.2b in-process v2 inputs. Hand-written from the proposal text.

Bindings are derived from the raw v1 records by the provisional "must agree"
rule (the binding repeats the record's resources and sources). Views default
to the v1 policy's grants and denies as direct user rules, with one complete,
available scope listing every resource the packet mentions.
"""

import copy

from builders import PRINCIPAL, TENANT
from tide_oracle.bindings_v2 import parse_resource_bindings
from tide_oracle.policy_v2 import DRAFT_REVISION, parse_policy_view
from tide_oracle.schema import parse_packet

AUTHORIZATION_AT = "2026-12-01T12:00:00Z"
OBSERVED_AT = "2026-12-01T11:00:00Z"
EXPIRES_AT = "2026-12-02T00:00:00Z"
LINEAGE = "lineage:test"


def never(_scope):
    return False


def records_of(packet_dict):
    images = [image for event in packet_dict["events"] for image in event["version_images"]]
    return [*packet_dict["facts"], *packet_dict["extra_facts"], *images]


def binding_for(record):
    sources = {}
    for source in (record["source"], *record.get("additional_sources", [])):
        sources[(source["source_id"], source["version"])] = source["resource_id"]
    return {"fact_id": record["fact_id"], "fact_version": record["version"],
            "required_resource_ids": sorted({record["resource_id"], *record.get("additional_resources", [])}),
            "source_versions": [{"source_id": sid, "version": version, "required_resource_ids": [resource]}
                                for (sid, version), resource in sorted(sources.items())]}


def bindings_raw(packet_dict):
    kept = {}
    for record in records_of(packet_dict):
        if record["tenant"] == packet_dict["tenant"]:
            kept.setdefault((record["fact_id"], record["version"]), binding_for(record))
    return [kept[key] for key in sorted(kept)]


def resources_of(packet_dict):
    found = set()
    for record in records_of(packet_dict):
        found.add(record["resource_id"])
        found.add(record["source"]["resource_id"])
        found.update(record.get("additional_resources", []))
        found.update(source["resource_id"] for source in record.get("additional_sources", []))
    policy = packet_dict["policy"] or {"read_grants": [], "read_denies": []}
    return sorted(found | set(policy["read_grants"]) | set(policy["read_denies"]))


def rule(effect, resource, subject=PRINCIPAL, *, kind="user", tenant=TENANT):
    return {"tenant_id": tenant, "resource_id": resource, "subject_kind": kind, "subject_id": subject,
            "action": "read", "effect": effect}


def membership(role, principal=PRINCIPAL, *, tenant=TENANT):
    return {"tenant_id": tenant, "principal_id": principal, "role_id": role}


def scope(resources, scope_id="scope:all", *, available=True, coverage="complete", source="src:policy",
          expires_at=EXPIRES_AT):
    return {"source_instance": source, "scope_id": scope_id, "resource_ids": sorted(set(resources)),
            "available": available, "coverage": coverage, "observed_at": OBSERVED_AT, "expires_at": expires_at}


def user_rules(packet_dict):
    policy = packet_dict["policy"]
    return ([rule("allow", r, packet_dict["principal_id"], tenant=packet_dict["tenant"]) for r in policy["read_grants"]]
            + [rule("deny", r, packet_dict["principal_id"], tenant=packet_dict["tenant"])
               for r in policy["read_denies"]])


def view_raw(packet_dict, *, rules=None, memberships=(), scopes=None, lineage=LINEAGE,
             authorization_at=AUTHORIZATION_AT, epoch=None):
    return {"schema_version": DRAFT_REVISION, "tenant_id": packet_dict["tenant"],
            "principal_id": packet_dict["principal_id"], "lineage_id": lineage,
            "policy_epoch": packet_dict["policy_epoch"] if epoch is None else epoch, "action": "read",
            "memberships": list(memberships), "rules": user_rules(packet_dict) if rules is None else list(rules),
            "scopes": [scope(resources_of(packet_dict))] if scopes is None else list(scopes),
            "authorization_at": authorization_at}


def data_packet(packet_dict, epoch=None):
    """The checkpoint as a v2 evaluation receives it: data only, v1 policy null."""
    stripped = copy.deepcopy(packet_dict)
    stripped["policy"] = None
    if epoch is not None:
        stripped["policy_epoch"] = epoch
    return parse_packet(stripped)


def v2_inputs(packet_dict, *, bindings=None, **view_overrides):
    view = parse_policy_view(view_raw(packet_dict, **view_overrides))
    raw = bindings_raw(packet_dict) if bindings is None else bindings
    return data_packet(packet_dict, view.policy_epoch), view, parse_resource_bindings(raw, packet_dict["tenant"])


def run_v2(packet_dict, *, expired=never, pin=None, **view_overrides):
    from tide_oracle.evaluate_v2 import evaluate_packet_v2
    packet, view, bindings = v2_inputs(packet_dict, **view_overrides)
    return evaluate_packet_v2(packet, view, bindings, expired=expired, pin=pin).wire()


def result_v2(packet_dict, **kwargs):
    return run_v2(packet_dict, **kwargs)["result"]
