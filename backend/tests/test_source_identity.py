"""Canonical identity, controlled authorization, publication and migration regressions."""

from dataclasses import replace
import json
import os
import uuid
from unittest.mock import Mock, patch

import pytest

from config.settings import settings
from graph.neo4j_service import Neo4jService
from knowledge.normalizers import normalize_github_data
from knowledge.source_identity import SourceIdentity, projection_id
from knowledge.source_migration import InventoryRecord, plan_inventory, vector_inventory
from models.organization import Organization
from models.source_projection import GitHubProjection
from models.user import User
from services.indexing_service import github_documents, index_github_data
from services.knowledge_runtime import get_chroma_service
from services.source_access import (authorized_github_scopes, begin_publication, finish_publication,
                                    now_us, publish_demo_grant as install_grant, still_authorized, withdraw_publication)
from services.graph_context_service import permitted_github_repositories
from tests.source_fixtures import add_connector, enroll, publish_demo_grant, source_data, stage


def login(client):
    token = client.post("/api/login", json={"email": "arnold@aekos.com", "password": "password123"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def reader(db):
    return db.query(User).filter_by(email="arnold@aekos.com").one()


def test_native_ids_rename_and_projection_agreement():
    data = source_data()
    binding = SourceIdentity.from_repository("tenant", "instance", data["repository"])
    projection = projection_id(binding, data)
    graph = normalize_github_data(data, binding, projection)
    vector = github_documents(data, "tenant", "instance")
    graph_keys = {node.properties["resource_key"] for node in graph["entities"]}
    assert {doc.metadata["resource_key"] for doc in vector} <= graph_keys
    assert all(doc.metadata["projection_id"] == projection for doc in vector)
    renamed = source_data("new-owner/new-name")
    updated = SourceIdentity.from_repository("tenant", "instance", renamed["repository"])
    assert updated.resource("repository") == binding.resource("repository")
    assert updated.resource("commit", "abc123") == binding.resource("commit", "abc123")
    assert projection_id(updated, renamed) != projection
    assert normalize_github_data(data, binding, projection) == graph
    for other in (replace(binding, tenant="other"), replace(binding, connector_id="other"),
                  replace(binding, repository_id="101")):
        assert other.resource("commit", "abc123") != binding.resource("commit", "abc123")
        assert other.resource("account", "25") != binding.resource("account", "25")


def test_graph_writer_shares_projection_and_refuses_missing_edges():
    data = source_data()
    binding = SourceIdentity.from_repository("org", "connector", data["repository"])
    projection = projection_id(binding, data)
    records = normalize_github_data(data, binding, projection)
    with patch("graph.neo4j_service.GraphDatabase.driver") as driver:
        session = driver.return_value.session.return_value.__enter__.return_value
        transaction = Mock()
        transaction.run.side_effect = [Mock(single=Mock(return_value={"written": len(records["entities"])})),
                                       Mock(single=Mock(return_value={"written": len(records["relationships"])}))]
        session.execute_write.side_effect = lambda writer: writer(transaction)
        graph = Neo4jService()
        graph.write_github_projection(records)
        nodes = transaction.run.call_args_list[0].kwargs["nodes"]
        edges = transaction.run.call_args_list[1].kwargs["edges"]
        assert {node["projection_id"] for node in nodes} == {projection}
        assert {edge["properties"]["organization_id"] for edge in edges} == {"org"}
        assert all(edge["source"] in {node["id"] for node in nodes} and
                   edge["target"] in {node["id"] for node in nodes} for edge in edges)
        transaction.run.side_effect = [Mock(single=Mock(return_value={"written": len(nodes)})),
                                       Mock(single=Mock(return_value={"written": 0}))]
        with pytest.raises(ValueError, match="Incomplete graph projection"):
            graph.write_github_projection(records)


def test_missing_native_repository_and_ambiguous_contributor_fail_closed():
    data = source_data()
    del data["repository"]["id"]
    with pytest.raises(ValueError):
        github_documents(data, "tenant", "instance")
    data = source_data()
    data["commits"][0]["author_id"] = None
    binding = SourceIdentity.from_repository("tenant", "instance", data["repository"])
    records = normalize_github_data(data, binding, projection_id(binding, data))
    assert not any(node.type == "account" for node in records["entities"])
    assert [edge.relationship for edge in records["relationships"]] == ["BELONGS_TO", "BELONGS_TO"]


def test_migration_plan_legacy_alias_and_untrusted_ownership():
    binding = SourceIdentity("org", "connector", "100", "team/demo")
    other = replace(binding, tenant="other", connector_id="different")
    rows = [
        InventoryRecord("graph", "team/demo"),
        InventoryRecord("graph", "github:repository:team/demo"),
        InventoryRecord("graph", "github:repository:team/demo", organization_id="org", connector_id="connector"),
        InventoryRecord("vector", "legacy-document", repository="team/demo", organization_id="org",
                        connector_id="connector", repository_native_id="999"),
        InventoryRecord("graph", "canonical", identity_schema="github-source-v1"),
    ]
    first = plan_inventory(rows, [binding, other])
    assert first == plan_inventory(reversed(rows), [other, binding])
    assert [row["status"] for row in first].count("ambiguous") == 2
    assert any(row["status"] == "reconstruct" and row["target_repository"] == binding.resource("repository")
               for row in first)
    assert any(row["status"] == "conflicting_native_identity" for row in first)
    assert plan_inventory([rows[0]], [binding])[0]["status"] == "unverified"


def test_real_chroma_projection_idempotence_and_isolated_visibility(db, client):
    data = source_data()
    user = reader(db)
    own = add_connector(db, user.organization_id)
    duplicate = add_connector(db, user.organization_id)
    foreign = Organization(name="Other", domain="other.invalid")
    db.add(foreign)
    db.commit()
    other = add_connector(db, foreign.id)
    for connector in (own, duplicate, other):
        first = index_github_data(data, connector.organization_id, connector.id)
        assert index_github_data(data, connector.organization_id, connector.id) == first
    scope = enroll(db, user, own, data)
    stage(db, duplicate, data)  # configuration alone grants nothing
    _, _, foreign_publication, foreign_resources, _ = stage(db, other, data)
    with pytest.raises(ValueError, match="Invalid controlled grant binding"):
        publish_demo_grant(db, other.id, user.id, foreign_publication, foreign_resources,
                           now_us()+60_000_000, complete=True)
    response = client.post("/api/search", headers=login(client), json={"query": "github", "top_k": 20})
    assert response.status_code == 200
    results = response.json()["results"]
    assert len(results) == response.json()["document_count"] == 3
    assert {r["metadata"]["connector_id"] for r in results} == {own.id}
    assert {r["metadata"]["projection_id"] for r in results} == {scope.projection}
    assert len(vector_inventory(get_chroma_service())) == 9
    publish_demo_grant(db, own.id, user.id, scope.publication,
                       {scope.identity.resource("repository")}, now_us()+60_000_000, complete=True)
    narrowed = client.post("/api/search", headers=login(client), json={"query": "github"}).json()
    assert narrowed["document_count"] == 1
    assert narrowed["results"][0]["metadata"]["entity_type"] == "repository"


def test_permission_replay_expiry_revocation_and_partial_graph_grants(db, client):
    user = reader(db)
    connector = add_connector(db, user.organization_id)
    scope = enroll(db, user, connector)
    identity = scope.identity
    repo = identity.resource("repository")
    commit = identity.resource("commit", "abc123")
    publish_demo_grant(db, connector.id, user.id, scope.publication, {repo, commit},
                       now_us() + 60_000_000, complete=True)
    restricted, = authorized_github_scopes(db, user)
    assert set(restricted.resources) == {repo, commit}
    # Test actual query shape with a recording Neo4j driver. No external database here.
    with patch("graph.neo4j_service.GraphDatabase.driver") as driver:
        service = Neo4jService()
        query_session = driver.return_value.session.return_value.__enter__.return_value
        query_session.run.return_value = []
        assert service.get_github_graph((restricted,)) == {"nodes": [], "edges": []}
        query = query_session.run.call_args.args[0].text
        assert "all(item IN [s, e, t]" in query
        assert "item.resource_key IN scope.resources" in query
        assert "item.organization_id = scope.organization_id" in query
        assert set(query_session.run.call_args.kwargs["scopes"][0]["resources"]) == {repo, commit}
    publish_demo_grant(db, connector.id, user.id, scope.publication, (), now_us()+1000, complete=False)
    assert not still_authorized(db, user, (restricted,))
    with patch("api.graph.Neo4jService") as graph:
        assert client.get("/api/graph", headers=login(client)).json() == {"nodes": [], "edges": []}
        graph.assert_not_called()
    publish_demo_grant(db, connector.id, user.id, scope.publication, {repo, commit},
                       now_us() + 60_000_000, complete=True)
    assert not still_authorized(db, user, (restricted,))  # ABA has a distinct observation generation.
    from models.source_projection import GitHubProjectionGrant
    db.get(GitHubProjectionGrant, (connector.id, user.id)).expires_us = now_us() - 1
    db.commit()
    assert authorized_github_scopes(db, user) == ()


def test_graph_endpoint_returns_canonical_source_relationships(db, client):
    user = reader(db)
    connector = add_connector(db, user.organization_id)
    data = source_data()
    scope = enroll(db, user, connector, data)
    normalized = normalize_github_data(data, scope.identity, scope.projection)
    entities = {node.id: node for node in normalized["entities"]}
    rows = []
    for edge in normalized["relationships"]:
        row = {"relationship": edge.relationship}
        for side, identifier in (("source", edge.source_id), ("target", edge.target_id)):
            node = entities[identifier].properties
            row.update({f"{side}_id": node["resource_key"], f"{side}_label": node["label"],
                        f"{side}_kind": node["kind"], f"{side}_description": node["description"]})
        rows.append(Mock(data=Mock(return_value=row)))
    with patch("graph.neo4j_service.GraphDatabase.driver") as driver:
        session = driver.return_value.session.return_value.__enter__.return_value
        session.run.return_value = rows
        response = client.get("/api/graph", headers=login(client))
        assert response.status_code == 200
        graph = response.json()
        assert {node["type"] for node in graph["nodes"]} == {"Repository", "Commit", "Issue", "User"}
        assert len(graph["edges"]) == 3
        assert {node["id"] for node in graph["nodes"]} == {n.properties["resource_key"] for n in entities.values()}
        assert session.run.call_args.kwargs["scopes"] == [scope.parameters()]


def test_publication_fence_and_permission_loss_during_graph_read(db, client):
    user = reader(db)
    connector = add_connector(db, user.organization_id)
    initial = enroll(db, user, connector)
    stale, _ = begin_publication(db, connector, "team/demo")
    current, _ = begin_publication(db, connector, "team/demo")
    with pytest.raises(ValueError, match="superseded"):
        finish_publication(db, initial.identity, initial.projection, stale, "team/demo", initial.resources)
    assert authorized_github_scopes(db, user) == ()
    finish_publication(db, initial.identity, initial.projection, current, "team/demo", initial.resources)
    assert authorized_github_scopes(db, user) == ()
    publish_demo_grant(db, connector.id, user.id, current, initial.resources, now_us()+60_000_000, complete=True)

    def withdraw(_scopes, **_options):
        publish_demo_grant(db, connector.id, user.id, current, (), now_us()+1000, complete=False)
        return {"nodes": [{"id": "withdrawn", "type": "Repository", "label": "private", "description": ""}], "edges": []}

    with patch("api.graph.Neo4jService") as graph:
        graph.return_value.get_github_graph.side_effect = withdraw
        assert client.get("/api/graph", headers=login(client)).json() == {"nodes": [], "edges": []}


def test_ambiguous_alias_and_production_gate(db, client, monkeypatch):
    user = reader(db)
    enroll(db, user, add_connector(db, user.organization_id), source_data(repo_id=100))
    enroll(db, user, add_connector(db, user.organization_id), source_data(repo_id=200))
    assert permitted_github_repositories(db, user, "Who contributed to demo repository?") == ()
    assert permitted_github_repositories(db, user, "Who contributed to foreign/demo repository?") == ()
    monkeypatch.setattr(settings, "AEKOS_DEMO_MODE", False)
    assert authorized_github_scopes(db, user) == ()
    assert client.get("/api/graph", headers=login(client)).status_code == 503


def test_configured_backend_credential_cannot_be_borrowed(db, monkeypatch):
    from services.github_service import _configured_connector
    from fastapi import HTTPException
    user = reader(db)
    own = add_connector(db, user.organization_id)
    another = add_connector(db, user.organization_id)
    monkeypatch.setattr(settings, "GITHUB_CONNECTOR_ID", own.id)
    monkeypatch.setattr(settings, "GITHUB_TOKEN", "synthetic")
    monkeypatch.setattr(settings, "GITHUB_OWNER", "team")
    monkeypatch.setattr(settings, "GITHUB_REPO", "demo")
    with pytest.raises(HTTPException) as error:
        _configured_connector(another)
    assert error.value.status_code == 409


def test_sync_rename_preserves_native_identity_and_requires_new_grants(db, client):
    user = reader(db)
    connector = add_connector(db, user.organization_id)
    connector.configuration.encrypted_token = "synthetic"
    db.commit()
    original = enroll(db, user, connector)
    admin = client.post("/api/login", json={"email": "admin@aekos.com", "password": "admin123"}).json()["access_token"]
    headers = {"Authorization": f"Bearer {admin}"}
    with patch("services.github_service.GitHubConnector") as provider, patch("services.github_service.Neo4jService"):
        provider.return_value.sync.return_value = source_data("new-owner/new-name")
        result = client.post(f"/api/connectors/{connector.id}/sync", headers=headers)
    assert result.status_code == 200 and result.json()["indexing"]["status"] == "indexed"
    db.expire_all()
    manifest = db.get(GitHubProjection, connector.id)
    assert manifest.repository_id == original.identity.repository_id
    assert manifest.alias == "new-owner/new-name"
    assert manifest.publication_id != original.publication and manifest.projection_id != original.projection
    assert authorized_github_scopes(db, user) == ()
    publish_demo_grant(db, connector.id, user.id, manifest.publication_id, json.loads(manifest.resource_keys),
                       now_us()+60_000_000, complete=True)
    renamed, = authorized_github_scopes(db, user)
    assert renamed.identity.resource("repository") == original.identity.resource("repository")
    # Changing the native identity without rebinding must not publish a replacement.
    with patch("services.github_service.GitHubConnector") as provider, patch("services.github_service.Neo4jService") as graph:
        provider.return_value.sync.return_value = source_data("team/demo", repo_id=101)
        result = client.post(f"/api/connectors/{connector.id}/sync", headers=headers)
        assert result.status_code == 502
        graph.assert_not_called()
    assert authorized_github_scopes(db, user) == ()


def test_graph_failure_prevents_vector_staging(db, client):
    user = reader(db)
    connector = add_connector(db, user.organization_id)
    connector.configuration.encrypted_token = "synthetic"
    db.commit()
    scope = enroll(db, user, connector)
    admin = client.post("/api/login", json={"email": "admin@aekos.com", "password": "admin123"}).json()["access_token"]
    with patch("services.github_service.GitHubConnector") as provider, patch("services.github_service.Neo4jService") as graph:
        provider.return_value.sync.return_value = source_data()
        graph.return_value.write_github_projection.side_effect = RuntimeError("unavailable")
        response = client.post(f"/api/connectors/{connector.id}/sync", headers={"Authorization": f"Bearer {admin}"})
    assert response.json()["indexing"]["status"] == "error"
    assert get_chroma_service().count({"projection_id": scope.projection}) == 0
    assert not authorized_github_scopes(db, user)
    assert client.post("/api/search", headers=login(client), json={"query": "github"}).json()["results"] == []


def test_rollback_withdraws_publication_without_deleting_projection(db):
    user = reader(db)
    connector = add_connector(db, user.organization_id)
    data = source_data()
    index_github_data(data, user.organization_id, connector.id)
    scope = enroll(db, user, connector, data)
    assert withdraw_publication(db, connector.id, scope.publication)
    assert not withdraw_publication(db, connector.id, scope.publication)
    assert get_chroma_service().count({"projection_id": scope.projection}) == 3
    assert authorized_github_scopes(db, user) == ()
    rebuilt = enroll(db, user, connector, data)
    assert rebuilt.projection == scope.projection
    assert rebuilt.publication != scope.publication


def test_stale_grant_cannot_restore_revoked_scope(db):
    user = reader(db)
    connector = add_connector(db, user.organization_id)
    scope = enroll(db, user, connector)
    publish_demo_grant(db, connector.id, user.id, scope.publication, (), now_us(), complete=False)
    with pytest.raises(ValueError, match="superseded"):
        install_grant(db, connector.id, user.id, scope.publication, scope.resources,
                      now_us()+60_000_000, complete=True, expected_grant_id=scope.grant_id)
    assert authorized_github_scopes(db, user) == ()


def test_credential_rotation_preserves_native_binding(db):
    from services.connector_service import update_connector
    from schemas.connector import ConnectorUpdate
    from services.source_access import binding_snapshot
    user = reader(db)
    connector = add_connector(db, user.organization_id)
    scope = enroll(db, user, connector)
    binding = binding_snapshot(connector)
    update_connector(db, connector, ConnectorUpdate(configuration={"token": "rotated-synthetic"}))
    assert authorized_github_scopes(db, user) == ()
    with pytest.raises(ValueError, match="changed"):
        begin_publication(db, connector, "team/demo", expected_binding=binding)
    _, previous = begin_publication(db, connector, "team/demo")
    assert previous == scope.identity.repository_id


def test_connector_and_repository_recreation_require_new_binding(db, client):
    from models.source_projection import GitHubProjectionGrant
    from services.connector_service import delete_connector
    user = reader(db)
    connector = add_connector(db, user.organization_id)
    original = enroll(db, user, connector)
    old_id = connector.id
    index_github_data(source_data(), user.organization_id, old_id)
    stale, _ = begin_publication(db, connector, "team/demo")
    replacement_identity = replace(original.identity, repository_id="101")
    with pytest.raises(ValueError, match="superseded"):
        finish_publication(db, replacement_identity, projection_id(replacement_identity, source_data(repo_id=101)),
                           stale, "team/demo", {replacement_identity.resource("repository")})
    delete_connector(db, connector)
    assert db.get(GitHubProjection, old_id) is None
    assert db.get(GitHubProjectionGrant, (old_id, user.id)) is None
    new_connector = add_connector(db, user.organization_id)
    recreated = enroll(db, user, new_connector, source_data(repo_id=101))
    assert recreated.identity.source_instance != original.identity.source_instance
    assert recreated.identity.resource("repository") != original.identity.resource("repository")
    assert get_chroma_service().count({"projection_id": original.projection}) == 3
    assert client.post("/api/search", headers=login(client), json={"query": "github"}).json()["results"] == []


def test_mismatched_native_identity_rejected():
    data = source_data()
    binding = SourceIdentity.from_repository("tenant", "instance", data["repository"])
    with pytest.raises(ValueError, match="binding"):
        projection_id(binding, source_data(repo_id=101))


def test_docs_fetch_uses_configured_github_origin():
    from connectors.github.client import GitHubClient
    import base64
    listing = Mock(status_code=200)
    listing.json.return_value = [{"type": "file", "name": "guide.md", "path": "docs/guide.md",
                                  "url": "https://untrusted.invalid/credential-target"}]
    document = Mock(status_code=200)
    document.json.return_value = {"content": base64.b64encode(b"Synthetic guide").decode()}
    with patch("connectors.github.client.httpx.get", side_effect=[listing, document]) as get:
        assert GitHubClient("synthetic").get_docs("team", "demo")[0]["content"] == "Synthetic guide"
        assert get.call_args.args[0] == "https://api.github.com/repos/team/demo/contents/docs/guide.md"


def test_legacy_scope_rejects_mismatched_connector_type_and_rechecks_role(db, client):
    from models.connector import Connector
    from models.permission import Permission
    user = reader(db)
    jira = Connector(name="Jira", type="Jira", organization_id=user.organization_id)
    slack = Connector(name="Slack", type="Slack", organization_id=user.organization_id)
    db.add_all([jira, slack])
    db.commit()
    chroma = get_chroma_service()
    chroma.add_document("wrong-pair", "synthetic mismatched", [1.0, 1.0, 0.5],
                        {"organization_id": user.organization_id, "source": "slack", "connector_id": jira.id})
    chroma.add_document("right-pair", "synthetic correct", [1.0, 1.0, 0.5],
                        {"organization_id": user.organization_id, "source": "jira", "connector_id": jira.id})
    headers = login(client)
    response = client.post("/api/search", headers=headers, json={"query": "synthetic"}).json()
    assert {row["document_id"] for row in response["results"]} == {"right-pair"}
    from services.semantic_search_service import SemanticSearchService
    real_search = SemanticSearchService.search

    def revoke_during_search(service, *args, **kwargs):
        result = real_search(service, *args, **kwargs)
        db.query(Permission).filter_by(role_id=user.role_id, resource="connectors", action="read").delete()
        db.commit()
        return result

    with patch.object(SemanticSearchService, "search", revoke_during_search):
        assert client.post("/api/search", headers=headers, json={"query": "synthetic"}).json()["results"] == []


def test_persisted_publication_concurrency_and_restart(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from main import init_db
    from models.connector import Connector
    engine = create_engine(f"sqlite:///{tmp_path / 'publication.db'}")
    init_db(target_engine=engine)
    sessions = sessionmaker(bind=engine)
    with sessions() as db:
        user = reader(db)
        connector = add_connector(db, user.organization_id)
        initial = enroll(db, user, connector)
        connector_id = connector.id
    barrier = Barrier(2)

    def competing_begin():
        with sessions() as db:
            connector = db.get(Connector, connector_id)
            barrier.wait(timeout=10)
            try:
                return begin_publication(db, connector, "team/demo")[0]
            except ValueError:
                return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(competing_begin) for _ in range(2)]
        attempts = [future.result(timeout=20) for future in futures]
    engine.dispose()
    with sessions() as restarted:
        manifest = restarted.get(GitHubProjection, connector_id)
        assert manifest.publication_id in attempts
        assert not manifest.ready
        assert authorized_github_scopes(restarted, reader(restarted)) == ()
        for token in attempts:
            if token and token != manifest.publication_id:
                with pytest.raises(ValueError, match="superseded"):
                    finish_publication(restarted, initial.identity, initial.projection, token, "team/demo", initial.resources)
        recovered = enroll(restarted, reader(restarted), restarted.get(Connector, connector_id))
        assert recovered.projection == initial.projection
        assert recovered.publication != initial.publication
    engine.dispose()


@pytest.mark.parametrize("boundary", ["vector", "publication"])
def test_partial_staging_is_unreadable_and_retryable(db, client, boundary):
    from services import github_service
    user = reader(db)
    connector = add_connector(db, user.organization_id)
    connector.configuration.encrypted_token = "synthetic"
    db.commit()
    original = enroll(db, user, connector)
    data = source_data("team/demo")
    data["commits"][0]["message"] = "New revision"
    with patch("services.github_service.GitHubConnector") as provider, patch("services.github_service.Neo4jService") as graph:
        provider.return_value.sync.return_value = data
        target = "index_github_data" if boundary == "vector" else "finish_publication"
        with patch.object(github_service, target, side_effect=RuntimeError("injected")):
            result = github_service.sync_github_connector(db, connector)
        graph.return_value.write_github_projection.assert_called()
        assert result["indexing"]["status"] == "error"
        assert authorized_github_scopes(db, user) == ()
        assert client.post("/api/search", headers=login(client), json={"query": "github"}).json()["results"] == []
        assert github_service.sync_github_connector(db, connector)["indexing"]["status"] == "indexed"
    manifest = db.get(GitHubProjection, connector.id)
    assert manifest.projection_id != original.projection
    assert authorized_github_scopes(db, user) == ()
    publish_demo_grant(db, connector.id, user.id, manifest.publication_id, json.loads(manifest.resource_keys),
                       now_us()+60_000_000, complete=True)
    response = client.post("/api/search", headers=login(client), json={"query": "github"}).json()
    assert len(response["results"]) == 3
    assert {r["metadata"]["projection_id"] for r in response["results"]} == {manifest.projection_id}


@pytest.mark.skipif(not os.getenv("AEKOS_DISPOSABLE_NEO4J_URI"), reason="No explicitly configured disposable Neo4j")
def test_disposable_neo4j_real_canonical_projection(db):
    """Opt in only with a disposable server; all identities and records are synthetic."""
    from graph.github_ingestion import GitHubNeo4jIngestion
    user = reader(db)
    data = source_data()
    connector = add_connector(db, user.organization_id)
    scope = enroll(db, user, connector, data)
    service = Neo4jService(uri=os.environ["AEKOS_DISPOSABLE_NEO4J_URI"],
                           username=os.environ["AEKOS_DISPOSABLE_NEO4J_USER"],
                           password=os.environ["AEKOS_DISPOSABLE_NEO4J_PASSWORD"])
    try:
        ingestion = GitHubNeo4jIngestion(service)
        ingestion.ingest(data, scope.identity, scope.projection)
        foreign = replace(scope.identity, tenant="foreign-" + uuid.uuid4().hex)
        ingestion.ingest(data, foreign, projection_id(foreign, data))
        ingestion.ingest(data, scope.identity, scope.projection)
        result = service.get_github_graph((scope,))
        assert len(result["nodes"]) == 4 and len(result["edges"]) == 3
        restricted = replace(scope, resources=(scope.identity.resource("repository"),))
        assert service.get_github_graph((restricted,)) == {"nodes": [], "edges": []}
        # Even with the relationship granted, absence of its target forbids traversal.
        records = normalize_github_data(data, scope.identity, scope.projection)
        commit = scope.identity.resource("commit", "abc123")
        restricted = replace(scope, resources=tuple(key for key in scope.resources if key != commit))
        assert all(node["id"] != commit for node in service.get_github_graph((restricted,))["nodes"])
        with service.driver.session() as session:
            constraints = {row["name"] for row in session.run("SHOW CONSTRAINTS YIELD name RETURN name")}
            assert {"canonical_source_entity_id", "canonical_source_relationship_id"} <= constraints
            indexes = {row["name"] for row in session.run("SHOW INDEXES YIELD name RETURN name")}
            assert {"canonical_source_entity_id", "canonical_source_relationship_id"} <= indexes
        renamed = source_data("team/renamed")
        renamed_identity = replace(scope.identity, alias="team/renamed")
        revision = projection_id(renamed_identity, renamed)
        ingestion.ingest(renamed, renamed_identity, revision)
        revised = replace(scope, identity=renamed_identity, projection=revision)
        assert {n["id"] for n in service.get_github_graph((revised,))["nodes"]} == {n["id"] for n in result["nodes"]}
        assert any(n["label"] == "team/renamed" for n in service.get_github_graph((revised,))["nodes"])
        assert service.get_github_graph((scope,)) == result
        other = replace(scope.identity, repository_id="101")
        other_data = source_data(repo_id=101)
        ingestion.ingest(other_data, other, projection_id(other, other_data))
        assert other.resource("commit", "abc123") != commit
        broken_identity = replace(scope.identity, connector_id="broken-" + uuid.uuid4().hex)
        broken_projection = projection_id(broken_identity, data)
        broken = normalize_github_data(data, broken_identity, broken_projection)
        broken["relationships"] = (replace(broken["relationships"][0], target_id="missing"),)
        with pytest.raises(ValueError, match="Incomplete graph projection"):
            service.write_github_projection(broken)
        with service.driver.session() as session:
            assert session.run("MATCH (n:CanonicalSourceEntity {projection_id: $p}) RETURN count(n) AS n",
                               p=broken_projection).single()["n"] == 0
            session.run("CREATE (:Repository {id: $id, organization_id: $tenant, connector_id: $connector})",
                        id="github:repository:team/demo", tenant=scope.identity.tenant,
                        connector=scope.identity.connector_id).consume()
        from knowledge.source_migration import graph_inventory
        plan = plan_inventory(graph_inventory(service), [scope.identity])
        assert any(row["status"] == "reconstruct" and row["target_repository"] == scope.identity.resource("repository")
                   for row in plan)
        assert service.get_github_graph((scope,)) == result
    finally:
        service.close()


@pytest.mark.skipif(not os.getenv("AEKOS_DISPOSABLE_NEO4J_URI"), reason="No explicitly configured disposable Neo4j")
def test_disposable_cross_store_failure_and_recovery(db, client, monkeypatch):
    from services import github_service
    for field, variable in (("NEO4J_URI", "URI"), ("NEO4J_USERNAME", "USER"), ("NEO4J_PASSWORD", "PASSWORD")):
        monkeypatch.setattr(settings, field, os.environ[f"AEKOS_DISPOSABLE_NEO4J_{variable}"])
    user = reader(db)
    connector = add_connector(db, user.organization_id)
    connector.configuration.encrypted_token = "synthetic"
    db.commit()
    data = source_data()
    identity = SourceIdentity.from_repository(user.organization_id, connector.id, data["repository"])
    projection = projection_id(identity, data)
    service = Neo4jService()
    headers = login(client)

    def count_nodes():
        with service.driver.session() as session:
            return session.run("MATCH (n:CanonicalSourceEntity {projection_id: $p}) RETURN count(n) AS n",
                               p=projection).single()["n"]

    def interrupted_publication(db, *args):
        db.query(GitHubProjection).filter_by(connector_id=connector.id).update({"ready": True})
        raise RuntimeError("injected before SQL commit")

    try:
        with patch("services.github_service.GitHubConnector") as provider:
            provider.return_value.sync.return_value = data
            for target, effect, nodes, documents in (
                ("github_documents", RuntimeError("before graph"), 0, 0),
                ("index_github_data", RuntimeError("after graph"), 4, 0),
                ("finish_publication", interrupted_publication, 4, 3),
            ):
                with patch.object(github_service, target, side_effect=effect):
                    result = github_service.sync_github_connector(db, connector)
                assert result["indexing"]["status"] == "error"
                assert count_nodes() == nodes
                assert get_chroma_service().count({"projection_id": projection}) == documents
                assert not db.get(GitHubProjection, connector.id).ready
                assert client.get("/api/graph", headers=headers).json() == {"nodes": [], "edges": []}
                assert client.post("/api/search", headers=headers, json={"query": "github"}).json()["results"] == []
            assert github_service.sync_github_connector(db, connector)["indexing"]["status"] == "indexed"
            assert count_nodes() == 4
            assert get_chroma_service().count({"projection_id": projection}) == 3
        manifest = db.get(GitHubProjection, connector.id)
        token = manifest.publication_id
        publish_demo_grant(db, connector.id, user.id, token, json.loads(manifest.resource_keys),
                           now_us()+60_000_000, complete=True)
        assert len(client.get("/api/graph", headers=headers).json()["nodes"]) == 4
        assert len(client.post("/api/search", headers=headers, json={"query": "github"}).json()["results"]) == 3
        assert withdraw_publication(db, connector.id, token)
        assert client.get("/api/graph", headers=headers).json() == {"nodes": [], "edges": []}
        assert client.post("/api/search", headers=headers, json={"query": "github"}).json()["results"] == []
    finally:
        service.close()
