"""Record and predicate-guard indexes and the written matching rule (proposal r1 §2.5; C-09 to C-11).

Matching rule, for one guard ``(tenant, relation, key_kind, key_value)`` and one event image:

    image ABSENT                        -> no match       (insert has no old image, delete no new)
    other tenant or relation            -> no match
    key_value is WILDCARD               -> match
    key_kind missing from the image     -> BROAD          (unknown field: invalidate the relation)
    key_value is UNSCOPED, field empty  -> match
    key_kind '@time_basis'              -> the row's time basis ('effective' | 'observed')
    typed equality of the field value   -> match
    otherwise                           -> no match

An event matches a posting when its old OR its new image matches. ``match`` below is the reference
definition; ``matching_evidence`` is the indexed implementation, and a parity test checks that the
two agree on random guards and images.
"""

import json
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass

from .model import FactReference

WILDCARD = "*"
UNSCOPED = "<unscoped>"
TIME_BASIS = "@time_basis"  # metadata key kind: B0 membership treats OBSERVED issue rows specially


@dataclass(frozen=True, slots=True, order=True)
class LogicalGuard:
    """C-09 descriptor, produced by A1 (Alen) from the template and bound parameters only."""

    relation: str
    key_kind: str
    key_value: str  # exact canonical value, WILDCARD or UNSCOPED

    def __post_init__(self) -> None:
        for value in (self.relation, self.key_kind, self.key_value):
            if not isinstance(value, str) or not value:
                raise ValueError("Guard fields are non-empty strings.")


@dataclass(frozen=True, slots=True)
class Image:
    """One side of a change: a stored version's relation and decoded fields (or ABSENT)."""

    tenant: str
    relation: str
    fields: dict

    @classmethod
    def from_row(cls, row) -> "Image":
        """Decoded fields plus row metadata that evaluators branch on (``@time_basis``)."""
        return cls(row["tenant"], row["relation"], {**json.loads(row["fields"]), TIME_BASIS: row["time_basis"]})


def _canonical_value(value) -> str:
    return value if isinstance(value, str) else json.dumps(value, sort_keys=True, separators=(",", ":"))


def match(tenant: str, guard: LogicalGuard, image: Image | None) -> str:
    """Reference rule. Returns 'match', 'none' or 'broad'."""
    if image is None or image.tenant != tenant or image.relation != guard.relation:
        return "none"
    if guard.key_value == WILDCARD:
        return "match"
    if guard.key_kind not in image.fields:
        return "broad"
    value = image.fields[guard.key_kind]
    if value is None:
        return "match" if guard.key_value == UNSCOPED else "none"
    return "match" if _canonical_value(value) == guard.key_value else "none"


@dataclass(frozen=True, slots=True)
class Hit:
    evidence_id: str
    reason: str   # 'record' | 'guard' | 'broad'
    detail: str


def matching_evidence(conn: sqlite3.Connection, tenant: str, images: Iterable[Image | None]) -> list[Hit]:
    """Guard postings matched by any image (old or new), via the (tenant, relation, kind, value) index."""
    hits: list[Hit] = []
    for image in images:
        if image is None or image.tenant != tenant:
            continue
        relation = image.relation
        rows = conn.execute("SELECT evidence_id, key_kind FROM predicate_guards WHERE tenant = ? AND relation = ? "
                            "AND key_value = ?", (tenant, relation, WILDCARD)).fetchall()
        hits += [Hit(r["evidence_id"], "guard", f"{relation}.{r['key_kind']}=*") for r in rows]
        kinds = [r[0] for r in conn.execute("SELECT DISTINCT key_kind FROM predicate_guards WHERE tenant = ? "
                                            "AND relation = ? AND key_value <> ?", (tenant, relation, WILDCARD))]
        for kind in kinds:
            if kind not in image.fields:
                hits += broad_relation(conn, tenant, relation, f"unknown field {relation}.{kind}")
                continue
            value = image.fields[kind]
            key = UNSCOPED if value is None else _canonical_value(value)
            rows = conn.execute("SELECT evidence_id FROM predicate_guards WHERE tenant = ? AND relation = ? "
                                "AND key_kind = ? AND key_value = ?", (tenant, relation, kind, key)).fetchall()
            hits += [Hit(r["evidence_id"], "guard", f"{relation}.{kind}={key}") for r in rows]
    return hits


def broad_relation(conn: sqlite3.Connection, tenant: str, relation: str, why: str) -> list[Hit]:
    rows = conn.execute("SELECT DISTINCT evidence_id FROM predicate_guards WHERE tenant = ? AND relation = ?",
                        (tenant, relation)).fetchall()
    return [Hit(r["evidence_id"], "broad", why) for r in rows]


def record_dependents(conn: sqlite3.Connection, tenant: str, references: Iterable[FactReference]) -> list[Hit]:
    hits: list[Hit] = []
    for reference in references:
        rows = conn.execute("SELECT evidence_id FROM record_dependencies WHERE tenant = ? AND fact_id = ? "
                            "AND version = ?", (tenant, reference.fact_id, reference.version)).fetchall()
        hits += [Hit(r["evidence_id"], "record", f"{reference.fact_id}@{reference.version}") for r in rows]
    return hits


def fact_dependents(conn: sqlite3.Connection, tenant: str, fact_id: str) -> list[Hit]:
    """Every evidence depending on any version of ``fact_id`` (used for unknown changes)."""
    rows = conn.execute("SELECT DISTINCT evidence_id FROM record_dependencies WHERE tenant = ? AND fact_id = ?",
                        (tenant, fact_id)).fetchall()
    return [Hit(r["evidence_id"], "record", f"{fact_id}@*") for r in rows]


def partition_matches(relation: str, k1: str | None, k2: str | None, partition_key: str) -> bool:
    """Provisional partition rule until registry v1: a partition key names either join key of the row.

    ``*`` covers the whole relation; ``<unscoped>`` covers issue rows without a project.
    """
    if partition_key == WILDCARD:
        return True
    if partition_key == UNSCOPED:
        return relation == "issue" and k2 is None
    return partition_key in (k1, k2)
