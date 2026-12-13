"""Immutable read policy supplied by a trusted tenant ACL synchronizer."""

from dataclasses import dataclass

from .model import AuthorizationContext, validate_identifier


@dataclass(frozen=True, slots=True)
class ReadRule:
    resource: str
    subject: str
    role: bool
    allow: bool

    def __post_init__(self):
        validate_identifier(self.resource)
        validate_identifier(self.subject)
        if type(self.role) is not bool or type(self.allow) is not bool:
            raise ValueError("ACL entries require explicit subject type and decision")


@dataclass(frozen=True, slots=True)
class TenantPolicy:
    tenant: str
    # Membership pairs are (principal_id, tenant-local role_id).
    memberships: frozenset[tuple[str, str]]
    rules: frozenset[ReadRule]

    def __post_init__(self):
        validate_identifier(self.tenant)
        memberships = frozenset(self.memberships)
        for pair in memberships:
            if type(pair) is not tuple or len(pair) != 2:
                raise ValueError("Invalid tenant membership")
            for identifier in pair:
                validate_identifier(identifier)
        rules = frozenset(self.rules)
        if any(type(rule) is not ReadRule for rule in rules):
            raise ValueError("Invalid read rule")
        object.__setattr__(self, "memberships", memberships)
        object.__setattr__(self, "rules", rules)

    def allows(self, context: AuthorizationContext, resource: str) -> bool:
        principal = context.principal
        if principal.tenant != self.tenant:
            return False
        granted = False
        for rule in self.rules:
            if rule.resource != resource:
                continue
            applies = ((principal.principal_id, rule.subject) in self.memberships
                       if rule.role else principal.principal_id == rule.subject)
            if applies:
                if not rule.allow:
                    return False
                granted = True
        return granted
