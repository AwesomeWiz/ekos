"""Authenticated internal application integration against a disposable TIDE ledger."""

from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
import json
import sys

import pytest
from fastapi.security import HTTPAuthorizationCredentials

# The module is an opt-in internal adapter; the normal FastAPI startup has
# no research-package import. Tests exercise it in the full repository.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tide-research"))

from config.settings import settings
from knowledge.normalizers import normalize_github_data
from knowledge.source_identity import SourceIdentity, projection_id
from models.user import User
from services.fresh_query_service import ApplicationFixture, FreshQueryService, GitHubFixtureBinding
from services.indexing_service import index_github_data
from services.knowledge_runtime import get_chroma_service
from tests.source_fixtures import source_data
from intelligence.durable_fresh import ControlledCatalog, FreshRequest, FreshStatus
from tide.certified_acl import Certificate, EffectiveACL, publish
from tide.maintenance import Maintenance
from tide.model import FactReference, FactVersion, Ownership, ServiceOwnersQuery, SnapshotPoint, TimeBasis
from tide.policy import ReadRule, TenantPolicy
from tide.release import ReleaseStore
from tide.store import CoverageClaim, Ledger
from tide.store_codec import canonical


def credentials(client, email="arnold@aekos.com", password="password123"):
    response = client.post("/api/login", json={"email": email, "password": password})
    assert response.status_code == 200
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=response.json()["access_token"])


def test_authenticated_durable_fresh_application(db, client, tmp_path, monkeypatch):
    user = db.query(User).filter_by(email="arnold@aekos.com").one()
    tenant, principal_id = user.organization_id, user.id
    data = source_data()
    identity = SourceIdentity.from_repository(tenant, "controlled-connector", data["repository"])
    binding = GitHubFixtureBinding(identity, "commit", "abc123", projection_id(identity, data))
    source = binding.reference()
    foreign = replace(identity, tenant="foreign-fixture")
    foreign_binding = replace(binding, identity=foreign, projection=projection_id(foreign, data))
    other_repo = replace(binding, identity=replace(identity, repository_id="101"))
    assert binding.entity() != other_repo.entity()
    assert binding.reference() != other_repo.reference()
    # Actual normalized graph records and persisted Chroma rows from a foreign
    # tenant cannot be inserted into the controlled source mapping.
    graph = normalize_github_data(data, foreign, foreign_binding.projection)
    assert foreign_binding.reference().resource_id in {node.properties["resource_key"] for node in graph["entities"]}
    index_github_data(data, foreign.tenant, foreign.connector_id)
    assert get_chroma_service().count({"projection_id": foreign_binding.projection}) == 3
    query = ServiceOwnersQuery("synthetic-service")
    now = datetime(2026, 6, 1, tzinfo=timezone.utc)
    point = SnapshotPoint(now, 1)
    fact = FactVersion(FactReference(tenant, "owner-fact", "1"), Ownership(query.service_id, "synthetic-owner"),
                       now, None, 1, None, source.resource_id, source, TimeBasis.EFFECTIVE)
    with Ledger(tmp_path / "fresh.sqlite") as ledger:
        ledger.restore(tenant, [fact], head_epoch=1,
                       coverage=[CoverageClaim("ownership", query.service_id, True, "fixture")], unit_id="base")
        store = ReleaseStore(ledger, clock=lambda: now)
        cert = Certificate(tenant, identity.source_instance, "fixture", "fixture-certificate",
                           (source.resource_id,), ((principal_id, "fixture-account"),),
                           store._now(), store._now()+60_000_000, True, True, True,
                           (canonical(query.to_payload()),), ((source.source_id, source.version, source.resource_id),))
        policy = TenantPolicy(tenant, frozenset(), frozenset({ReadRule(source.resource_id, principal_id, False, True)}))
        acl = EffectiveACL("fixture-publisher", "fixture-lineage", policy, (cert,))
        m = Maintenance(ledger)
        publish(m, m.fence(tenant), "acl", acl)
        catalog = ControlledCatalog(tenant, (cert.key,), frozenset({(source, cert.key)}), store._now()+50_000_000)
        with pytest.raises(ValueError, match="Foreign"):
            ApplicationFixture(replace(catalog, source_bindings=frozenset({(foreign_binding.reference(), cert.key)})), (foreign_binding,))
        with pytest.raises(ValueError, match="Missing"):
            ApplicationFixture(replace(catalog, source_bindings=frozenset({(replace(source, version="0"*64), cert.key)})), (binding,))
        other_scope = ("another-source-instance", cert.scope)
        with pytest.raises(ValueError, match="source instance"):
            ApplicationFixture(replace(catalog, scopes=(other_scope,), source_bindings=frozenset({(source, other_scope)})), (binding,))
        service = FreshQueryService(store, ApplicationFixture(catalog, (binding,)))
        auth = credentials(client)
        request = FreshRequest("controlled-app", query, point)
        pending = service.prepare(db, auth, request)
        assert pending.status is FreshStatus.EXACT
        other = credentials(client, "admin@aekos.com", "admin123")
        assert service.claim(db, other, pending.release_id) is None
        delivery = service.claim(db, auth, pending.release_id)
        body = json.loads(delivery.payload)
        assert body["rows"] == [{"owner_id": "synthetic-owner",
                                 "sources": [{"id": source.source_id, "version": source.version}]}]
        assert foreign_binding.reference().source_id not in delivery.payload.decode()
        service.acknowledge(db, auth, delivery)
        assert service.claim(db, auth, pending.release_id) is None
        pending = service.prepare(db, auth, replace(request, request_id="withdrawal"))
        publish(m, m.fence(tenant), "revoke", replace(acl, certificates=()))
        assert service.claim(db, auth, pending.release_id) is None
        assert service.prepare(db, auth, replace(request, request_id="denied")).status is FreshStatus.UNAVAILABLE
        monkeypatch.setattr(settings, "AEKOS_ENVIRONMENT", "production")
        assert service.prepare(db, auth, request).status is FreshStatus.UNAVAILABLE
        monkeypatch.setattr(settings, "AEKOS_ENVIRONMENT", "development")
        monkeypatch.setattr(settings, "AEKOS_DEMO_MODE", False)
        assert service.prepare(db, auth, request).status is FreshStatus.UNAVAILABLE
        assert not any("fresh" in route for route in client.get("/openapi.json").json()["paths"])
