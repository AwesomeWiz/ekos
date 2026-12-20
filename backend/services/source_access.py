"""Explicit resource grants for the controlled GitHub demo projection.

Only a trusted fixture publisher can install a complete grant observation.
There is no HTTP grant endpoint or automatic grant from connector ownership.
"""

from dataclasses import dataclass
import json
import re
import time
import uuid
from sqlalchemy import or_

from config.settings import settings
from knowledge.source_identity import SourceIdentity, configured_alias
from models.connector import Connector, ConnectorConfiguration
from models.permission import Permission
from models.source_projection import GitHubProjection, GitHubProjectionGrant
from models.user import User


def now_us():
    return time.time_ns() // 1000


@dataclass(frozen=True)
class ReadScope:
    identity: SourceIdentity
    projection: str
    publication: str
    grant_id: str
    resources: tuple[str, ...]
    expires_us: int

    def parameters(self):
        return {**self.identity.properties(), "projection_id": self.projection, "resources": list(self.resources),
                "repository_key": self.identity.resource("repository")}


def binding_snapshot(connector):
    config = connector.configuration
    return (connector.id, connector.organization_id, connector.type,
            config.api_url if config else None, config.encrypted_token if config else None)


def begin_publication(db, connector, alias, *, expected_binding=None):
    """Withdraw eligibility before sync. A new token fences competing completions."""
    expected_binding = expected_binding or binding_snapshot(connector)
    connector_id, tenant = expected_binding[:2]
    db.rollback()
    current = db.get(GitHubProjection, connector_id)
    if current and current.organization_id != tenant:
        raise ValueError("Foreign projection binding")
    token = str(uuid.uuid4())
    previous = current.repository_id if current else None
    if current is None:
        db.add(GitHubProjection(connector_id=connector_id, organization_id=tenant,
                               publication_id=token, configured_alias=alias, ready=False))
        db.flush()
    elif db.query(GitHubProjection).filter_by(connector_id=connector_id,
            publication_id=current.publication_id).update({
                "publication_id": token, "configured_alias": alias, "ready": False,
            }) != 1:
        db.rollback()
        raise ValueError("Projection publication superseded")
    db.expire_all()
    fresh = db.get(Connector, connector_id)
    if (not fresh or binding_snapshot(fresh) != expected_binding
            or configured_alias(fresh.configuration.api_url) != alias):
        db.rollback()
        raise ValueError("Connector changed during publication")
    db.commit()
    return token, previous


def finish_publication(db, identity, projection, token, configured, resources):
    # Configuration changes invalidate the publication even while a provider call is in flight.
    updated = db.query(GitHubProjection).filter_by(connector_id=identity.connector_id,
                    organization_id=identity.tenant, publication_id=token, ready=False).filter(
        or_(GitHubProjection.repository_id.is_(None), GitHubProjection.repository_id == identity.repository_id)
    ).update({
        "repository_id": identity.repository_id, "alias": identity.alias, "projection_id": projection,
        "resource_keys": json.dumps(sorted(set(resources))), "ready": True,
    })
    if updated != 1:
        db.rollback()
        raise ValueError("Projection publication superseded")
    db.expire_all()
    connector = db.get(Connector, identity.connector_id)
    if (not connector or connector.organization_id != identity.tenant or connector.type.lower() != "github"
            or not connector.configuration or configured_alias(connector.configuration.api_url) != configured):
        db.rollback()
        raise ValueError("Connector changed during publication")
    db.commit()


def withdraw_binding(db, connector_id):
    # Caller commits with connector configuration change or deletion.
    db.query(GitHubProjectionGrant).filter_by(connector_id=connector_id).delete()
    db.query(GitHubProjection).filter_by(connector_id=connector_id).delete()


def invalidate_binding(db, connector_id):
    """Fence readers and writers while retaining the established native repository."""
    db.query(GitHubProjection).filter_by(connector_id=connector_id).update({
        "ready": False, "publication_id": str(uuid.uuid4()),
    })


def withdraw_publication(db, connector_id, publication):
    """Safe rollback by withdrawing visibility while retaining immutable projections.

    Use the observed publication token so a rollback cannot withdraw a newer revision.
    A subsequent verified sync and fresh authorization can publish again.
    """
    updated = db.query(GitHubProjection).filter_by(connector_id=connector_id,
                                                 publication_id=publication).update({
        "ready": False, "publication_id": str(uuid.uuid4()),
    })
    if updated != 1:
        db.rollback()
        return False
    db.commit()
    return True


def publish_demo_grant(db, connector_id, principal_id, publication, resources, expires_us, *,
                       complete, expected_grant_id=None):
    """Trusted controlled-dataset input. Effective allow-set with default deny."""
    if not settings.AEKOS_DEMO_MODE or settings.AEKOS_ENVIRONMENT != "development":
        raise ValueError("Controlled authorization is disabled")
    db.rollback()
    manifest = db.get(GitHubProjection, connector_id)
    user = db.get(User, principal_id)
    grant = db.get(GitHubProjectionGrant, (connector_id, principal_id))
    if (not manifest or not manifest.ready or manifest.publication_id != publication
            or not user or not user.status or user.organization_id != manifest.organization_id):
        raise ValueError("Invalid controlled grant binding")
    if type(complete) is not bool:
        raise ValueError("Explicit completeness required")
    if grant and grant.publication_id == publication and grant.grant_id != expected_grant_id:
        raise ValueError("Grant observation superseded")
    if grant is None and expected_grant_id is not None:
        raise ValueError("Grant observation superseded")
    if not complete:
        resources, expires_us = (), now_us()
    if complete and (isinstance(resources, (str, bytes, dict)) or type(expires_us) is not int or expires_us <= now_us()):
        raise ValueError("Invalid controlled grant")
    keys = set(resources)
    if not keys <= set(json.loads(manifest.resource_keys)):
        raise ValueError("Grant includes unknown resource")
    values = dict(organization_id=user.organization_id, publication_id=publication,
                  grant_id=str(uuid.uuid4()), resource_keys=json.dumps(sorted(keys)), expires_us=expires_us)
    if grant is None:
        db.add(GitHubProjectionGrant(connector_id=connector_id, principal_id=principal_id, **values))
        db.flush()
    elif db.query(GitHubProjectionGrant).filter_by(connector_id=connector_id, principal_id=principal_id,
            grant_id=grant.grant_id).update(values) != 1:
        db.rollback()
        raise ValueError("Grant observation superseded")
    db.expire_all()
    manifest = db.get(GitHubProjection, connector_id)
    user = db.get(User, principal_id)
    if (not manifest or not manifest.ready or manifest.publication_id != publication
            or not user or not user.status or user.organization_id != manifest.organization_id):
        db.rollback()
        raise ValueError("Invalid controlled grant binding")
    db.commit()


def authorized_github_scopes(db, user):
    """Resolve current certified demo scopes. Missing or invalid inputs grant nothing."""
    if not settings.AEKOS_DEMO_MODE or settings.AEKOS_ENVIRONMENT != "development":
        return ()
    db.expire_all()
    current = db.get(User, user.id)
    if (not current or not current.status or not current.organization_id
            or not db.query(Permission.id).filter_by(role_id=current.role_id,
                            resource="connectors", action="read").first()):
        return ()
    rows = (db.query(GitHubProjection, GitHubProjectionGrant, ConnectorConfiguration)
            .join(GitHubProjectionGrant, GitHubProjectionGrant.connector_id == GitHubProjection.connector_id)
            .join(Connector, Connector.id == GitHubProjection.connector_id)
            .join(ConnectorConfiguration, ConnectorConfiguration.connector_id == Connector.id)
            .filter(GitHubProjection.organization_id == current.organization_id,
                    GitHubProjection.ready.is_(True), Connector.organization_id == current.organization_id,
                    Connector.type.ilike("github"), GitHubProjectionGrant.principal_id == current.id,
                    GitHubProjectionGrant.organization_id == current.organization_id,
                    GitHubProjectionGrant.publication_id == GitHubProjection.publication_id,
                    GitHubProjectionGrant.expires_us > now_us()).all())
    scopes = []
    for manifest, grant, config in rows:
        try:
            identity = SourceIdentity(manifest.organization_id, manifest.connector_id,
                                      manifest.repository_id, manifest.alias)
            raw_keys = json.loads(grant.resource_keys)
            if not isinstance(raw_keys, list) or any(not isinstance(key, str) for key in raw_keys):
                continue
            keys = tuple(sorted(set(raw_keys)))
            if (not isinstance(manifest.projection_id, str) or not re.fullmatch(r"[0-9a-f]{64}", manifest.projection_id)
                    or configured_alias(config.api_url) != manifest.configured_alias
                    or not set(keys) <= set(json.loads(manifest.resource_keys))
                    or identity.resource("repository") not in keys):
                continue
            scopes.append(ReadScope(identity, manifest.projection_id, manifest.publication_id,
                                    grant.grant_id, keys, grant.expires_us))
        except (ValueError, TypeError):
            continue
    return tuple(sorted(scopes, key=lambda scope: scope.identity.connector_id))


def still_authorized(db, user, previous):
    db.rollback()  # End any prior read snapshot before rechecking release eligibility.
    return set(previous) <= set(authorized_github_scopes(db, user))
