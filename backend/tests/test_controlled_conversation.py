"""Exercise the controlled lane through the actual authenticated chat route."""
import copy

import pytest

from config.settings import settings
from models.user import User
from services.indexing_service import index_github_data
from services.source_access import now_us
from tests.source_fixtures import add_connector, enroll, publish_demo_grant, source_data, stage


def login(client, email="arnold@aekos.com", password="password123"):
    response = client.post("/api/login", json={"email": email, "password": password})
    return {"Authorization": "Bearer " + response.json()["access_token"]}


@pytest.fixture
def corpus(db, client, monkeypatch):
    monkeypatch.setattr(settings, "AEKOS_CONTROLLED_CONVERSATION", True)
    reader = db.query(User).filter_by(email="arnold@aekos.com").one()
    connector = add_connector(db, reader.organization_id)
    data = source_data()
    data["commits"][0].update(message="Packet Relay", author="original-author", committer="integration-owner",
                              authored_at="2025-01-01T14:00:00Z")
    data["docs"] = [{"path": "guide.md", "name": "Packet Relay runbook", "content": "Queue messages before retrying."},
                    {"path": "design.md", "name": "Packet Relay design", "content": "The scheduler applies a backoff."}]
    index_github_data(data, reader.organization_id, connector.id, connector.name)
    return reader, connector, data, login(client)


def test_authenticated_entity_and_followup(corpus, db, client):
    reader, connector, data, headers = corpus
    enroll(db, reader, connector, data)
    def chat(question, **options):
        response = client.post("/api/chat", headers=headers, json=dict(message=question, **options))
        assert response.status_code == 200
        return response.json()

    answer = chat("Who authored PR and who committed Packet Relay?")
    assert "original-author" in answer["answer"] and "integration-owner" in answer["answer"]
    assert answer["cited_evidence"] and len(answer["sources"]) == 1
    assert answer["sources"][0]["url"].endswith("/commit/abc123")
    follow = chat("Who committed that?", previous_message="Who authored Packet Relay?")
    assert "integration-owner" in follow["answer"]
    detail = chat("Explain that in more detail", previous_message="Who authored Packet Relay?", detail="detailed")
    assert "Queue messages before retrying" in detail["answer"] and len(detail["sources"]) == 2
    assert "certified historical" in chat("Who owned Packet Relay as of 2025?")["answer"]
    assert not chat("Who authored another Packet Relay system?")["sources"]


@pytest.mark.parametrize("change", ["expiry", "revocation", "publication", "account", "tenant"])
def test_followup_reacquires_current_scope(corpus, db, client, monkeypatch, change):
    reader, connector, data, headers = corpus
    scope = enroll(db, reader, connector, data)
    if change == "expiry":
        monkeypatch.setattr("services.source_access.now_us", lambda: scope.expires_us)
    elif change == "revocation":
        publish_demo_grant(db, connector.id, reader.id, scope.publication, [], now_us(), complete=False)
    elif change == "publication":
        replacement = copy.deepcopy(data)
        replacement["commits"][0]["author"] = "replacement-author"
        stage(db, connector, replacement)
    elif change == "account":
        headers = login(client, "admin@aekos.com", "admin123")
    elif change == "tenant":
        from models.organization import Organization
        foreign = Organization(name="Foreign workspace")
        db.add(foreign)
        db.flush()
        reader.organization_id = foreign.id
        db.commit()
        headers = login(client)
    response = client.post("/api/chat", headers=headers,
                           json={"message": "Who authored that?", "previous_message": "Who authored Packet Relay?"})
    assert response.status_code == 200
    assert response.json()["sources"] == []
    assert "original-author" not in response.text and "replacement-author" not in response.text


def test_ineligible_duplicate_cannot_create_ambiguity(corpus, db, client):
    reader, connector, data, headers = corpus
    data["commits"].append({**data["commits"][0], "sha": "hidden", "author": "hidden-author", "author_id": 26})
    index_github_data(data, reader.organization_id, connector.id, connector.name)
    identity, _, publication, resources, _ = stage(db, connector, data)
    hidden = identity.resource("commit", "hidden")
    publish_demo_grant(db, connector.id, reader.id, publication, resources - {hidden}, now_us() + 60_000_000,
                       complete=True)
    request = dict(headers=headers, json={"message": "Who authored Packet Relay?"})
    allowed = client.post("/api/chat", **request).json()
    assert "original-author" in allowed["answer"] and "hidden-author" not in str(allowed)
    publish_demo_grant(db, connector.id, reader.id, publication, resources, now_us() + 60_000_000, complete=True)
    ambiguous = client.post("/api/chat", **request).json()
    assert "specify" in ambiguous["answer"] and ambiguous["sources"] == []
