"""Synthetic connector transport only. No provider, account or grant from the host."""
from dataclasses import replace
import json
from unittest.mock import Mock, patch

import pytest

from config.settings import settings
from intelligence.eligible_snapshot import FixtureProvider, Observation, manifest
from intelligence.knowledge import Item
from models.source_projection import GitHubProjection
from models.user import User
from services.controlled_conversation import controlled_catalog
from services.indexing_service import github_documents
from services.source_access import authorized_github_scopes, now_us
from tests.source_fixtures import add_connector, publish_demo_grant, source_data
from tests.test_controlled_conversation import login
from tests.test_users import login as manager_login


@pytest.fixture
def prepared(db, client, monkeypatch):
    monkeypatch.setattr(settings, "AEKOS_KNOWLEDGE_V3", True)
    reader = db.query(User).filter_by(email="arnold@aekos.com").one()
    connector = add_connector(db, reader.organization_id)
    connector.configuration.encrypted_token = "synthetic"
    db.commit()
    data = source_data()
    data["commits"][0].update(message="Packet Relay", author="Writer", committer="Integrator",
                              authored_at="2025-01-01T14:00:00Z", committed_at="2025-01-02T16:00:00Z")
    headers, admin = login(client), manager_login(client)
    with patch("services.github_service.GitHubConnector") as remote, patch("services.github_service.Neo4jService") as graph:
        remote.return_value.sync.return_value = data
        def sync():
            response = client.post(f"/api/connectors/{connector.id}/sync", headers=admin)
            assert response.status_code == 200
            return response.json()["indexing"]
        yield reader, connector, data, headers, admin, sync, graph.return_value


def test_publication_to_fixture_turn(prepared, db, client, monkeypatch):
    reader, connector, data, headers, admin, sync, graph = prepared

    def readiness(who):
        result = client.get("/api/connectors", headers=who)
        return next(row for row in result.json() if row["id"] == connector.id)["github_readiness"]

    def ask(question="Who authored Packet Relay?", who=headers):
        response = client.post("/api/chat", headers=who, json={"message": question})
        assert response.status_code == 200
        return response.json()

    def search(who):
        return client.post("/api/search", headers=who, json={"query": "github Packet Relay"}).json()["results"]

    assert readiness(admin)["publication"] == "pending"
    assert sync()["status"] == "indexed"
    publication = db.get(GitHubProjection, connector.id)
    token, keys = publication.publication_id, set(json.loads(publication.resource_keys))
    written = graph.write_github_projection.call_args.args[0]
    docs = github_documents(data, reader.organization_id, connector.id)
    assert keys == ({doc.metadata["resource_key"] for doc in docs} |
                    {row.properties["resource_key"] for group in ("entities", "relationships") for row in written[group]})
    assert readiness(admin)["publication"] == "published"
    assert readiness(headers)["access"] == "closed"
    assert not search(headers) and not ask()["sources"]
    publish_demo_grant(db, connector.id, reader.id, token, keys, now_us()+120_000_000, complete=True)
    scope, = authorized_github_scopes(db, reader)
    assert readiness(headers) == dict(publication="published", access="controlled", v3="blocked")
    assert not ask()["sources"]  # A demo grant alone is never a V3 issuer.
    assert not search(admin)
    hits = search(headers)
    expected = next(doc for doc in docs if doc.metadata["entity_type"] == "commit")
    assert any(hit["metadata"]["url"] == "https://github.com/team/demo/commit/abc123" for hit in hits)
    with patch("graph.neo4j_service.GraphDatabase.driver") as driver:
        session = driver.return_value.session.return_value.__enter__.return_value
        record = Mock()
        entities = {node.id: node.properties for node in written["entities"]}
        edge = next(e for e in written["relationships"] if e.source_type == "commit" and e.target_type == "repository")
        fields = {"relationship": edge.relationship}
        for endpoint, key in (("source", edge.source_id), ("target", edge.target_id)):
            row = entities[key]
            fields[endpoint + "_id"] = row["resource_key"]
            for name in ("kind", "label", "description"):
                fields[endpoint + "_" + name] = row[name]
        record.data.return_value = fields
        session.run.return_value = [record]
        assert not client.get("/api/graph", headers=admin).json()["nodes"]
        session.run.assert_not_called()
        result = client.get("/api/graph", headers=headers).json()
        assert result["edges"] == [dict(source=expected.metadata["resource_key"], relationship="BELONGS_TO",
                                        target=scope.identity.resource("repository"))]
        assert session.run.call_args.kwargs["scopes"] == [scope.parameters()]

    # Test-only issuer. Build the expected inventory independently from the generated input.
    records, _, auth, _ = controlled_catalog(db, reader)
    assert {r.document_id for r in records} == {d.id for d in docs}
    items = tuple(Item.capture(r, auth, token, scope.grant_id) for r in records)
    resources = frozenset(i.source for i in items)
    obs = Observation(auth, token, scope.grant_id, scope.expires_us, True, resources,
                      tuple((r, ()) for r in resources), frozenset(d.id for d in docs),
                      scope.projection, item_digests=manifest(items))

    def authority(principal):
        db.rollback()
        if principal == auth.principal and authorized_github_scopes(db, reader) == (scope,):
            return obs
        return None

    provider = FixtureProvider(obs, items, authority, now_us, lambda: True)
    monkeypatch.setattr(client.app.state, "knowledge_snapshot", provider, raising=False)
    assert readiness(headers)["v3"] == "fixture"
    assert not ask(who=admin)["sources"]
    for verb, value in (("authored", "Writer"), ("committed", "Integrator")):
        response = ask(f"Who {verb} Packet Relay?")
        assert value in response["answer"], response["answer"]
        citation, = response["sources"]
        assert citation["source"] == "Controlled fixture" and citation["locator"] == expected.id
        assert citation["authored_at"] != citation["committed_at"]
    assert not ask("Who owned Packet Relay as of 2025?")["sources"]
    for invalid in (replace(obs, complete=False), replace(obs, lineage=()), replace(obs, inventory=frozenset()),
                    replace(obs, generation="other"), replace(obs, expires_us=0)):
        provider.issued = invalid
        provider.authority = lambda p: invalid
        assert not ask()["sources"]
    provider.issued = obs
    provider.authority = lambda p: None
    assert not ask()["sources"]
    provider.authority = authority
    assert ask()["sources"]
    publish_demo_grant(db, connector.id, reader.id, token, (), now_us(), complete=False)
    assert not ask()["sources"] and not search(headers)
    publish_demo_grant(db, connector.id, reader.id, token, keys, now_us()+120_000_000, complete=True)
    assert not ask()["sources"]  # replacement grant generation
    assert sync()["status"] == "indexed"
    assert db.get(GitHubProjection, connector.id).publication_id != token
    assert not authorized_github_scopes(db, reader) and not search(headers) and not ask()["sources"]


def test_vector_mismatch_withholds_publication(prepared, db, monkeypatch):
    from services import github_service
    reader, connector, _, _, _, sync, _ = prepared
    verify = github_service.verify_indexed_documents

    def inconsistent(documents, projection, indexing):
        documents[0].metadata["title"] = "changed"
        verify(documents, projection, indexing)

    monkeypatch.setattr(github_service, "verify_indexed_documents", inconsistent)
    assert sync()["status"] == "error"
    assert not db.get(GitHubProjection, connector.id).ready
    assert not authorized_github_scopes(db, reader)


def test_controlled_ledger_preflight(prepared, db, tmp_path):
    from knowledge.source_identity import storage_id
    from services.certified_projection import ProjectedSource
    from services.github_preflight import check_fixture_inventory
    from tide.certified_acl import Certificate, EffectiveACL, publish
    from tide.maintenance import Maintenance
    from tide.policy import ReadRule, TenantPolicy
    from tide.store import Ledger
    from tide.visibility import ReadUnavailable

    reader, connector, _, _, _, sync, _ = prepared
    assert sync()["status"] == "indexed"
    row = db.get(GitHubProjection, connector.id)
    publish_demo_grant(db, connector.id, reader.id, row.publication_id, json.loads(row.resource_keys),
                       now_us()+120_000_000, complete=True)
    scope, = authorized_github_scopes(db, reader)
    # This test authors an independent synthetic inventory. A connector cannot issue it.
    inventory = tuple(ProjectedSource(scope.identity, kind, native, "synthetic-v1", scope.projection)
                      for kind, native in (("repository", None), ("commit", "abc123"),
                                           ("account", "25"), ("issue", "id-900")))
    tenant = scope.identity.tenant
    keys = scope.resources
    from knowledge.normalizers import github_relationship_key
    from tide.model import SourceReference
    refs = tuple(p.reference() for p in inventory)
    edges = []
    for i, relation, j in ((1, "BELONGS_TO", 0), (2, "COMMITTED", 1), (3, "BELONGS_TO", 0)):
        start, end = refs[i].resource_id, refs[j].resource_id
        key = github_relationship_key(start, relation, end)
        edges.append((start, relation, end, SourceReference(key, "synthetic-v1", key)))
    refs += tuple(edge[-1] for edge in edges)
    cert = Certificate(tenant, scope.identity.source_instance, scope.identity.resource("repository"),
                       "synthetic-certificate", keys, ((reader.id, "fixture-account"),),
                       now_us(), scope.expires_us, True, True, True,
                       queries=tuple(storage_id(scope.projection, k) for k in keys),
                       versions=tuple((r.source_id, r.version, r.resource_id) for r in refs))
    rules = frozenset(ReadRule(k, reader.id, False, True) for k in keys)
    acl = EffectiveACL("test", "upstream", TenantPolicy(tenant, frozenset(), rules), (cert,))
    with Ledger(tmp_path / "controlled.sqlite") as ledger:
        m = Maintenance(ledger)

        def check(items=inventory, observed=scope, relationships=tuple(edges)):
            with ledger.read_view(tenant) as view:
                check_fixture_inventory(db, reader, observed, view, items, relationships)

        with pytest.raises(ReadUnavailable):
            check()
        publish(m, m.fence(tenant), "initial", acl)
        check()
        with pytest.raises(ReadUnavailable):
            check(inventory[:-1])
        with pytest.raises(ReadUnavailable):
            check(relationships=tuple(edges[:-1]))
        with pytest.raises(ReadUnavailable):
            check(relationships=((*edges[0][:3], replace(edges[0][-1], version="stale")), *edges[1:]))
        with pytest.raises(ReadUnavailable):
            check(observed=replace(scope, publication="superseded"))
        with pytest.raises(ReadUnavailable):
            check((replace(inventory[0], revision="stale"), *inventory[1:]))
        for label, ref in (("contributor", refs[2]), ("edge", refs[-1])):
            policy = replace(acl.policy, rules=rules | {ReadRule(ref.resource_id, reader.id, False, False)})
            publish(m, m.fence(tenant), label, replace(acl, policy=policy))
            with pytest.raises(ReadUnavailable):
                check()
        publish(m, m.fence(tenant), "restore-test-policy", acl)
        check()
        publish_demo_grant(db, connector.id, reader.id, scope.publication, (), now_us(), complete=False)
        with pytest.raises(ReadUnavailable):
            check()
