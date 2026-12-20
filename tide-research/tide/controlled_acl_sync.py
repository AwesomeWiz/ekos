"""Reconcile a finite, frozen provider double into the existing tenant journal.

A trusted fixture catalog enumerates every expected account/resource cell. The
double exposes a stable snapshot token across pages. Neither provider's live
list API is assumed to implement this contract. Use only on a dedicated ledger.
"""
from dataclasses import dataclass

from .certified_acl import Certificate, EffectiveACL, digest, publication_predecessor, publish
from .model import AuthorizationContext, Principal, validate_identifier
from .policy import ReadRule, TenantPolicy


@dataclass(frozen=True)
class ScopeInventory:
    tenant: str
    source: str
    scope: str
    accounts: tuple[tuple[str, str], ...]
    resources: tuple[str, ...]


@dataclass(frozen=True)
class Observation:
    account: str
    resource: str
    # Observed effective decision and the group that conferred an allow, if known.
    allow: bool
    group: str | None = None


@dataclass(frozen=True)
class Page:
    snapshot: str
    index: int
    total_pages: int
    rows: tuple[Observation, ...]


def reconcile(maintenance, inventory, read_page, *, event_id, clock_us, ttl_us):
    """Capture the predecessor before opening the snapshot. Every failure withdraws eligibility."""
    expected, authority = publication_predecessor(maintenance, inventory.tenant)
    observed = clock_us()
    if type(ttl_us) is not int or not 0 < ttl_us <= 30_000_000:
        raise ValueError("Invalid certificate lifetime")
    users = {account: user for user, account in inventory.accounts}
    missing = {(account, resource) for account in users for resource in inventory.resources}
    memberships, rules, decisions = set(), set(), {}
    complete = False
    try:
        first = read_page(0)
        validate_identifier(first.snapshot)
        if type(first.total_pages) is not int or not 0 < first.total_pages <= 1000:
            raise ValueError("Invalid page count")
        for index in range(first.total_pages):
            page = first if index == 0 else read_page(index)
            if (page.index != index or page.snapshot != first.snapshot or page.total_pages != first.total_pages
                    or type(page.rows) is not tuple):
                raise ValueError("Inconsistent page")
            for row in page.rows:
                cell = (row.account, row.resource)
                if cell not in missing or type(row.allow) is not bool:
                    raise ValueError("Unexpected observation")
                missing.remove(cell)
                decisions[cell] = row.allow
                subject = users[row.account]
                if row.group is not None:
                    validate_identifier(row.group)
                    role = digest([inventory.tenant, inventory.source, inventory.scope, row.group])
                    memberships.add((subject, role))
                    subject = role
                rules.add(ReadRule(row.resource, subject, row.group is not None, row.allow))
        if not missing:
            # Group expansion can affect a second account. Check every resulting decision.
            policy = TenantPolicy(inventory.tenant, frozenset(memberships), frozenset(rules))
            complete = all(policy.allows(AuthorizationContext(Principal(inventory.tenant, users[a]),
                                                              expected.policy_epoch), r) == value
                           for (a, r), value in decisions.items())
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        complete = False
    if not complete:
        policy = TenantPolicy(inventory.tenant, frozenset(), frozenset())
    cert = Certificate(inventory.tenant, inventory.source, inventory.scope, event_id, inventory.resources,
                       inventory.accounts, observed, observed + ttl_us, complete, complete, complete)
    acl = EffectiveACL("controlled-paged-pilot", inventory.source, policy, (cert,))
    return publish(maintenance, expected, event_id, acl, expected_authority=authority)
