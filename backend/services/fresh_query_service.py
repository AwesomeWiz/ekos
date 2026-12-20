"""Internal controlled application entry point for durable fresh TIDE requests.

Import explicitly with tide-research on the module path. No HTTP route,
connector-to-history ingestion, or live ACL publisher is installed.
"""

from dataclasses import dataclass, field
import re

from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.exc import SQLAlchemyError

from auth.dependencies import get_current_user
from config.settings import settings
from knowledge.source_identity import SCHEMA, SourceIdentity
from models.permission import Permission
from intelligence.durable_fresh import (
    ControlledCatalog, Delivery, FreshRequest, FreshStatus, PendingFresh, acknowledge, claim_fresh, run_fresh,
)
from tide.model import Principal, SourceReference
from tide.issue_model import EntityId, EntityKind, SourceInstance
from tide.release import ReleaseStore


@dataclass(frozen=True, slots=True)
class GitHubFixtureBinding:
    """Explicit controlled mapping of one canonical resource and revision.

    The supplied temporal fact must independently be certified in the ledger.
    A projection revision alone never certifies a historical fact.
    """
    identity: SourceIdentity
    kind: str
    native_id: str | None
    projection: str

    def reference(self) -> SourceReference:
        if not re.fullmatch(r"[0-9a-f]{64}", self.projection):
            raise ValueError("Invalid projection revision")
        key = self.identity.resource(self.kind, self.native_id)
        return SourceReference(key, self.projection, key)

    def entity(self) -> EntityId:
        """Only repository and repository-qualified commit identities align directly."""
        source = SourceInstance("github", self.identity.source_instance)
        if self.kind == "repository" and self.native_id is None:
            return EntityId(self.identity.tenant, source, EntityKind.REPOSITORY, self.identity.repository_id)
        if self.kind == "commit":
            return EntityId(self.identity.tenant, source, EntityKind.COMMIT, self.native_id, self.identity.repository_id)
        raise ValueError("This resource requires an approved explicit native entity mapping")


@dataclass(frozen=True, slots=True)
class ApplicationFixture:
    catalog: ControlledCatalog = field(repr=False)
    github: tuple[GitHubFixtureBinding, ...] = field(default=(), repr=False)

    def __post_init__(self):
        if type(self.github) is not tuple:
            raise ValueError("Immutable canonical bindings required")
        mapped = {binding.reference() for binding in self.github}
        if any(binding.identity.tenant != self.catalog.tenant for binding in self.github):
            raise ValueError("Foreign canonical source binding")
        canonical = {source for source in self.catalog.source_versions
                     if source.source_id.startswith(SCHEMA + ":") or source.resource_id.startswith(SCHEMA + ":")}
        if mapped != canonical or len(mapped) != len(self.github):
            raise ValueError("Missing or conflicting canonical source binding")
        scopes = dict(self.catalog.source_bindings)
        if any(scopes[binding.reference()][0] != binding.identity.source_instance for binding in self.github):
            raise ValueError("Canonical source instance does not match certificate scope")


class FreshQueryService:
    def __init__(self, store: ReleaseStore, fixture: ApplicationFixture):
        self.store, self.fixture = store, fixture

    @staticmethod
    def _principal(db, credentials: HTTPAuthorizationCredentials) -> Principal | None:
        if not settings.AEKOS_DEMO_MODE or settings.AEKOS_ENVIRONMENT != "development":
            return None
        try:
            db.rollback()
            user = get_current_user(credentials, db)
            if not db.query(Permission.id).filter_by(role_id=user.role_id, resource="connectors", action="read").first():
                return None
        except (HTTPException, SQLAlchemyError):
            return None
        return Principal(user.organization_id, user.id)

    def prepare(self, db, credentials: HTTPAuthorizationCredentials, request: FreshRequest) -> PendingFresh:
        principal = self._principal(db, credentials)
        if principal is None:
            return PendingFresh(FreshStatus.UNAVAILABLE)
        return run_fresh(self.store, principal, request, self.fixture.catalog,
                         admitted=lambda recipient: self._principal(db, credentials) == recipient)

    def claim(self, db, credentials: HTTPAuthorizationCredentials, release_id: str) -> Delivery | None:
        principal = self._principal(db, credentials)
        if principal is None or principal.tenant != self.fixture.catalog.tenant:
            return None
        return claim_fresh(self.store, principal, release_id,
                           admitted=lambda recipient: self._principal(db, credentials) == recipient)

    def acknowledge(self, db, credentials: HTTPAuthorizationCredentials, delivery: Delivery):
        principal = self._principal(db, credentials)
        if principal is None or principal != delivery.recipient:
            raise ValueError("Recipient unavailable")
        acknowledge(self.store, principal, delivery)
