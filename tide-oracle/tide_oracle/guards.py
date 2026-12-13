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

Per-template guards (provisional G-1..G-4, see README):

* ``service_owners(S)``: ``ownership.service_id = S``.
* ``open_high_priority(P)`` / ``count_open_high_priority(P)``, four guards:

  - ``issue.project_id = P``: assertions placing an issue in the scope.
  - ``issue.project_id = <unscoped>``: assertions with no project. They are
    undecidable unless status or priority excludes them (M1.3-04, M1.3-05).
  - ``issue.@time_basis = observed``: observed-time assertions of the scope's
    source, **whatever their project**. An observation makes no effective-time
    claim, so its project value cannot exclude it at the requested valid time
    and a visible one makes the result ``insufficient_data`` (TIDE §6.1, R2
    O-24, m1-query-contract "abstain on a matching authorized observation").
    The key kind is metadata, not a field. Spelling follows Arnold's A2
    ledger (9d3e921); the shared key-kind vocabulary is unpublished.
  - an ``issue`` wildcard, kept because P-14 is **unresolved**. Under
    interpretation B an effective assertion placing an already visible member
    issue in another project is a disagreement. No guard derived from the
    query alone can name that issue, and C-09 forbids guards derived from
    rows. Under interpretation A the first three guards alone cover every
    result-changing write (property M5). All four guards are provisional.

* ``issue_resolvers(I)``: ``issue.issue_id = I``, ``resolves.issue_id = I``,
  ``commit_with_author`` wildcard, ``author`` wildcard (C-09 as proposed).

Matching (``matches``) is a reference for parity tests with the production
matcher, which Arnold owns (C-11 / O-12). The oracle never installs or
persists guards.
"""

from dataclasses import dataclass

from .schema import TIME_BASES, FactRecord, IssueFields, OwnershipFields, Query, ResolvesFields

GUARD_SCHEMA_VERSION = "tide-oracle-guards-v0"  # provisional; the shared GuardSchemaVersion is unpublished
WILDCARD = "*"

UNSCOPED = "<unscoped>"  # issue.project_id value for an assertion with no project
TIME_BASIS = "@time_basis"  # metadata key kind: the assertion's time basis, not one of its fields


def _project(fact: FactRecord) -> str | None:
    if not isinstance(fact.fields, IssueFields):
        return None
    return UNSCOPED if fact.fields.project is None else fact.fields.project.token


# key kinds this oracle can bind, per relation, with what each one reads from an image
_KEY_FIELDS = {
    ("ownership", "service_id"): lambda fact: (fact.fields.service_id if isinstance(fact.fields, OwnershipFields)
                                               else None),
    ("issue", "project_id"): _project,
    ("issue", "issue_id"): lambda fact: fact.fields.issue.token if isinstance(fact.fields, IssueFields) else None,
    ("issue", TIME_BASIS): lambda fact: fact.time_basis,
    ("resolves", "issue_id"): lambda fact: fact.fields.issue.token if isinstance(fact.fields, ResolvesFields) else None,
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
        if self.key_kind == TIME_BASIS and self.value not in TIME_BASES:
            raise ValueError(f"time basis guard value must be one of {sorted(TIME_BASES)}")
        if self.value == UNSCOPED and (self.relation, self.key_kind) != ("issue", "project_id"):
            raise ValueError(f"{UNSCOPED} is only a value of issue.project_id")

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
        guards = (_bound(tenant, "issue", "project_id", query.entity.token),
                  _bound(tenant, "issue", "project_id", UNSCOPED),
                  _bound(tenant, "issue", TIME_BASIS, "observed"),
                  _wildcard(tenant, "issue"))
    elif query.template == "issue_resolvers":
        guards = (_bound(tenant, "issue", "issue_id", query.entity.token),
                  _bound(tenant, "resolves", "issue_id", query.entity.token),
                  _wildcard(tenant, "commit_with_author"),
                  _wildcard(tenant, "author"))
    else:  # bind_query admits only registered templates
        raise ValueError(f"no guard rule for template {query.template!r}")
    return tuple(sorted(set(guards)))


def matches(guard: LogicalGuard, image: FactRecord) -> bool:
    """Reference rule: tenant and relation equality, then wildcard or typed key equality.

    Images are parsed fact versions, so ``time_basis`` is always present and is
    ``effective`` or ``observed``: a record without it, or with another value, is
    refused by the parser and can only reach ``assess`` as an unknown image,
    which invalidates the whole relation (G-3).
    """
    if image.tenant != guard.tenant or image.relation != guard.relation:
        return False
    if guard.is_wildcard:
        return True
    return _KEY_FIELDS[guard.relation, guard.key_kind](image) == guard.value


def targeted(guards: tuple[LogicalGuard, ...]) -> tuple[LogicalGuard, ...]:
    """The bound (non-wildcard) guards of a set, used to measure what the wildcards add."""
    return tuple(guard for guard in guards if not guard.is_wildcard)


def guarded_relations(guards: tuple[LogicalGuard, ...]) -> frozenset[str]:
    return frozenset(guard.relation for guard in guards)
