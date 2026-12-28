"""Request-local advisory state. No provider probes or authority issuance."""
from sqlalchemy.exc import SQLAlchemyError

from config.settings import settings
from models.source_projection import GitHubProjection
from schemas.connector import ConnectorRead, GitHubReadiness
from services.source_access import authorized_github_scopes


def describe(db, user, connectors, state):
    rows = [ConnectorRead.model_validate(c) for c in connectors]
    github = [row for row in rows if row.type.lower() == "github"]
    if not github:
        return rows
    enabled = settings.AEKOS_ENVIRONMENT == "development" and settings.AEKOS_DEMO_MODE
    review = getattr(state, "local_review", False)
    mode = "blocked" if settings.AEKOS_KNOWLEDGE_V3 else "off"
    if enabled and settings.AEKOS_KNOWLEDGE_V3:
        from intelligence.eligible_snapshot import FixtureProvider
        if isinstance(getattr(state, "knowledge_snapshot", None), FixtureProvider):
            mode = "fixture"
    for row in github:
        row.github_readiness = GitHubReadiness(publication="unknown", access="closed", v3=mode)
    if not enabled or review:
        return rows
    # Management can inspect synchronization. Readers learn only their own scope.
    try:
        manager = any(p.resource == "connectors" and p.action == "sync" for p in user.role.permissions)
        published = {}
        if manager:
            published = {key: ready for key, ready in db.query(
                GitHubProjection.connector_id, GitHubProjection.ready
            ).filter_by(organization_id=user.organization_id)}
        scopes = {s.identity.connector_id for s in authorized_github_scopes(db, user)}
    except (SQLAlchemyError, ValueError, TypeError):
        db.rollback()
        return rows
    for row in github:
        if row.id in scopes:
            row.github_readiness = GitHubReadiness(publication="published", access="controlled", v3=mode)
        elif manager:
            row.github_readiness.publication = "published" if published.get(row.id) else "pending"
    return rows
