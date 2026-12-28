"""Synthetic accounts, no source requests or grants outside the disposable test DB."""
import pytest

from config.settings import settings
from main import app
from models.organization import Organization
from models.user import User
from services.source_access import now_us
from tests.source_fixtures import add_connector, enroll, publish_demo_grant, source_data, stage
from tests.test_users import login
from tests.test_controlled_conversation import login as reader_login


def test_scope_is_personal_and_publication_bound(client, db, monkeypatch):
    monkeypatch.setattr(settings, "AEKOS_KNOWLEDGE_V3", True)
    admin = db.query(User).filter_by(email="admin@aekos.com").one()
    connector = add_connector(db, admin.organization_id)
    headers = login(client)
    path = "/api/workspace/operations"

    def state():
        response = client.get(path, headers=headers)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        status = response.json()
        assert connector.id not in response.text
        assert status["chat_path"] == "v3-unbound"
        return status["github_scope"]

    assert client.get(path).status_code in (401, 403)
    assert client.get(path, headers=reader_login(client)).status_code == 403
    assert state() == "no-current-scope"
    initial = enroll(db, admin, connector)
    assert state() == "scope-present"
    assert client.get("/api/graph", headers=reader_login(client)).json()["nodes"] == []
    replacement = stage(db, connector, source_data())
    assert replacement[2] != initial.publication and state() == "no-current-scope"
    grant = enroll(db, admin, connector)
    publish_demo_grant(db, connector.id, admin.id, grant.publication, [], now_us(), complete=False)
    assert state() == "no-current-scope"
    result = client.post("/api/chat", headers=headers, json={"message": "Who authored the last commit?"})
    assert result.status_code == 200 and not result.json().get("sources")


def test_foreign_publication_denied(client, db):
    other = Organization(name="Isolated test tenant")
    db.add(other)
    db.commit()
    connector = add_connector(db, other.id)
    user = db.query(User).filter_by(email="admin@aekos.com").one()
    _, _, publication, keys, _ = stage(db, connector, source_data())
    with pytest.raises(ValueError, match="Invalid controlled grant binding"):
        publish_demo_grant(db, connector.id, user.id, publication, keys, now_us()+60000000, complete=True)
    assert client.get("/api/graph", headers=login(client)).json()["nodes"] == []


def test_review_does_not_enumerate_real_sources(client, monkeypatch):
    from services import source_access
    from intelligence.eligible_snapshot import FixtureProvider

    headers = login(client)
    monkeypatch.setattr(app.state, "local_review", True, raising=False)
    monkeypatch.setattr(settings, "AEKOS_KNOWLEDGE_V3", True)
    monkeypatch.setattr(app.state, "knowledge_snapshot", FixtureProvider(None, (), None, None, None), raising=False)
    monkeypatch.setattr(source_access, "authorized_github_scopes", lambda *_: pytest.fail("live scope read"))
    data = client.get("/api/workspace/operations", headers=headers).json()
    assert (data["github_scope"], data["chat_path"], data["controlled"]) == ("fixture-only", "v3-fixture", False)
    assert client.post("/api/workspace/validate", headers=headers).status_code == 403
    monkeypatch.setattr(settings, "AEKOS_DEMO_MODE", False)
    data = client.get("/api/workspace/operations", headers=headers).json()
    assert data["github_scope"] == data["chat_path"] == "closed"
    assert client.get("/api/graph", headers=headers).status_code == 503


def test_admin_without_read_permission_never_probes_sources(client, db, monkeypatch):
    from auth.dependencies import Permission
    from services import source_access

    headers = login(client)
    admin = db.query(User).filter_by(email="admin@aekos.com").one()
    assert db.query(Permission).filter_by(role_id=admin.role_id, resource="connectors", action="read").delete()
    db.commit()
    monkeypatch.setattr(source_access, "authorized_github_scopes", lambda *_: pytest.fail("unauthorized scope read"))
    data = client.get("/api/workspace/operations", headers=headers).json()
    assert data["github_scope"] == data["chat_path"] == "closed"
    assert client.post("/api/chat", headers=headers, json={"message": "status?"}).status_code == 403
