"""Deterministic logical predicate guards for the four v1 templates (oracle reference).

A guard names a relation and, where the template's fixed parameter logically
implies it, one bound key value (TIDE §6.3, proposed C-09 / O-11):

    LogicalGuard{tenant, relation, key_kind, value | WILDCARD}

Rules followed here:

* Guards are generated from the bound query and tenant **only**: never from
  returned rows, witnesses or facts. An empty result gets exactly the same
  guards as a non-empty one.
* Every query atom is covered by at least one guard.
* A bound key is used only when every fact that can influence the answer must
  carry that value. Otherwise the atom gets a relation wildcard.

Per-template guards (provisional G-1..G-3, see README):

* ``service_owners(S)``: ``ownership.service_id = S``.
* ``open_high_priority(P)`` / ``count_open_high_priority(P)``:
  ``issue.project_id = P`` **and** an ``issue`` wildcard. C-09 proposes
  ``project_id`` alone. Under the oracle's semantics that misses two kinds of
  result-changing writes, so the wildcard is required for I4 coverage: an
  assertion with no project (undecidable, M1.3-05) and, under P-14, a visible
  assertion placing an already visible issue in another project. Both are
  "scope-unresolved candidates", which C-09 says must match a conservative guard.
* ``issue_resolvers(I)``: ``issue.issue_id = I``, ``resolves.issue_id = I``,
  ``commit_with_author`` wildcard, ``author`` wildcard (C-09 as proposed).

Matching (``matches``) is a reference for parity tests with the production
matcher, which Arnold owns (C-11 / O-12). The oracle never installs or
persists guards.
"""

from dataclasses import dataclass

from .schema import FactRecord, IssueFields, OwnershipFields, Query, ResolvesFields

GUARD_SCHEMA_VERSION = "tide-oracle-guards-v0"  # provisional; the shared GuardSchemaVersion is unpublished
WILDCARD = "*"

# key kinds this oracle can bind, per relation, with the field each one reads
_KEY_FIELDS = {
    ("ownership", "service_id"): lambda fields: fields.service_id if isinstance(fields, OwnershipFields) else None,
    ("issue", "project_id"): lambda fields: (fields.project.token if isinstance(fields, IssueFields)
                                             and fields.project is not None else None),
    ("issue", "issue_id"): lambda fields: fields.issue.token if isinstance(fields, IssueFields) else None,
    ("resolves", "issue_id"): lambda fields: fields.issue.token if isinstance(fields, ResolvesFields) else None,
}


@dataclass(frozen=True, slots=True, order=True)
class LogicalGuard:
    tenant: str
    relation: str
    key_kind: str  # a key kind from _KEY_FIELDS, or WILDCARD for a relation-level guard
    value: str  # the bound value, or WILDCARD

    def __post_init__(self) -> None:
        wildcard = self.key_kind == WILDCARD
        if wildcard != (self.value == WILDCARD):
            raise ValueError("a wildcard guard has wildcard key kind and value; a bound guard has neither")
        if not wildcard and (self.relation, self.key_kind) not in _KEY_FIELDS:
            raise ValueError(f"unsupported guard key kind {self.relation}.{self.key_kind}")

    @property
    def is_wildcard(self) -> bool:
        return self.key_kind == WILDCARD

    def to_dict(self) -> dict:
        return {"tenant": self.tenant, "relation": self.relation, "key_kind": self.key_kind, "value": self.value}


def _bound(tenant: str, relation: str, key_kind: str, value: str) -> LogicalGuard:
    return LogicalGuard(tenant, relation, key_kind, value)


def _wildcard(tenant: str, relation: str) -> LogicalGuard:
    return LogicalGuard(tenant, relation, WILDCARD, WILDCARD)


def conservative_guards(query: Query, tenant: str) -> tuple[LogicalGuard, ...]:
    """The guard set for one bound query, in canonical order. Depends on nothing else."""
    if query.template == "service_owners":
        guards = (_bound(tenant, "ownership", "service_id", query.value),)
    elif query.template in ("open_high_priority", "count_open_high_priority"):
        guards = (_bound(tenant, "issue", "project_id", query.entity.token), _wildcard(tenant, "issue"))
    elif query.template == "issue_resolvers":
        guards = (_bound(tenant, "issue", "issue_id", query.entity.token),
                  _bound(tenant, "resolves", "issue_id", query.entity.token),
                  _wildcard(tenant, "commit_with_author"),
                  _wildcard(tenant, "author"))
    else:  # bind_query admits only registered templates
        raise ValueError(f"no guard rule for template {query.template!r}")
    return tuple(sorted(set(guards)))


def matches(guard: LogicalGuard, image: FactRecord) -> bool:
    """Reference rule: tenant and relation equality, then wildcard or typed key equality."""
    if image.tenant != guard.tenant or image.relation != guard.relation:
        return False
    if guard.is_wildcard:
        return True
    return _KEY_FIELDS[guard.relation, guard.key_kind](image.fields) == guard.value


def guarded_relations(guards: tuple[LogicalGuard, ...]) -> frozenset[str]:
    return frozenset(guard.relation for guard in guards)
