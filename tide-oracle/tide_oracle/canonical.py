"""Deterministic canonical encodings used in the oracle's wire output.

These encodings reproduce the AT01 comparator's external format (provisional
C-08 interchange). They define identity and ordering only; they make no
judgement about which facts or rows belong in an answer.

Provisional decisions (see README "Known provisional decisions"):

* P-02 witness reference: ``[tenant, fact_id, version, source_id, source_version]``
  plus a sixth element ``[[source_id, version], ...]`` only when the fact has
  additional sources (sorted, primary source excluded).
* P-03 ordering: Python code-point ordering of strings and tuples of strings
  (so version ``"10"`` sorts before ``"2"``).
* P-04 context instants: UTC ``isoformat`` text.
* P-06 mapping digest: SHA-256 of the canonical JSON manifest below. AT01 packet
  v1 carries no mapping intervals, so the manifest's interval fields take the
  fixed values ``null, null, 0, null``.
"""

import hashlib
import json

from .schema import FactRecord, Packet, WorkflowMappingInput
from .temporal import format_instant

WitnessReference = list


def fact_reference(fact: FactRecord) -> WitnessReference:
    reference: list = [fact.tenant, fact.fact_id, fact.version, fact.source.source_id, fact.source.version]
    if fact.additional_sources:
        reference.append([[source.source_id, source.version] for source in fact.additional_sources])
    return reference


def fact_sort_key(fact: FactRecord) -> tuple[str, str, str]:
    """Ordering of witness atoms by fact version identity (P-03)."""
    return fact.version_key


def canonical_json(value: object) -> str:
    """Stable JSON text: sorted keys, no insignificant whitespace, ASCII-safe."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def mapping_digest(tenant: str, mapping: WorkflowMappingInput) -> str:
    manifest = {
        "tenant": tenant,
        "scope": mapping.scope.token,
        "revision": mapping.revision,
        "status": mapping.status_map(),
        "priority": mapping.priority_map(),
        "valid_from": None,
        "valid_to": None,
        "tx_from": 0,
        "tx_to": None,
    }
    return hashlib.sha256(canonical_json(manifest).encode("utf-8")).hexdigest()


def mapping_identity(packet: Packet) -> dict | None:
    if packet.mapping is None:
        return None
    return {"revision": packet.mapping.revision, "digest": mapping_digest(packet.tenant, packet.mapping)}


def exact_context(packet: Packet, mapping: dict | None) -> dict:
    """Context attached to an exact result; failures carry no context."""
    return {
        "tenant": packet.principal.tenant,
        "principal_id": packet.principal.principal_id,
        "valid_at": format_instant(packet.point.valid_at),
        "known_epoch": packet.point.known_epoch,
        "policy_epoch": packet.policy_epoch,
        "snapshot_label": packet.snapshot_label,
        "mapping": mapping,
    }
