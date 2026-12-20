"""Trusted effective ACL snapshots on the existing tenant policy journal (C-06).

A source synchronizer supplies complete, already expanded memberships and inheritance.
A partial update is never applied as a complete policy. Readers use the current head only.
"""
from dataclasses import asdict, dataclass
from enum import Enum
import hashlib
import json

from .maintenance import Maintenance
from .model import AuthorizationContext, Principal, validate_identifier
from .policy import ReadRule, TenantPolicy
from .store import Fence, LedgerIntegrityError, ReadView, policy_lineage
from .store_codec import canonical
from .visibility import ReadUnavailable


def digest(value) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


class Decision(Enum):
    ALLOW = "allow"
    DENY = "deny"
    INDETERMINATE = "indeterminate"


@dataclass(frozen=True)
class Certificate:
    tenant: str
    source: str
    scope: str
    certificate_id: str
    resources: tuple[str, ...]
    # Verified local principal -> source account. Removing the mapping withdraws access.
    accounts: tuple[tuple[str, str], ...]
    observed_us: int
    expires_us: int
    complete: bool
    available: bool
    inheritance_complete: bool
    # Explicitly certified query domains, including domains with no positive rows.
    queries: tuple[str, ...] = ()
    versions: tuple[tuple[str, str, str], ...] = ()

    def __post_init__(self):
        for name in (self.tenant, self.source, self.scope, self.certificate_id, *self.resources):
            validate_identifier(name)
        if not isinstance(self.resources, tuple) or len(set(self.resources)) != len(self.resources):
            raise ValueError("Expected distinct resource identifiers")
        if (type(self.accounts) is not tuple or any(type(pair) is not tuple for pair in self.accounts)
                or type(self.queries) is not tuple):
            raise ValueError("Immutable bindings required")
        if type(self.versions) is not tuple or any(type(v) is not tuple for v in self.versions):
            raise ValueError("Immutable source versions required")
        seen = set()
        for source, revision, resource in self.versions:
            validate_identifier(source)
            validate_identifier(revision)
            if (source, revision) in seen or resource not in self.resources:
                raise ValueError("Invalid source resource binding")
            seen.add((source, revision))
        for query in self.queries:
            validate_identifier(query)
        for user, account in self.accounts:
            validate_identifier(user)
            validate_identifier(account)
        if len(dict(self.accounts)) != len(self.accounts) or len({a for _, a in self.accounts}) != len(self.accounts):
            raise ValueError("Ambiguous account binding")
        if any(type(flag) is not bool for flag in (self.complete, self.available, self.inheritance_complete)):
            raise ValueError("Explicit certification required")
        if type(self.observed_us) is not int or type(self.expires_us) is not int or self.expires_us <= self.observed_us:
            raise ValueError("Invalid certificate interval")

    @property
    def key(self):
        return self.source, self.scope

    def valid(self, user: str, now: int) -> bool:
        return (self.available and self.complete and self.inheritance_complete
                and self.observed_us <= now < self.expires_us and user in dict(self.accounts))


@dataclass(frozen=True)
class EffectiveACL:
    publisher: str
    lineage: str
    policy: TenantPolicy
    certificates: tuple[Certificate, ...]

    def __post_init__(self):
        validate_identifier(self.publisher)
        validate_identifier(self.lineage)
        if type(self.certificates) is not tuple:
            raise ValueError("Immutable certificates required")
        if any(c.tenant != self.policy.tenant for c in self.certificates):
            raise ValueError("Foreign certificate")
        if len({c.key for c in self.certificates}) != len(self.certificates):
            raise ValueError("Conflicting scope certificates")

    def payload(self, data_lineage):
        return dict(schema="effective-acl-1", publisher=self.publisher, lineage=self.lineage,
                    data_lineage=data_lineage, memberships=sorted(self.policy.memberships),
                    rules=[asdict(r) for r in sorted(self.policy.rules, key=lambda r: canonical(asdict(r)))],
                    certificates=[asdict(c) for c in sorted(self.certificates, key=lambda c: c.key)])


def publication_predecessor(maintenance: Maintenance, tenant: str):
    """Capture both durable lineages, including for a tenant without a policy head."""
    with maintenance.ledger.read_view(tenant) as view:
        return view.fence(), policy_lineage(view.conn)


def publish(maintenance: Maintenance, expected: Fence, event_id: str, acl: EffectiveACL, *,
            expected_authority: str | None = None):
    """CAS a full trusted tenant replacement. An empty certificate set withdraws authority."""
    validate_identifier(event_id)
    tenant = acl.policy.tenant
    payload = acl.payload(expected.lineage_id)
    with maintenance.ledger._write() as conn:
        lineage = conn.execute("SELECT lineage_id FROM ledger_meta").fetchone()[0]
        if tenant != expected.tenant or lineage != expected.lineage_id:
            raise LedgerIntegrityError("Foreign predecessor")
        payload["authority"] = policy_lineage(conn)
        if expected_authority is not None and payload["authority"] != expected_authority:
            raise LedgerIntegrityError("Stale policy authority")
        change = "certified:" + digest([lineage, payload["authority"], acl.publisher, acl.lineage, event_id])
        duplicate = conn.execute("SELECT 1 FROM policy_changes WHERE tenant=? AND change_id=?",
                                 (tenant, change)).fetchone()
        if not duplicate and ReadView(conn, tenant, lineage, 0).fence() != expected:
            raise LedgerIntegrityError("Stale ACL snapshot")
        return maintenance._publish_policy(conn, tenant, change, payload)


@dataclass(frozen=True)
class CertifiedPin:
    context: AuthorizationContext
    fence: Fence
    acl: EffectiveACL
    scopes: tuple[tuple[str, str], ...]
    policy_digest: str
    lineage: str

    def certify(self, now: int):
        selected = [c for c in self.acl.certificates if c.key in self.scopes]
        if not selected or len(selected) != len(self.scopes):
            raise ReadUnavailable
        if any(not c.valid(self.context.principal.principal_id, now) for c in selected):
            raise ReadUnavailable
        return min(c.expires_us for c in selected)

    def decide(self, resource: str, now: int) -> Decision:
        # Require a unique owner even when a second overlapping certificate is outside the request.
        matches = [c for c in self.acl.certificates if resource in c.resources]
        if len(matches) != 1 or matches[0].key not in self.scopes:
            return Decision.INDETERMINATE
        if not matches[0].valid(self.context.principal.principal_id, now):
            return Decision.INDETERMINATE
        return Decision.ALLOW if self.acl.policy.allows(self.context, resource) else Decision.DENY

    def require(self, resources, now: int):
        self.certify(now)
        if any(self.decide(resource, now) != Decision.ALLOW for resource in resources):
            raise ReadUnavailable


def acquire(view: ReadView, principal: Principal, scopes, now: int) -> CertifiedPin:
    """Read only the complete view at the current epoch. A newer legacy event invalidates it."""
    fence = view.fence()
    if principal.tenant != view.tenant:
        raise ReadUnavailable
    rows = view.conn.execute("SELECT payload_hash, payload FROM policy_changes WHERE tenant=? AND policy_epoch=? "
                             "AND change_id LIKE 'certified:%'", (view.tenant, fence.policy_epoch)).fetchall()
    if len(rows) != 1:
        raise ReadUnavailable
    try:
        stamp, raw = rows[0]
        body = json.loads(raw)
        if (digest(body) != stamp or body["data_lineage"] != fence.lineage_id
                or body["authority"] != policy_lineage(view.conn) or body["schema"] != "effective-acl-1"):
            raise ReadUnavailable
        policy = TenantPolicy(view.tenant, frozenset(tuple(pair) for pair in body["memberships"]),
                              frozenset(ReadRule(**r) for r in body["rules"]))
        certificates = []
        for c in body["certificates"]:
            c["accounts"] = tuple(tuple(pair) for pair in c["accounts"])
            c["versions"] = tuple(tuple(v) for v in c["versions"])
            c["queries"] = tuple(c["queries"])
            c["resources"] = tuple(c["resources"])
            certificates.append(Certificate(**c))
        acl = EffectiveACL(body["publisher"], body["lineage"], policy, tuple(certificates))
        keys = tuple(sorted(tuple(key) for key in scopes))
        pin = CertifiedPin(AuthorizationContext(principal, fence.policy_epoch), fence, acl, keys, stamp, body["authority"])
        pin.certify(now)
        return pin
    except (KeyError, TypeError, ValueError) as error:
        raise ReadUnavailable from error
