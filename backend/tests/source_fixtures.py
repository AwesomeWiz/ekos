"""Synthetic authorized source snapshots for app regressions."""

from knowledge.source_identity import SourceIdentity, configured_alias, projection_id
from knowledge.normalizers import normalize_github_data
from services.indexing_service import github_documents
from services.source_access import begin_publication, finish_publication, publish_demo_grant as install_grant, now_us, authorized_github_scopes
from models.source_projection import GitHubProjectionGrant
from models.connector import Connector, ConnectorConfiguration


def source_data(alias="team/demo", repo_id=100):
    return {
        "repository": {"id": repo_id, "full_name": alias, "name": alias.split("/")[-1], "default_branch": "main"},
        "branches": [],
        "commits": [{"sha": "abc123", "message": "Add caching", "author": "Developer", "author_id": 25}],
        "issues": [{"number": 1, "id": 900, "title": "Cache issue", "state": "open"}],
    }


def publish_demo_grant(db, connector_id, principal_id, publication, resources, expires_us, *, complete):
    prior = db.get(GitHubProjectionGrant, (connector_id, principal_id))
    install_grant(db, connector_id, principal_id, publication, resources, expires_us,
                  complete=complete, expected_grant_id=prior.grant_id if prior else None)


def add_connector(db, tenant, alias="team/demo"):
    connector = Connector(name="GitHub", type="GitHub", organization_id=tenant,
                          configuration=ConnectorConfiguration(api_url=f"https://github.com/{alias}"))
    db.add(connector)
    db.commit()
    return connector


def stage(db, connector, data):
    alias = configured_alias(connector.configuration.api_url)
    identity = SourceIdentity.from_repository(connector.organization_id, connector.id, data["repository"])
    projection = projection_id(identity, data, connector.name)
    token, _ = begin_publication(db, connector, alias)
    records = normalize_github_data(data, identity, projection)
    documents = github_documents(data, identity.tenant, connector.id, connector.name)
    resources = {row.properties["resource_key"] for row in (*records["entities"], *records["relationships"])}
    resources.update(row.metadata["resource_key"] for row in documents)
    finish_publication(db, identity, projection, token, alias, resources)
    return identity, projection, token, resources, records


def enroll(db, user, connector, data=None):
    data = data or source_data(connector.configuration.api_url.split("github.com/")[1])
    identity, projection, token, resources, records = stage(db, connector, data)
    publish_demo_grant(db, connector.id, user.id, token, resources, now_us() + 120_000_000, complete=True)
    return next(scope for scope in authorized_github_scopes(db, user) if scope.identity == identity)
