"""Independent decision model for the *proposed* C-08 v2 policy inputs (D4.2a, draft).

Source: "Proposed C-08 packet extension for review" in
``docs/phase2-authorization-handoff.md`` on ``antony-phase-2`` at 43fe798. That
proposal is **not ratified** ("Ratification and cross-implementation vectors are
outstanding"). Everything here is an oracle-internal reading of its text, written
without reference to any production A3 code, and is labelled
``DRAFT_REVISION`` until the team approves a revision.

Scope of this stage. The packet envelope, the fact-to-resource bindings, policy
transitions and every reference value (expected lineage, expected epoch) are
unresolved, so none of them is implemented. This module parses the policy view
alone and answers one question: may this principal read this resource?

Rules taken from the proposal text (quoted):

* identifiers are "Nonempty opaque UTF-8 strings", kept "byte-distinct": no
  case folding, Unicode normalization or trimming;
* "Reject duplicate keys, invalid types" (booleans are not integers);
* memberships and rules are "Unique objects": an identical repeat is rejected;
* "action: Literal read for this revision";
* "An applicable deny dominates all applicable grants" (PROVISIONAL until
  ratified: a deny through a role therefore overrides a direct allow);
* "Absence of a grant under certified authority means deny";
* "Unknown, unavailable or expired relevant coverage means indeterminate".

Rules from the TIDE v1.0 §6.2 specification: default deny, mandatory tenant
equality, explicit denies override grants.

Readings this module adds where the proposal is silent, each the narrowest one
available and each open to change at ratification:

* tenant isolation: a membership or rule whose ``tenant_id`` differs from the
  view's tenant never applies (it is not rejected; the proposal gives no
  rejection rule for it);
* a scope is treated as relevant to a resource when it lists that resource in
  ``resource_ids``. A resource listed in no scope has no certified authority, so
  its decision is INDETERMINATE, never an implicit deny or allow;
* coverage problems dominate rules: with uncertified coverage the decision is
  INDETERMINATE even when a deny rule applies (the proposal does not order them;
  INDETERMINATE is the outcome that cannot release anything);
* expiry: the proposal does not say against which instant ``expires_at`` is
  compared, so the caller must supply the expiry judgment explicitly. There is
  no default.

Not implemented, because the proposal does not define it: role hierarchies or
inherited permissions, policy transitions, and any built-in reference lineage
or epoch. D4.2b adds only an optional caller-supplied authority pin
(``check_authority``) and an internal authority record (``authority_ref``);
resource bindings live in ``bindings_v2``.
"""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum

from .acl import Decision
from .errors import OracleInputError
from .identity import Principal
from .temporal import format_instant

DRAFT_REVISION = "c08-policy-v2"  # the proposal's literal; adopted here as a draft, not a ratified version
DRAFT_SOURCE = "antony-phase-2@43fe798:docs/phase2-authorization-handoff.md"

VIEW_KEYS = frozenset({"schema_version", "tenant_id", "principal_id", "lineage_id", "policy_epoch", "action",
                       "memberships", "rules", "scopes", "authorization_at"})
MEMBERSHIP_KEYS = frozenset({"tenant_id", "principal_id", "role_id"})
RULE_KEYS = frozenset({"tenant_id", "resource_id", "subject_kind", "subject_id", "action", "effect"})
SCOPE_KEYS = frozenset({"source_instance", "scope_id", "resource_ids", "available", "coverage", "observed_at",
                        "expires_at"})
ACTIONS = frozenset({"read"})
SUBJECT_KINDS = frozenset({"user", "role"})
EFFECTS = frozenset({"allow", "deny"})
COVERAGE_STATES = frozenset({"complete", "unknown"})


# --------------------------------------------------------------------------- strict input helpers

def _reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict:
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        duplicate = sorted({key for key in keys if keys.count(key) > 1})
        raise OracleInputError("policy", f"duplicate JSON object key(s): {', '.join(duplicate)}")
    return dict(pairs)


def _reject_constant(token: str) -> None:
    raise OracleInputError("policy", f"non-finite number {token} is not allowed")


def loads(text: str) -> object:
    """Decode JSON text, rejecting duplicate object keys and non-finite numbers (proposal rules)."""
    return json.loads(text, object_pairs_hook=_reject_duplicate_keys, parse_constant=_reject_constant)


def _object(value: object, path: str, keys: frozenset[str]) -> Mapping:
    if not isinstance(value, Mapping):
        raise OracleInputError(path, "expected a JSON object")
    missing, unknown = keys - set(value), set(value) - keys
    if missing:
        raise OracleInputError(path, f"missing required key(s): {', '.join(sorted(missing))}")
    if unknown:
        raise OracleInputError(path, f"unknown key(s): {', '.join(sorted(unknown))}")
    return value


def _opaque(value: object, path: str) -> str:
    """A nonempty opaque UTF-8 string, returned exactly as given (byte-distinct, never normalized)."""
    if type(value) is not str or not value:
        raise OracleInputError(path, "expected a nonempty string")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise OracleInputError(path, "not encodable as UTF-8") from None
    return value


def _choice(value: object, path: str, allowed: frozenset[str]) -> str:
    if type(value) is not str or value not in allowed:
        raise OracleInputError(path, f"expected one of {', '.join(sorted(allowed))}")
    return value


def _epoch(value: object, path: str) -> int:
    if type(value) is not int or value < 0:  # type() excludes bool, which is an int subclass
        raise OracleInputError(path, "expected a nonnegative integer (booleans are rejected)")
    return value


def _boolean(value: object, path: str) -> bool:
    if type(value) is not bool:
        raise OracleInputError(path, "expected a JSON boolean")
    return value


def _utc(value: object, path: str) -> datetime:
    """A UTC timestamp: ISO-8601 with an explicit zero offset."""
    if type(value) is not str or not value:
        raise OracleInputError(path, "expected a UTC timestamp string")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise OracleInputError(path, "not an ISO-8601 timestamp") from None
    if parsed.utcoffset() != timedelta(0):
        raise OracleInputError(path, "timestamp must be UTC (offset zero)")
    return parsed


def _array(value: object, path: str) -> list:
    if not isinstance(value, list):
        raise OracleInputError(path, "expected a JSON array")
    return value


def _unique(items: list, path: str, what: str) -> tuple:
    if len(items) != len(set(items)):
        raise OracleInputError(path, f"duplicate {what}")
    return tuple(items)


# --------------------------------------------------------------------------- types

@dataclass(frozen=True, slots=True, order=True)
class Membership:
    tenant_id: str
    principal_id: str
    role_id: str


@dataclass(frozen=True, slots=True, order=True)
class Rule:
    tenant_id: str
    resource_id: str
    subject_kind: str  # user | role
    subject_id: str
    action: str  # read
    effect: str  # allow | deny


@dataclass(frozen=True, slots=True)
class Scope:
    source_instance: str
    scope_id: str
    resource_ids: frozenset[str]
    available: bool
    coverage: str  # complete | unknown
    observed_at: datetime
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class PolicyViewV2:
    """One principal's proposed v2 policy view. ``lineage_id``, ``policy_epoch`` and ``authorization_at`` are
    carried for the record only: no reference value exists to judge them against."""

    tenant_id: str
    principal_id: str
    lineage_id: str
    policy_epoch: int
    action: str
    memberships: tuple[Membership, ...]
    rules: tuple[Rule, ...]
    scopes: tuple[Scope, ...]
    authorization_at: datetime

    @property
    def principal(self) -> Principal:
        return Principal(self.tenant_id, self.principal_id)


class Coverage(Enum):
    CERTIFIED = "certified"  # listed by at least one scope, and every listing scope is available, complete, unexpired
    UNCERTIFIED = "uncertified"  # a listing scope is unavailable, unknown or expired
    UNLISTED = "unlisted"  # no scope lists the resource: authority is not established


# --------------------------------------------------------------------------- parsing

def parse_membership(value: object, path: str) -> Membership:
    data = _object(value, path, MEMBERSHIP_KEYS)
    return Membership(*(_opaque(data[key], f"{path}.{key}") for key in ("tenant_id", "principal_id", "role_id")))


def parse_rule(value: object, path: str) -> Rule:
    data = _object(value, path, RULE_KEYS)
    return Rule(
        tenant_id=_opaque(data["tenant_id"], f"{path}.tenant_id"),
        resource_id=_opaque(data["resource_id"], f"{path}.resource_id"),
        subject_kind=_choice(data["subject_kind"], f"{path}.subject_kind", SUBJECT_KINDS),
        subject_id=_opaque(data["subject_id"], f"{path}.subject_id"),
        action=_choice(data["action"], f"{path}.action", ACTIONS),
        effect=_choice(data["effect"], f"{path}.effect", EFFECTS),
    )


def parse_scope(value: object, path: str) -> Scope:
    data = _object(value, path, SCOPE_KEYS)
    resources = [_opaque(item, f"{path}.resource_ids[{i}]")
                 for i, item in enumerate(_array(data["resource_ids"], f"{path}.resource_ids"))]
    return Scope(
        source_instance=_opaque(data["source_instance"], f"{path}.source_instance"),
        scope_id=_opaque(data["scope_id"], f"{path}.scope_id"),
        resource_ids=frozenset(_unique(resources, f"{path}.resource_ids", "resource id")),
        available=_boolean(data["available"], f"{path}.available"),
        coverage=_choice(data["coverage"], f"{path}.coverage", COVERAGE_STATES),
        observed_at=_utc(data["observed_at"], f"{path}.observed_at"),
        expires_at=_utc(data["expires_at"], f"{path}.expires_at"),
    )


def parse_policy_view(value: object, path: str = "policy_v2") -> PolicyViewV2:
    """Parse the proposal's policy fields as one object.

    Where these fields sit in a packet is unresolved, so this takes them as a standalone object with exactly
    the proposal's policy keys. ``resource_bindings`` belongs to the fact side, and how it relates to the v1
    fact resource fields is unresolved, so it is not parsed here.
    """
    data = _object(value, path, VIEW_KEYS)
    if type(data["schema_version"]) is not str or data["schema_version"] != DRAFT_REVISION:
        raise OracleInputError(f"{path}.schema_version", f"unrecognized revision (expected {DRAFT_REVISION})")
    memberships = [parse_membership(item, f"{path}.memberships[{i}]")
                   for i, item in enumerate(_array(data["memberships"], f"{path}.memberships"))]
    rules = [parse_rule(item, f"{path}.rules[{i}]")
             for i, item in enumerate(_array(data["rules"], f"{path}.rules"))]
    scopes = [parse_scope(item, f"{path}.scopes[{i}]")
              for i, item in enumerate(_array(data["scopes"], f"{path}.scopes"))]
    scope_ids = [(scope.source_instance, scope.scope_id) for scope in scopes]
    # Two scopes with one (source_instance, scope_id) would be ambiguous overlapping certificates.
    _unique(scope_ids, f"{path}.scopes", "scope (source_instance, scope_id)")
    return PolicyViewV2(
        tenant_id=_opaque(data["tenant_id"], f"{path}.tenant_id"),
        principal_id=_opaque(data["principal_id"], f"{path}.principal_id"),
        lineage_id=_opaque(data["lineage_id"], f"{path}.lineage_id"),
        policy_epoch=_epoch(data["policy_epoch"], f"{path}.policy_epoch"),
        action=_choice(data["action"], f"{path}.action", ACTIONS),
        memberships=tuple(sorted(_unique(memberships, f"{path}.memberships", "membership"))),
        rules=tuple(sorted(_unique(rules, f"{path}.rules", "rule"))),
        scopes=tuple(sorted(scopes, key=lambda scope: (scope.source_instance, scope.scope_id))),
        authorization_at=_utc(data["authorization_at"], f"{path}.authorization_at"),
    )


# --------------------------------------------------------------------------- decisions

def roles_of(view: PolicyViewV2) -> frozenset[str]:
    """The view principal's roles: memberships in the view's tenant naming exactly this principal."""
    return frozenset(m.role_id for m in view.memberships
                     if m.tenant_id == view.tenant_id and m.principal_id == view.principal_id)


def applicable_rules(view: PolicyViewV2, resource_id: str) -> tuple[Rule, ...]:
    """Rules of the view's tenant for this exact resource and action, whose subject is the principal or one of
    its roles. Exact string equality throughout: identifiers are opaque and byte-distinct."""
    roles = roles_of(view)
    return tuple(rule for rule in view.rules
                 if rule.tenant_id == view.tenant_id and rule.resource_id == resource_id
                 and rule.action == view.action
                 and ((rule.subject_kind == "user" and rule.subject_id == view.principal_id)
                      or (rule.subject_kind == "role" and rule.subject_id in roles)))


def rule_decision(view: PolicyViewV2, resource_id: str) -> Decision:
    """ALLOW or DENY from rules alone, as if authority were certified. Deny dominance is PROVISIONAL."""
    effects = {rule.effect for rule in applicable_rules(view, resource_id)}
    if "deny" in effects:
        return Decision.DENY
    if "allow" in effects:
        return Decision.ALLOW
    return Decision.DENY  # default deny; never an implicit allow


def resource_coverage(view: PolicyViewV2, resource_id: str, expired: Callable[[Scope], bool]) -> Coverage:
    """Coverage of one resource. ``expired`` is the caller's explicit expiry judgment (no default exists)."""
    listing = [scope for scope in view.scopes if resource_id in scope.resource_ids]
    if not listing:
        return Coverage.UNLISTED
    for scope in listing:
        judged = expired(scope)
        if type(judged) is not bool:
            raise TypeError("the expiry judgment must return a bool")
        if not scope.available or scope.coverage != "complete" or judged:
            return Coverage.UNCERTIFIED
    return Coverage.CERTIFIED


def decide(view: PolicyViewV2, principal: Principal, resource_id: str, *,
           expired: Callable[[Scope], bool]) -> Decision:
    """The read decision for one resource: INDETERMINATE unless authority is certified, else the rule decision."""
    if principal != view.principal:
        raise ValueError("policy view is pinned to a different principal")
    if resource_coverage(view, resource_id, expired) is not Coverage.CERTIFIED:
        return Decision.INDETERMINATE
    return rule_decision(view, resource_id)


@dataclass(frozen=True, slots=True)
class PinnedPolicyV2:
    """Adapter with the same ``decide(principal, resource)`` shape as the v1 ``PinnedPolicy``, binding an explicit
    expiry judgment. Not wired into packet evaluation in this stage."""

    view: PolicyViewV2
    expired: Callable[[Scope], bool]

    def decide(self, principal: Principal, resource: str) -> Decision:
        return decide(self.view, principal, resource, expired=self.expired)


# --------------------------------------------------------------------------- authority (D4.2b, internal)

class AuthorityMismatch(ValueError):
    """The view's authority differs from the caller's pin.

    The proposal says to reject "foreign lineage and unexpected epoch" but names no reference values and no
    outcome. How a mismatch maps to a status is UNRESOLVED (P-17 is open), so the oracle produces no judgment
    and raises; the caller decides. ``kind`` is ``"lineage"`` or ``"epoch"``. Messages never echo identifiers.
    """

    def __init__(self, kind: str) -> None:
        super().__init__(f"policy view {kind} does not match the authority pin")
        self.kind = kind


@dataclass(frozen=True, slots=True)
class AuthorityPin:
    """An in-process expectation supplied by the caller (not a wire field). PROVISIONAL reading: the view must
    carry exactly this lineage and exactly this epoch."""

    lineage_id: str
    policy_epoch: int

    def __post_init__(self) -> None:
        _opaque(self.lineage_id, "pin.lineage_id")
        _epoch(self.policy_epoch, "pin.policy_epoch")


def check_authority(view: PolicyViewV2, pin: AuthorityPin | None) -> None:
    """No pin: nothing is judged (lineage and epoch are only carried). With a pin: exact equality, else raise."""
    if pin is None:
        return
    if view.lineage_id != pin.lineage_id:
        raise AuthorityMismatch("lineage")
    if view.policy_epoch != pin.policy_epoch:
        raise AuthorityMismatch("epoch")


@dataclass(frozen=True, slots=True)
class PolicyAuthorityRef:
    """Internal record of the authority a v2 result was computed under (oracle-internal, not a shared type).

    ``earliest_scope_expiry`` is the earliest ``expires_at`` over *every* scope of the view: which scopes are
    "relevant" is unresolved, and the earliest over all of them is never later than the earliest over any
    subset. It is a policy-coverage instant, kept apart from the valid-time ``expires_at`` of C-12.
    """

    lineage_id: str
    policy_epoch: int
    authorization_at: datetime
    scopes: tuple[tuple[str, str], ...]  # (source_instance, scope_id), sorted
    earliest_scope_expiry: datetime | None

    def to_dict(self) -> dict:
        return {"lineage_id": self.lineage_id, "policy_epoch": self.policy_epoch,
                "authorization_at": format_instant(self.authorization_at),
                "scopes": [list(item) for item in self.scopes],
                "earliest_scope_expiry": (None if self.earliest_scope_expiry is None
                                          else format_instant(self.earliest_scope_expiry))}


def authority_ref(view: PolicyViewV2) -> PolicyAuthorityRef:
    return PolicyAuthorityRef(view.lineage_id, view.policy_epoch, view.authorization_at,
                              tuple(sorted((scope.source_instance, scope.scope_id) for scope in view.scopes)),
                              min((scope.expires_at for scope in view.scopes), default=None))
